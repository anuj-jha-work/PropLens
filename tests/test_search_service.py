from unittest.mock import Mock

from app.schemas import QueryFilters, SearchRequest, SearchResult
from app.services.search_service import SearchService


def test_search_service_runs_full_pipeline_and_reports_backend_latency():
    parser = Mock()
    parser.parse.return_value = QueryFilters(city="Gurgaon", bedrooms=2)
    embedder = Mock()
    embedder.embed.return_value = [0.1] * 384
    retrieval = Mock()
    property_record = Mock(id="PROP-001")
    retrieval.search.return_value = [(property_record, 0.87)]
    result = SearchResult(
        listing_id="PROP-001",
        title="Two-bedroom home",
        rent=28000,
        city="Gurgaon",
        bedrooms=2,
        amenities=["parking"],
        similarity_score=0.87,
        reason="Matches on two bedrooms in Gurgaon. Source: PROP-001.",
        source="PROP-001",
    )
    recommender = Mock()
    recommender.recommend.return_value = [result]
    service = SearchService(parser, embedder, retrieval, recommender)
    request = SearchRequest(query="2 BHK in Gurgaon", limit=3)
    session = Mock()

    response = service.search(request, session)

    parser.parse.assert_called_once_with(request.query)
    embedder.embed.assert_called_once_with(request.query)
    retrieval.search.assert_called_once_with(
        session,
        QueryFilters(city="Gurgaon", bedrooms=2),
        [0.1] * 384,
        3,
    )
    recommender.recommend.assert_called_once_with(
        [(property_record, 0.87)],
        QueryFilters(city="Gurgaon", bedrooms=2),
    )
    assert response.results == [result]
    assert response.message is None
    assert response.latency_ms >= 0


def test_search_service_returns_explicit_no_match_message():
    parser = Mock()
    parser.parse.return_value = QueryFilters()
    embedder = Mock()
    embedder.embed.return_value = [0.1] * 384
    retrieval = Mock()
    retrieval.search.return_value = []
    recommender = Mock()
    recommender.recommend.return_value = []
    response = SearchService(
        parser,
        embedder,
        retrieval,
        recommender,
    ).search(SearchRequest(query="Find me a place to rent"), Mock())

    assert response.results == []
    assert response.message == "No listings match your filters."
    recommender.recommend.assert_called_once_with([], QueryFilters())


def test_explicit_filters_override_only_selected_parsed_fields():
    parser = Mock()
    parser.parse.return_value = QueryFilters(city="Gurgaon", bedrooms=2, max_rent=30000)
    embedder = Mock()
    embedder.embed.return_value = [0.1] * 384
    retrieval = Mock()
    retrieval.search.return_value = []
    recommender = Mock()
    recommender.recommend.return_value = []
    request = SearchRequest(query="2 BHK in Gurgaon under 30000", filters=QueryFilters(city="Delhi"))

    response = SearchService(parser, embedder, retrieval, recommender).search(request, Mock())

    assert response.filters.city == "Delhi"
    assert response.filters.bedrooms == 2
    assert response.filters.max_rent == 30000
