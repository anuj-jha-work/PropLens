from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.db import get_db
from app.main import app
from app.routes.search import get_search_service
from app.schemas import QueryFilters, SearchResponse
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


def test_compare_requires_two_to_three_distinct_homes():
    app.dependency_overrides[get_db] = lambda: None
    response = TestClient(app).get("/compare", params={"listing_id": "PROP-001"})
    assert response.status_code == 422
