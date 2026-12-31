import logging
import os
from functools import lru_cache
from typing import TYPE_CHECKING, Any

from app.config import get_settings

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

logger = logging.getLogger(__name__)


class EmbeddingError(RuntimeError):
    pass


class EmbeddingService:
    def __init__(self) -> None:
        self._model: SentenceTransformer | None = None
        self._onnx: tuple[Any, Any] | None = None

    def _embed_onnx(self, texts: list[str]) -> list[list[float]]:
        import numpy as np
        import onnxruntime as ort
        from huggingface_hub import hf_hub_download
        from tokenizers import Tokenizer

        settings = get_settings()
        if self._onnx is None:
            tokenizer = Tokenizer.from_file(hf_hub_download(settings.embedding_model, "tokenizer.json"))
            tokenizer.enable_truncation(max_length=256)
            tokenizer.enable_padding()
            options = ort.SessionOptions()
            options.intra_op_num_threads = 1
            options.inter_op_num_threads = 1
            session = ort.InferenceSession(
                hf_hub_download(settings.embedding_model, "onnx/model.onnx"),
                sess_options=options,
                providers=["CPUExecutionProvider"],
            )
            self._onnx = (tokenizer, session)
        tokenizer, session = self._onnx
        results = []
        for offset in range(0, len(texts), 8):
            encodings = tokenizer.encode_batch(texts[offset:offset + 8])
            ids = np.asarray([item.ids for item in encodings], dtype=np.int64)
            mask = np.asarray([item.attention_mask for item in encodings], dtype=np.int64)
            inputs = {"input_ids": ids, "attention_mask": mask}
            if any(item.name == "token_type_ids" for item in session.get_inputs()):
                inputs["token_type_ids"] = np.asarray([item.type_ids for item in encodings], dtype=np.int64)
            tokens = session.run(None, inputs)[0]
            pooled = (tokens * mask[..., None]).sum(axis=1) / np.clip(mask.sum(axis=1, keepdims=True), 1, None)
            pooled /= np.clip(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-12, None)
            results.extend(pooled.tolist())
        return results

    def embed(self, text: str) -> list[float]:
        return self.embed_many([text])[0]

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        try:
            if os.environ.get("EMBEDDING_BACKEND") == "onnx":
                results = self._embed_onnx(texts)
                if any(len(vector) != get_settings().embedding_dimension for vector in results):
                    raise ValueError("Embedding dimension does not match the configured schema")
                return results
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
