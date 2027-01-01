from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.db import get_db
from app.main import app
from app.models import Property
from app.routes.search import get_search_service
from app.schemas import QueryFilters, SearchResponse, SearchResult
from app.services.embedding_service import EmbeddingError


class FakeSearchService:
    def search(self, request, _session) -> SearchResponse:
        return SearchResponse(
            query=request.query,
            filters=QueryFilters(city="Gurgaon", bedrooms=2),
            results=[],
            message="No listings match your filters.",
            latency_ms=0.5,
        )


class HealthySession:
    def execute(self, _statement):
        return 1


class FailedHealthSession:
    def execute(self, _statement):
        raise OperationalError("SELECT 1", {}, RuntimeError("connection refused"))


class FailedSearchService:
    def __init__(self, error):
        self.error = error

    def search(self, request, session):
        raise self.error


def setup_client():
    app.dependency_overrides[get_db] = lambda: None
    app.dependency_overrides[get_search_service] = lambda: FakeSearchService()
    return TestClient(app)


def teardown_function():
    app.dependency_overrides.clear()


def test_health_endpoint_is_available():
    app.dependency_overrides[get_db] = lambda: HealthySession()
    response = TestClient(app).get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_privacy_page_explains_google_account_data():
    response = TestClient(app).get("/privacy")
    assert response.status_code == 200
    assert "Google supplies a stable account identifier" in response.text
    assert "does not store your Google password" in response.text


def test_health_endpoint_reports_database_failure():
    app.dependency_overrides[get_db] = lambda: FailedHealthSession()

    response = TestClient(app).get("/healthz")

    assert response.status_code == 503
    assert response.json()["detail"] == "Database is unavailable"


def test_search_api_returns_clear_no_match_response():
    response = setup_client().post(
        "/api/v1/search",
        json={"query": "2 BHK in Gurgaon under 30000", "limit": 5},
    )

    assert response.status_code == 200
    assert response.json()["filters"]["city"] == "Gurgaon"
    assert response.json()["results"] == []
    assert response.json()["message"] == "No listings match your filters."
    assert response.json()["latency_ms"] >= 0


def test_search_api_rejects_invalid_input():
    response = setup_client().post(
        "/api/v1/search",
        json={"query": "ok", "limit": 100},
    )

    assert response.status_code == 422
    assert setup_client().post("/api/v1/search", json={"query": "Home\u0000near metro"}).status_code == 422


