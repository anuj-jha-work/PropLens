import json
from contextlib import nullcontext
from unittest.mock import Mock

from app.evaluation import run as evaluation
from app.schemas import QueryFilters
from app.services.search_service import SearchService


class FixedParser:
    def parse(self, query: str) -> QueryFilters:
        return QueryFilters()


class FixedEmbedder:
    def embed(self, query: str) -> list[float]:
        return [0.0] * 384


class EmptyRetrieval:
    def search(self, session, filters, query_embedding, limit):
        return []


class EmptyRecommender:
    def recommend(self, matches, filters):
        return []


def test_evaluator_uses_search_service_and_reports_unretrieved_ids(
    monkeypatch,
    tmp_path,
    capsys,
):
    dataset = [
        {
            "query": "Find a place to rent",
            "expected_filters": QueryFilters().model_dump(),
            "relevant_listing_ids": ["PROP-001"],
        }
    ]
    dataset_file = tmp_path / "dataset.json"
    dataset_file.write_text(json.dumps(dataset), encoding="utf-8")
    search_service = SearchService(
        FixedParser(),
        FixedEmbedder(),
        EmptyRetrieval(),
        EmptyRecommender(),
    )
    search_spy = Mock(wraps=search_service)
    monkeypatch.setattr(evaluation, "DATASET", dataset_file)
    monkeypatch.setattr(evaluation, "SearchService", lambda: search_spy)
    monkeypatch.setattr(evaluation, "SessionLocal", lambda: nullcontext(object()))

    evaluation.run()

    output = capsys.readouterr().out
    search_spy.search.assert_called_once()
    assert search_spy.search.call_args.args[0].query == dataset[0]["query"]
    assert "Unretrieved relevant listing IDs:" in output
    assert "query 1: PROP-001" in output
