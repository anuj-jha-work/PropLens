from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.middleware.sessions import SessionMiddleware

from app.db import get_db
from app.models import Inquiry, ListingReport, ListingSubmission, SavedSearch, User
from app.routes.marketplace import router
from app.routes.providers import router as providers_router


def workflow_client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    for table in (User.__table__, ListingSubmission.__table__, Inquiry.__table__, ListingReport.__table__, SavedSearch.__table__):
        table.create(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with sessions.begin() as db:
        db.add_all([User(id="owner", email="owner@example.com", name="Owner"), User(id="renter", email="renter@example.com", name="Renter")])
    app = FastAPI()
    app.mount("/static", StaticFiles(directory="app/static"), name="static")
    app.add_middleware(SessionMiddleware, secret_key="test-only-secret")
    app.include_router(router)
    app.include_router(providers_router)

    def db_override():
        with sessions() as db:
            yield db

    @app.get("/test-login/{user_id}")
    def test_login(request: Request, user_id: str):
        request.session.update({"user_id": user_id, "csrf": "valid-token"})
        return {"ok": True}

    app.dependency_overrides[get_db] = db_override
    return TestClient(app, follow_redirects=False), sessions


def test_owner_submission_is_pending_and_non_admin_cannot_approve():
    client, sessions = workflow_client()
    client.get("/test-login/owner")
    assert client.get("/dashboard").status_code == 200
    assert client.get("/listings/new").status_code == 200
    data = {"csrf": "valid-token", "title": "A lovely flat", "city": "Gurgaon", "locality": "Sector 56", "property_type": "flat", "bedrooms": "2", "bathrooms": "1", "rent": "28000", "area_sqft": "900", "furnishing": "furnished", "description": "A lovely apartment close to the metro."}
    assert client.post("/listings/new", data=data).status_code == 303
    with sessions() as db:
        submission = db.scalar(select(ListingSubmission))
        assert submission.status == "pending"
        assert submission.owner_id == "owner"
        listing_id = submission.id
    assert client.post(f"/admin/listings/{listing_id}/approve", data={"csrf": "valid-token"}).status_code == 403
    assert client.post(f"/admin/listings/{listing_id}/approve", data={"csrf": "wrong"}).status_code == 403


def test_overposted_listing_fields_are_ignored_and_display_is_escaped():
    client, sessions = workflow_client()
    client.get("/test-login/owner")
    data = {"csrf": "valid-token", "title": "Sunny <script>alert(1)</script> home", "city": "Gurgaon", "locality": "Sector 56", "property_type": "flat", "bedrooms": "2", "bathrooms": "1", "rent": "28000", "area_sqft": "900", "furnishing": "furnished", "description": "A comfortable apartment near the metro.", "status": "approved"}
    assert client.post("/listings/new", data=data).status_code == 303
    with sessions() as db:
        submission = db.scalar(select(ListingSubmission))
        assert submission.status == "pending"
        assert "status" not in submission.details
    dashboard = client.get("/dashboard")
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in dashboard.text
    assert "<script>alert(1)</script>" not in dashboard.text


def test_inquiry_is_private_to_listing_owner():
    client, sessions = workflow_client()
    with sessions.begin() as db:
        db.add(ListingSubmission(id="home", owner_id="owner", status="approved", details={"title": "A home"}))
    client.get("/test-login/renter")
    assert client.post("/properties/home/inquiry", data={"csrf": "valid-token", "message": "       "}).status_code == 422
    assert client.post("/properties/home/inquiry", data={"csrf": "valid-token", "message": "Is this home available?", "requested_time": ""}).status_code == 303
    with sessions() as db:
        inquiry = db.scalar(select(Inquiry))
        inquiry_id = inquiry.id
        assert inquiry.sender_id == "renter"
    assert client.post(f"/inquiries/{inquiry_id}/accept", data={"csrf": "valid-token"}).status_code == 404
    client.get("/test-login/owner")
    assert client.post(f"/inquiries/{inquiry_id}/accept", data={"csrf": "valid-token"}).status_code == 303
    assert client.post(f"/inquiries/{inquiry_id}/decline", data={"csrf": "valid-token"}).status_code == 409
    with sessions() as db:
        assert db.get(Inquiry, inquiry_id).status == "accepted"


def test_external_provider_requires_key_and_rejects_unsupported_city(monkeypatch):
    from types import SimpleNamespace

    from app.routes import providers

    client, _ = workflow_client()
    called = []
    monkeypatch.setattr(providers.httpx, "get", lambda *args, **kwargs: called.append(True))
    monkeypatch.setattr(providers, "get_settings", lambda: SimpleNamespace(apish_api_key=None))
    providers.city_snapshot.cache_clear()
    assert client.get("/live-listings?city=Austin").status_code == 422
    assert client.get("/live-listings?city=Gurgaon").status_code == 503
    assert called == []


def test_saved_search_alerts_require_explicit_opt_in():
    client, sessions = workflow_client()
    client.get("/test-login/renter")
    data = {"csrf": "valid-token", "query": "Two bedroom in Gurgaon", "city": "Gurgaon", "bedrooms": "2"}
    assert client.post("/saved-searches", data=data).status_code == 303
    with sessions() as db:
        saved = db.scalar(select(SavedSearch))
        assert saved.user_id == "renter"
        assert saved.filters["bedrooms"] == 2
        assert saved.alerts_enabled is False
        search_id = saved.id
    client.get("/test-login/owner")
    assert client.post(f"/saved-searches/{search_id}/delete", data={"csrf": "valid-token"}).status_code == 404


def test_alerts_cannot_be_enabled_before_delivery_is_ready(monkeypatch):
    from types import SimpleNamespace

    from app.routes import marketplace

    monkeypatch.setattr(marketplace, "get_settings", lambda: SimpleNamespace(email_alerts_ready=False))
    client, sessions = workflow_client()
    client.get("/test-login/renter")
    response = client.post("/saved-searches", data={"csrf": "valid-token", "query": "Two bedroom in Gurgaon", "alerts_enabled": "true"})
    assert response.status_code == 422
    with sessions() as db:
        assert db.scalar(select(SavedSearch)) is None


def test_inquiry_dashboard_shows_home_and_owner_without_broken_links():
    client, sessions = workflow_client()
    with sessions.begin() as db:
        db.add(ListingSubmission(id="home", owner_id="owner", status="approved", details={"title": "A sunny home", "city": "Gurgaon", "locality": "Sector 56", "rent": 28000}))
        db.add(Inquiry(id="inquiry", listing_id="home", sender_id="renter", message="Is a viewing possible?", status="pending"))
    client.get("/test-login/owner")
    owner_page = client.get("/dashboard")
    assert owner_page.status_code == 200
    assert "Renter asked about A sunny home" in owner_page.text
    client.get("/test-login/renter")
    renter_page = client.get("/dashboard")
    assert renter_page.status_code == 200
    assert "Your inquiries" in renter_page.text
    assert "A sunny home" in renter_page.text


def test_india_provider_preview_only_displays_safe_facts(monkeypatch):
    from types import SimpleNamespace

    from pydantic import SecretStr

    from app.routes import providers

    client, _ = workflow_client()
    monkeypatch.setattr(providers, "get_settings", lambda: SimpleNamespace(apish_api_key=SecretStr("test-key")))
    providers.city_snapshot.cache_clear()
    response_data = {"results": [
        {"purpose": "rent", "url": "https://www.99acres.com/listing-one", "price": 28000, "bedrooms": 2, "carpet_sqft": 900, "city": "Gurgaon", "locality": "Sector 56", "type": "Apartment", "description": "secret description", "images": ["https://example.com/private.jpg"]},
        {"purpose": "sale", "url": "https://www.99acres.com/sale", "price": 1000000},
        {"purpose": "rent", "url": "https://evil.example/listing", "price": 10000},
    ]}
    result = SimpleNamespace(raise_for_status=lambda: None, json=lambda: response_data)
    calls = []
    monkeypatch.setattr(providers.httpx, "get", lambda *args, **kwargs: (calls.append((args, kwargs)), result)[1])
    response = client.get("/live-listings?city=Gurgaon&bedrooms=2&max_rent=30000")
    assert response.status_code == 200
    assert "₹28,000" in response.text
    assert "https://www.99acres.com/listing-one" in response.text
    assert "secret description" not in response.text
    assert "private.jpg" not in response.text
    assert "evil.example" not in response.text
    assert "test-key" not in response.text
    assert len(calls) == 1
    assert calls[0][1]["params"]["purpose"] == "rent"
    assert client.get("/live-listings?city=Gurgaon").status_code == 200
    assert len(calls) == 1
    assert "₹28,000" not in client.get("/live-listings?city=Gurgaon&max_rent=10000").text
    providers.city_snapshot.cache_clear()
