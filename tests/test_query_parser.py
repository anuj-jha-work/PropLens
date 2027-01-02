import json
from types import SimpleNamespace

import pytest

from app.schemas import QueryFilters
from app.services.llm_client import (
    GeminiStructuredClient,
    LLMError,
    _gemini_json_schema,
)
from app.services.query_parser import QueryParser


def test_parses_example_query_into_validated_filters():
    filters = QueryParser(use_llm=False).parse_deterministically(
        "Find a 2 BHK in Gurgaon under 30000 near a metro station with parking."
    )

    assert filters == QueryFilters(
        city="Gurgaon",
        bedrooms=2,
        max_rent=30000,
        amenities=["parking", "metro"],
        property_type="flat",
    )


def test_query_with_no_structured_filters_returns_empty_filter_schema():
    filters = QueryParser(use_llm=False).parse_deterministically(
        "Find me a place to rent"
    )

    assert filters == QueryFilters()


def test_parses_locality_area_and_hyphenated_furnishing():
    filters = QueryParser(use_llm=False).parse_deterministically(
        "Find a semi-furnished home in Sector 56 with at least 900 sqft."
    )

    assert filters.locality == "Sector 56"
    assert filters.furnishing == "semi_furnished"
    assert filters.min_area_sqft == 900


def test_explicit_property_type_overrides_bhk_default():
    filters = QueryParser(use_llm=False).parse_deterministically(
        "Find a 3 bedroom villa in Bandra, Mumbai with a swimming pool."
    )

    assert filters.city == "Mumbai"
    assert filters.locality == "Bandra"
    assert filters.bedrooms == 3
    assert filters.property_type == "villa"
    assert filters.amenities == ["swimming_pool"]


def test_llm_failure_falls_back_to_deterministic_parser(monkeypatch):
    class FailedClient:
        def generate(self, schema, prompt):
            raise LLMError("temporary failure")

    monkeypatch.setattr("app.services.query_parser.get_llm_client", lambda: FailedClient())
    result = QueryParser().parse("2 BHK in Gurgaon under 30000 with parking")

    assert result.city == "Gurgaon"
    assert result.bedrooms == 2
    assert result.amenities == ["parking"]


def test_invalid_llm_json_is_retried_once():
    client = GeminiStructuredClient("not-used", "test-model", 1)
    responses = iter(["not json", json.dumps({"city": "Gurgaon", "amenities": []})])
    calls = []

    def generate_content(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(text=next(responses))

    client.client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    result = client.generate(QueryFilters, "test")

    assert result.city == "Gurgaon"
    assert len(calls) == 2
    assert calls[0]["config"].response_mime_type == "application/json"
    assert calls[0]["config"].response_json_schema == _gemini_json_schema(QueryFilters)
    assert calls[0]["model"] == "test-model"


def test_gemini_schema_omits_unsupported_constraints_but_keeps_local_validation():
    schema = _gemini_json_schema(QueryFilters)
    assert "minLength" not in json.dumps(schema)
    assert "maxLength" not in json.dumps(schema)
    assert "default" not in json.dumps(schema)
    with pytest.raises(ValueError):
        QueryFilters.model_validate({"city": ""})


def test_gemini_json_mode_keeps_local_validation_without_provider_schema():
    client = GeminiStructuredClient("not-used", "test-model", 1)
    calls = []

    def generate_content(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(text=json.dumps({"city": "Gurgaon"}))

    client.client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    assert client.generate(QueryFilters, "test", use_schema=False).city == "Gurgaon"
    assert calls[0]["config"].response_json_schema is None


def test_invalid_llm_output_after_retry_raises_llm_error():
    client = GeminiStructuredClient("not-used", "test-model", 1)
    client.client = SimpleNamespace(
        models=SimpleNamespace(
            generate_content=lambda **_kwargs: SimpleNamespace(text="not json")
        )
    )

    with pytest.raises(LLMError):
        client.generate(QueryFilters, "test")


def test_llm_timeout_is_retried_once():
    client = GeminiStructuredClient("not-used", "test-model", 1)
    calls = []

    def generate_content(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise TimeoutError("request timed out")
        return SimpleNamespace(text=json.dumps({"city": "Gurgaon"}))

    client.client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))

    result = client.generate(QueryFilters, "test")

    assert result.city == "Gurgaon"
    assert len(calls) == 2


def test_unknown_llm_fields_are_rejected_then_deterministic_fallback_is_used(
    monkeypatch,
):
    client = GeminiStructuredClient("not-used", "test-model", 1)
    calls = []

    def generate_content(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(
            text=json.dumps({"city": "Gurgaon", "sql": "DROP TABLE properties"})
        )

    client.client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    monkeypatch.setattr("app.services.query_parser.get_llm_client", lambda: client)

    result = QueryParser().parse("2 BHK in Gurgaon under 30000")

    assert result.city == "Gurgaon"
    assert result.bedrooms == 2
    assert result.max_rent == 30000
    assert len(calls) == 2
