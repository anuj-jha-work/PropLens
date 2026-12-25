import logging
from functools import lru_cache
from typing import TYPE_CHECKING

from app.config import get_settings

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

logger = logging.getLogger(__name__)


class EmbeddingError(RuntimeError):
    pass


class EmbeddingService:
    def __init__(self) -> None:
        self._model: SentenceTransformer | None = None

    def embed(self, text: str) -> list[float]:
        return self.embed_many([text])[0]

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        try:
            if self._model is None:
                from sentence_transformers import SentenceTransformer

                settings = get_settings()
                self._model = SentenceTransformer(settings.embedding_model)
            vectors = self._model.encode(texts, normalize_embeddings=True)
            results = [[float(value) for value in vector] for vector in vectors]
            if any(len(vector) != get_settings().embedding_dimension for vector in results):
                raise ValueError("Embedding dimension does not match the configured schema")
            return results
        except (ImportError, OSError, RuntimeError, ValueError) as error:
            logger.error(
                "embedding_generation_failed",
                extra={"error_type": type(error).__name__},
            )
            raise EmbeddingError("Could not generate a property-search embedding") from error


@lru_cache
def get_embedding_service() -> EmbeddingService:
    return EmbeddingService()
