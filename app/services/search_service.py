import time

from sqlalchemy.orm import Session

from app.schemas import SearchRequest, SearchResponse
from app.services.embedding_service import EmbeddingService, get_embedding_service
from app.services.query_parser import QueryParser
from app.services.recommendation_service import RecommendationService
from app.services.retrieval_service import RetrievalService


class SearchService:
    def __init__(
        self,
        parser: QueryParser | None = None,
        embedder: EmbeddingService | None = None,
        retrieval: RetrievalService | None = None,
        recommender: RecommendationService | None = None,
    ) -> None:
        self.parser = parser if parser is not None else QueryParser()
        self.embedder = embedder if embedder is not None else get_embedding_service()
        self.retrieval = retrieval if retrieval is not None else RetrievalService()
        self.recommender = recommender if recommender is not None else RecommendationService()

    def search(self, request: SearchRequest, session: Session) -> SearchResponse:
        # Share this timed pipeline between HTTP search and the evaluation harness.
        started_at = time.perf_counter()
        filters = self.parser.parse(request.query)
        if request.filters is not None:
            filters = filters.model_copy(update=request.filters.model_dump(exclude_unset=True))
        query_embedding = self.embedder.embed(request.query)
        matches = self.retrieval.search(
            session,
            filters,
            query_embedding,
            request.limit,
        )
        results = self.recommender.recommend(matches, filters)
        return SearchResponse(
            query=request.query,
            filters=filters,
            results=results,
            message="No listings match your filters." if not results else None,
            latency_ms=(time.perf_counter() - started_at) * 1000,
        )
