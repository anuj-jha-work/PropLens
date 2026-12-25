import json
import statistics
import sys
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from app.db import SessionLocal
from app.schemas import QueryFilters, SearchRequest
from app.services.embedding_service import EmbeddingError
from app.services.search_service import SearchService

DATASET = Path(__file__).with_name("dataset.json")
FILTER_FIELDS = (
    "city",
    "locality",
    "bedrooms",
    "max_rent",
    "min_area_sqft",
    "furnishing",
    "amenities",
    "property_type",
)


def run() -> None:
    cases = json.loads(DATASET.read_text(encoding="utf-8"))
    search_service = SearchService()
    total_fields = correct_fields = 0
    recalls: list[float] = []
    reciprocal_ranks: list[float] = []
    latencies: list[float] = []
    missing_ids_by_query: list[tuple[int, list[str]]] = []

    with SessionLocal() as session:
        for query_number, case in enumerate(cases, start=1):
            expected = QueryFilters.model_validate(case["expected_filters"])
            response = search_service.search(
                SearchRequest(query=case["query"], limit=5),
                session,
            )
            actual = response.filters
            actual_values = actual.model_dump()
            expected_values = expected.model_dump()
            for field in FILTER_FIELDS:
                total_fields += 1
                actual_value = actual_values[field]
                expected_value = expected_values[field]
                if field == "amenities":
                    correct_fields += set(actual_value) == set(expected_value)
                else:
                    correct_fields += actual_value == expected_value

            result_ids = [result.listing_id for result in response.results]
            relevant = set(case["relevant_listing_ids"])
            recalls.append(len(relevant.intersection(result_ids)) / len(relevant))
            missing_ids = sorted(relevant.difference(result_ids))
            if missing_ids:
                missing_ids_by_query.append((query_number, missing_ids))
            first_relevant = next(
                (
                    rank
                    for rank, listing_id in enumerate(result_ids, start=1)
                    if listing_id in relevant
                ),
                None,
            )
            reciprocal_ranks.append(1 / first_relevant if first_relevant else 0.0)
            latencies.append(response.latency_ms)

    print(f"Evaluation queries: {len(cases)}")
    print(f"Filter extraction accuracy (field-level): {correct_fields / total_fields:.3f}")
    print(f"Retrieval recall@5: {statistics.mean(recalls):.3f}")
    print(f"Ranking MRR@5: {statistics.mean(reciprocal_ranks):.3f}")
    print("Unretrieved relevant listing IDs:")
    if missing_ids_by_query:
        for query_number, listing_ids in missing_ids_by_query:
            print(f"  query {query_number}: {', '.join(listing_ids)}")
    else:
        print("  none")
    print(
        "Median backend search latency "
        f"(parse through recommendations): {statistics.median(latencies):.1f} ms"
    )


if __name__ == "__main__":
    try:
        run()
    except (EmbeddingError, SQLAlchemyError) as error:
        print(f"Evaluation could not complete: {error}", file=sys.stderr)
        raise SystemExit(1) from error
