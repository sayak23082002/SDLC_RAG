"""Vector-store abstraction and Chroma adapter."""
from __future__ import annotations

import re

from typing import Any, Protocol

from .config import Settings

def partition_collection_name(base_collection: str, category: str | None = None, partitioned: bool = True) -> str:
    if not partitioned or not category:
        return base_collection
    slug = re.sub(r"[^a-z0-9]+", "_", category.strip().lower()).strip("_")
    return f"{base_collection}__{slug}"

class VectorStore(Protocol):
    client: Any

    def collection(self, name: str, create: bool = True, metadata: dict[str, Any] | None = None): ...


class ChromaStore:
    def __init__(self, client=None, settings: Settings | None = None):
        self.settings = settings or Settings.from_env()
        if client is None:
            import chromadb

            if self.settings.chroma_mode == "persistent":
                client = chromadb.PersistentClient(path=self.settings.chroma_path)
            elif self.settings.chroma_mode == "http":
                client = chromadb.HttpClient(host=self.settings.chroma_host, port=self.settings.chroma_port)
            else:
                raise ValueError("CHROMA_MODE must be persistent or http")
        self.client = client

    def collection(self, name: str, create: bool = True, metadata: dict[str, Any] | None = None):
        if create:
            merged_meta = {"hnsw:space": "cosine"}
            if metadata:
                merged_meta.update(metadata)
            col = self.client.get_or_create_collection(name=name, metadata=merged_meta)
            # Verify existing collection has matching embedding model/dimension if already populated
            existing_meta = getattr(col, "metadata", None) or {}
            if metadata:
                for key in ("embedding_model", "embedding_dimension"):
                    if key in metadata and key in existing_meta and existing_meta[key] != metadata[key]:
                        raise ValueError(
                            f"Collection {name!r} {key} mismatch: existing={existing_meta[key]!r}, requested={metadata[key]!r}"
                        )
            return col
        return self.client.get_collection(name=name)

    def list_scope_collections(self, base_collection: str) -> list[str]:
        prefix = f"{base_collection}__"
        names: list[str] = []
        for item in self.client.list_collections():
            col_name = getattr(item, "name", str(item))
            if col_name == base_collection or col_name.startswith(prefix):
                names.append(col_name)
        return sorted(names)