def test_search_api_returns_useful_embedding_failure():
    app.dependency_overrides[get_db] = lambda: None
    app.dependency_overrides[get_search_service] = lambda: FailedSearchService(
        EmbeddingError("internal model path")
    )

    response = TestClient(app).post(
        "/api/v1/search",
        json={"query": "2 BHK in Gurgaon"},
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Search embeddings are temporarily unavailable"
    assert "internal model path" not in response.text


def test_search_api_hides_database_error_details():
    app.dependency_overrides[get_db] = lambda: None
    app.dependency_overrides[get_search_service] = lambda: FailedSearchService(
        OperationalError("SELECT 1", {}, RuntimeError("secret connection details"))
    )

    response = TestClient(app).post(
        "/api/v1/search",
        json={"query": "2 BHK in Gurgaon"},
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Property search is temporarily unavailable"
    assert "secret connection details" not in response.text


def test_form_passes_explicit_filters_and_allows_clearing():
    captured = []

    class CapturingSearchService(FakeSearchService):
        def search(self, request, session):
            captured.append(request)
            return super().search(request, session)

    app.dependency_overrides[get_db] = lambda: None
    app.dependency_overrides[get_search_service] = lambda: CapturingSearchService()
    response = TestClient(app).post(
        "/search",
        data={"query": "2 BHK in Gurgaon", "apply_filters": "true", "city": "Delhi", "bedrooms": ""},
    )
    assert response.status_code == 200
    assert captured[0].filters.city == "Delhi"
    assert "bedrooms" in captured[0].filters.model_fields_set
    assert captured[0].filters.bedrooms is None
    assert captured[0].filters.amenities == []


def test_explore_page_renders_shareable_results_and_validates_filters():
    client = setup_client()
    response = client.get("/explore", params={"query": "2 BHK in Gurgaon", "city": "Delhi"})
    assert response.status_code == 200
    assert "No matches yet" in response.text
    assert 'action="/explore" method="get"' in response.text
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert client.get("/explore", params={"query": "2 BHK in Gurgaon", "bedrooms": 99}).status_code == 422


def test_explore_page_renders_listing_and_compare_controls():
    class WithResult(FakeSearchService):
        def search(self, request, session):
            response = super().search(request, session)
            response.results = [SearchResult(listing_id="PROP-001", title="A sample home", rent=28000, city="Gurgaon", bedrooms=2, amenities=["metro", "parking"], similarity_score=0.8, reason="Matches the request. Source: PROP-001.", source="PROP-001")]
            return response

    app.dependency_overrides[get_db] = lambda: None
    app.dependency_overrides[get_search_service] = lambda: WithResult()
    response = TestClient(app).get("/explore", params={"query": "2 BHK in Gurgaon"})
    assert response.status_code == 200
    assert "A sample home" in response.text
    assert "Sample listing" in response.text
    assert 'action="/compare"' in response.text


def test_homepage_shows_curated_homes_when_inventory_is_available():
    home = SimpleNamespace(id="PROP-001", title="A bright sample home", city="Gurgaon", locality="Sector 56", bedrooms=2, rent=28000)

    class Session:
        def scalars(self, _statement):
            return SimpleNamespace(all=lambda: [home])

    app.dependency_overrides[get_db] = lambda: Session()
    response = TestClient(app).get("/")
    assert response.status_code == 200
    assert "A bright sample home" in response.text
    assert "Sample home" in response.text
    assert "₹28,000" in response.text


def test_search_cards_show_approved_owner_photo():
    owner_id = "owner-listing-123"

    class WithOwnerResult(FakeSearchService):
        def search(self, request, session):
            response = super().search(request, session)
            response.results = [SearchResult(listing_id=owner_id, title="An owner home", rent=30000, city="Gurgaon", bedrooms=2, amenities=["metro"], similarity_score=0.8, reason=f"Matches the request. Source: {owner_id}.", source=owner_id)]
            return response

    class Session:
        def scalars(self, _statement):
            submission = SimpleNamespace(id=owner_id, details={"image_url": "https://example.com/home.jpg"})
            return SimpleNamespace(all=lambda: [submission])

    app.dependency_overrides[get_db] = lambda: Session()
    app.dependency_overrides[get_search_service] = lambda: WithOwnerResult()
    response = TestClient(app).get("/explore", params={"query": "2 BHK in Gurgaon"})
    assert response.status_code == 200
    assert 'src="https://example.com/home.jpg"' in response.text
    assert "Owner listing" in response.text


def test_compare_requires_two_to_three_distinct_homes():
    app.dependency_overrides[get_db] = lambda: None
    response = TestClient(app).get("/compare", params={"listing_id": "PROP-001"})
    assert response.status_code == 422


def test_sample_detail_and_comparison_render_without_owner_contact(monkeypatch):
    from app.services import embedding_service

    home = SimpleNamespace(id="PROP-001", title="A sample home", city="Gurgaon", locality="Sector 56", property_type="flat", bedrooms=2, bathrooms=1, rent=28000, area_sqft=900, furnishing="furnished", amenities=["metro"], description="A fictional home for testing the UI.")
    another_home = SimpleNamespace(**{**vars(home), "id": "PROP-002", "title": "Another sample home"})

    class Session:
        def get(self, model, listing_id):
            if model is Property:
                return {home.id: home, another_home.id: another_home}.get(listing_id)
            return None

    class UnavailableEmbedder:
        def embed(self, _text):
            raise EmbeddingError("unavailable")

    monkeypatch.setattr(embedding_service, "get_embedding_service", lambda: UnavailableEmbedder())
    app.dependency_overrides[get_db] = lambda: Session()
    response = TestClient(app).get("/properties/PROP-001")
    assert response.status_code == 200
    assert "Fictional sample home" in response.text
    assert "Owner contact is unavailable" in response.text
    comparison = TestClient(app).get("/compare", params=[("listing_id", home.id), ("listing_id", another_home.id)])
    assert comparison.status_code == 200
    assert "Another sample home" in comparison.text
