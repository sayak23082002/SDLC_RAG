"""Embedding provider abstraction and Ollama implementation."""
from __future__ import annotations

from typing import Protocol

import requests

from .config import Settings

from functools import lru_cache
import time
import httpx



class EmbeddingProvider(Protocol):
    model: str
    dimension: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class OllamaEmbeddings:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or Settings.from_env()
        self.url = self.settings.ollama_url
        self.model = self.settings.embedding_model
        self.dimension = self.settings.embedding_dimension
        self._client = httpx.Client(
            base_url=self.url,
            timeout=httpx.Timeout(connect=5.0, read=self.settings.embedding_timeout_sec, write=10.0, pool=5.0),
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )
        self._cached_single = lru_cache(maxsize=512)(self._embed_single)

    def _post_batch(self, batch: list[str]) -> list[list[float]]:
        last_exc: Exception | None = None
        for attempt in range(self.settings.embedding_max_retries):
            try:
                response = self._client.post("/api/embed", json={"model": self.model, "input": batch})
                if response.status_code in {429, 502, 503, 504}:
                    raise httpx.HTTPStatusError("Transient Ollama HTTP error", request=response.request, response=response)
                response.raise_for_status()
                vectors = response.json().get("embeddings")
                if not isinstance(vectors, list) or len(vectors) != len(batch) or any(len(v) != self.dimension for v in vectors):
                    raise ValueError(f"Embedding count/dimension mismatch; expected {len(batch)}x{self.dimension}")
                return vectors
            except (httpx.RequestError, httpx.HTTPStatusError) as exc:
                last_exc = exc
                if attempt < self.settings.embedding_max_retries - 1:
                    time.sleep(min(0.5 * (2 ** attempt), 5.0))
        raise RuntimeError(f"Ollama embedding failed after {self.settings.embedding_max_retries} attempts") from last_exc

    def _embed_single(self, text: str) -> tuple[float, ...]:
        return tuple(self._post_batch([text])[0])

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if len(texts) == 1:
            return [list(self._cached_single(texts[0].strip()))]
        batch_size = max(1, self.settings.embedding_batch_size)
        all_vectors: list[list[float]] = []
        for i in range(0, len(texts), batch_size):
            all_vectors.extend(self._post_batch(texts[i : i + batch_size]))
        return all_vectors
