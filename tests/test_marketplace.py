from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.db import get_db
from app.main import app
from app.routes.account import is_admin, verify_csrf
from app.routes.marketplace import ListingInput


def test_account_dashboard_requires_sign_in():
    app.dependency_overrides[get_db] = lambda: Mock()
    try:
        response = TestClient(app).get("/dashboard")
        assert response.status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_alert_worker_rejects_missing_authorization():
    app.dependency_overrides[get_db] = lambda: Mock()
    try:
        assert TestClient(app).post("/internal/alerts/run").status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_csrf_rejects_missing_and_mismatched_tokens():
    request = SimpleNamespace(session={"csrf": "expected"})
    for token in ("", "wrong"):
        with pytest.raises(HTTPException) as error:
            verify_csrf(request, token)
        assert error.value.status_code == 403
    verify_csrf(request, "expected")


def test_admin_is_not_granted_by_default():
    assert not is_admin(SimpleNamespace(email="random@example.com"))


def test_listing_validates_ranges_and_image_scheme():
    values = {"title": "A nice home", "city": "Delhi", "locality": "Saket", "property_type": "flat", "bedrooms": 2, "bathrooms": 1, "rent": 25000, "area_sqft": 800, "furnishing": "furnished", "description": "A comfortable home for a family."}
    assert ListingInput(**values).rent == 25000
    with pytest.raises(ValidationError):
        ListingInput(**{**values, "image_url": "http://example.com/image.jpg"})
    with pytest.raises(ValidationError):
        ListingInput(**{**values, "rent": -1})
    with pytest.raises(ValidationError):
        ListingInput(**{**values, "status": "approved"})
    with pytest.raises(ValidationError):
        ListingInput(**{**values, "title": "Home\x00with control byte"})


def test_messages_reject_whitespace_and_control_bytes():
    from app.routes.marketplace import cleaned_message

    for value in ("     ", "Hello\x00there"):
        with pytest.raises(HTTPException) as error:
            cleaned_message(value)
        assert error.value.status_code == 422
    assert cleaned_message("  Hello, is this available?  ") == "Hello, is this available?"
