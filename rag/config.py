"""Environment-backed runtime settings for the generic SEL SDLC RAG subsystem."""
from __future__ import annotations

import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


def env(name: str, default: str | int | float) -> str:
    return os.environ.get(name, str(default))


@dataclass(frozen=True)
class Settings:
    chroma_mode: str = "persistent"
    chroma_path: str = "./chroma_data"
    # chroma_host: str = "10.73.83.97"
    chroma_host: str = "192.168.29.237"
    chroma_port: int = 8000
    # ollama_url: str = "http://10.73.83.83:11434"
    ollama_url: str = "http://127.0.0.1:11434"
    embedding_model: str = "mxbai-embed-large"
    embedding_dimension: int = 1024
    chunk_size: int = 900
    chunk_overlap: int = 140
    retrieval_candidate_multiplier: int = 8
    retrieval_min_candidates: int = 25
    policy_priority_bonus: float = 0.05
    canonical_curated_bonus: float = 0.03
    curated_bonus: float = 0.01
    embedding_batch_size: int = 32
    embedding_timeout_sec: float = 60.0
    embedding_max_retries: int = 3
    max_cosine_distance: float = 0.65
    lexical_weight: float = 0.15
    partition_by_category: bool = True

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            chroma_mode=env("CHROMA_MODE", "persistent").strip().lower(),
            chroma_path=env("CHROMA_PATH", "./chroma_data"),
            # chroma_host=env("CHROMA_HOST", "10.73.83.97"),
            chroma_host=env("CHROMA_HOST", "192.168.29.237"),
            chroma_port=int(env("CHROMA_PORT", 8000)),
            # ollama_url=env("OLLAMA_URL", "http://10.73.83.83:11434").rstrip("/"),
            ollama_url=env("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/"),
            embedding_model=env("EMBEDDING_MODEL", "mxbai-embed-large"),
            embedding_dimension=int(env("EMBEDDING_DIMENSION", 1024)),
            chunk_size=int(env("CHUNK_SIZE", 900)),
            chunk_overlap=int(env("CHUNK_OVERLAP", 140)),
            retrieval_candidate_multiplier=int(env("RETRIEVAL_CANDIDATE_MULTIPLIER", 8)),
            retrieval_min_candidates=int(env("RETRIEVAL_MIN_CANDIDATES", 25)),
            policy_priority_bonus=float(env("POLICY_PRIORITY_BONUS", 0.05)),
            canonical_curated_bonus=float(env("CANONICAL_CURATED_BONUS", 0.03)),
            curated_bonus=float(env("CURATED_BONUS", 0.01)),
            embedding_batch_size=int(env("EMBEDDING_BATCH_SIZE", 32)),
            embedding_timeout_sec=float(env("EMBEDDING_TIMEOUT_SEC", 60.0)),
            embedding_max_retries=int(env("EMBEDDING_MAX_RETRIES", 3)),
            max_cosine_distance=float(env("MAX_COSINE_DISTANCE", 0.65)),
            lexical_weight=float(env("LEXICAL_WEIGHT", 0.15)),
            partition_by_category=env("PARTITION_BY_CATEGORY", "true").strip().lower() in ("true", "1", "yes"),
        )
