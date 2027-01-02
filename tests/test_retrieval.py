from unittest.mock import Mock

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.models import Property
from app.schemas import QueryFilters, RecommendationFactSelection
from app.services.recommendation_service import (
    RecommendationSelections,
    RecommendationService,
)
from app.services.retrieval_service import RetrievalService


def make_property() -> Property:
    return Property(
        id="PROP-001",
        title="Bright two-bedroom home",
        city="Gurgaon",
        locality="Sector 56",
        property_type="flat",
        bedrooms=2,
        bathrooms=2,
        rent=28000,
        area_sqft=1050,
        furnishing="semi_furnished",
        amenities=["parking", "metro"],
        description="Two-bedroom home near the metro.",
        embedding=[0.0] * 384,
    )


def test_filters_are_bound_before_vector_ranking():
    session = Mock()
    property_record = make_property()
    session.execute.return_value.all.return_value = [(property_record, 0.87)]
    filters = QueryFilters(
        city="Gurgaon",
        locality="Sector 56",
        bedrooms=2,
        max_rent=30000,
        min_area_sqft=900,
        furnishing="semi_furnished",
        amenities=["parking", "metro"],
        property_type="flat",
    )

    matches = RetrievalService().search(session, filters, [0.0] * 384, 5)
    statement = session.execute.call_args.args[0]
    compiled = statement.compile(dialect=postgresql.dialect())

    assert matches == [(property_record, 0.87)]
    assert "properties.rent <=" in str(compiled)
    assert "properties.city" in str(compiled)
    assert "properties.locality" in str(compiled)
    assert "properties.bedrooms" in str(compiled)
    assert "properties.area_sqft" in str(compiled)
    assert "properties.furnishing" in str(compiled)
    assert "properties.property_type" in str(compiled)
    assert "properties.amenities" in str(compiled)
    assert "<=>" in str(compiled)
    assert 30000 in compiled.params.values()
    assert "gurgaon" in compiled.params.values()
    assert "sector 56" in compiled.params.values()
    assert 900 in compiled.params.values()
    assert "semi_furnished" in compiled.params.values()
    assert "Gurgaon" not in str(compiled)


def test_similarity_is_bounded_to_cosine_range():
    session = Mock()
    session.execute.return_value.all.return_value = [(make_property(), 1.2)]

    matches = RetrievalService().search(session, QueryFilters(), [0.0] * 384, 5)

    assert matches[0][1] == 1.0


def test_untrusted_filter_text_is_bound_as_a_value():
    session = Mock()
    session.execute.return_value.all.return_value = []
    malicious_city = "Gurgaon' OR 1=1 --"

    RetrievalService().search(
        session,
        QueryFilters(city=malicious_city),
        [0.0] * 384,
        5,
    )
    statement = session.execute.call_args.args[0]
    compiled = statement.compile(dialect=postgresql.dialect())

    assert malicious_city.lower() in compiled.params.values()
    assert malicious_city not in str(compiled)


def test_no_matches_produce_no_recommendations(monkeypatch):
    def fail_if_called():
        raise AssertionError("No-match searches should not initialize the LLM")

    monkeypatch.setattr(
        "app.services.recommendation_service.get_llm_client",
        fail_if_called,
    )
    results = RecommendationService().recommend([], QueryFilters())

    assert results == []


def test_recommendations_cite_only_retrieved_listing_facts(monkeypatch):
    monkeypatch.setattr("app.services.recommendation_service.get_llm_client", lambda: None)
    filters = QueryFilters(city="Gurgaon", bedrooms=2, max_rent=30000, amenities=["parking"])

    result = RecommendationService().recommend([(make_property(), 0.87)], filters)[0]

    assert result.source == result.listing_id == "PROP-001"
    assert "2 bedrooms" in result.reason
    assert "Gurgaon" in result.reason
    assert "parking" in result.reason
    assert "₹28,000/month within your ₹30,000 budget" in result.reason


def test_unfiltered_semantic_search_does_not_claim_structured_matches(monkeypatch):
    monkeypatch.setattr("app.services.recommendation_service.get_llm_client", lambda: None)

    result = RecommendationService().recommend(
        [(make_property(), 0.87)],
        QueryFilters(),
    )[0]

    assert result.reason == "Retrieved by semantic relevance. Source: PROP-001."


def test_recommendation_rejects_unknown_listing_and_uses_grounded_fallback(monkeypatch):
    class FakeClient:
        def generate(self, _schema, _prompt, *, use_schema=True):
            return RecommendationSelections(
                selections=[
                    RecommendationFactSelection(
                        listing_id="INVENTED-001",
                        facts=["rent"],
                    )
                ]
            )

    monkeypatch.setattr(
        "app.services.recommendation_service.get_llm_client",
        lambda: FakeClient(),
    )
    property_record = make_property()
    result = RecommendationService().recommend(
        [(property_record, 0.87)],
        QueryFilters(city="Gurgaon", bedrooms=2, max_rent=30000),
    )[0]

    assert result.listing_id == result.source == "PROP-001"
    assert "₹28,000/month within your ₹30,000 budget" in result.reason
    assert "INVENTED-001" not in result.reason


def test_recommendation_ignores_facts_that_do_not_match_requested_filters(monkeypatch):
    class FakeClient:
        def generate(self, _schema, _prompt, *, use_schema=True):
            return RecommendationSelections(
                selections=[
                    RecommendationFactSelection(
                        listing_id="PROP-001",
                        facts=["rent"],
                    )
                ]
            )

    monkeypatch.setattr(
        "app.services.recommendation_service.get_llm_client",
        lambda: FakeClient(),
    )
    property_record = make_property()
    result = RecommendationService().recommend(
        [(property_record, 0.87)],
        QueryFilters(city="Gurgaon", bedrooms=2),
    )[0]

    assert "Gurgaon" in result.reason
    assert "2 bedrooms" in result.reason
    assert "₹28,000" not in result.reason


def test_description_is_not_an_allowed_recommendation_fact():
    with pytest.raises(ValidationError):
        RecommendationFactSelection(
            listing_id="PROP-001",
            facts=["description"],
        )
