"""Batched embedding providers producing L2-normalized float32 vectors for cosine search."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod

import numpy as np

from config import settings

logger = logging.getLogger(__name__)


def _l2_normalize(vectors: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    norms = np.where(norms == 0, 1.0, norms)
    return (vectors / norms).astype(np.float32)


class BaseEmbedder(ABC):
    """Abstract embedding interface."""

    model_name: str
    dimension: int

    @abstractmethod
    def embed_texts(self, texts: list[str]) -> np.ndarray:
        """Encode a batch of strings into an (N, D) float32 normalized matrix."""

    def embed_query(self, query: str) -> np.ndarray:
        """Encode a single query string into a (1, D) float32 normalized matrix."""
        return self.embed_texts([query])


class SentenceTransformerEmbedder(BaseEmbedder):
    """Local batched embedder backed by sentence-transformers."""

    def __init__(self, model_name: str = "sentence-transformers/all-MiniLM-L6-v2", batch_size: int = 32) -> None:
        from sentence_transformers import SentenceTransformer

        self.model_name = model_name
        self.batch_size = batch_size
        logger.info("Loading SentenceTransformer model: %s", model_name)
        self._model = SentenceTransformer(model_name)
        self.dimension = int(self._model.get_sentence_embedding_dimension())

    def embed_texts(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.empty((0, self.dimension), dtype=np.float32)
        embeddings = self._model.encode(
            texts,
            batch_size=self.batch_size,
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )
        return np.asarray(embeddings, dtype=np.float32)


class OpenAIEmbedder(BaseEmbedder):
    """Optional OpenAI embeddings provider via HTTPS API."""

    def __init__(self, api_key: str, model_name: str = "text-embedding-3-small", batch_size: int = 64) -> None:
        import httpx

        self.api_key = api_key
        self.model_name = model_name
        self.batch_size = batch_size
        self.dimension = 1536 if "small" in model_name else 3072
        self._client = httpx.Client(timeout=30.0)

    def embed_texts(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.empty((0, self.dimension), dtype=np.float32)
        all_vecs: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            batch = texts[i : i + self.batch_size]
            resp = self._client.post(
                "https://api.openai.com/v1/embeddings",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": self.model_name, "input": batch},
            )
            resp.raise_for_status()
            data = sorted(resp.json()["data"], key=lambda item: item["index"])
            all_vecs.extend(item["embedding"] for item in data)
        arr = np.asarray(all_vecs, dtype=np.float32)
        self.dimension = arr.shape[1]
        return _l2_normalize(arr)


def get_embedder() -> BaseEmbedder:
    """Instantiate the configured embedding provider."""
    provider = settings.embedding_provider.lower()
    if provider == "openai":
        if not settings.openai_api_key:
            raise ValueError("EMBEDDING_PROVIDER=openai requires OPENAI_API_KEY to be set.")
        return OpenAIEmbedder(
            api_key=settings.openai_api_key,
            model_name=settings.embedding_model,
            batch_size=settings.embedding_batch_size,
        )
    return SentenceTransformerEmbedder(
        model_name=settings.embedding_model,
        batch_size=settings.embedding_batch_size,
    )
