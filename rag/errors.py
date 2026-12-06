"""Typed errors shared by the curated RAG flow and the Knowledge Hub.

CP policy (consistency over availability): when a backend (Chroma / Ollama) fails, the caller gets an
explicit error. Nothing is swallowed and no partial, empty or stale result is returned as if it were valid.
"""
from __future__ import annotations


class RagBackendError(RuntimeError):
    """Chroma or the embedding provider failed. Mapped to HTTP 503."""


class KnowledgeValidationError(ValueError):
    """The request is malformed. Mapped to HTTP 400."""


class KnowledgeNotFoundError(LookupError):
    """A requested document or section does not exist (or is not visible to the caller). HTTP 404."""


class KnowledgeBackendError(RagBackendError):
    """Knowledge Hub flavour of RagBackendError."""
