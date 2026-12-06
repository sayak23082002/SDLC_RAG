"""Logical, version-independent export/import for application RAG collections."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .config import Settings
from .validation import digest


def _json_bytes(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _embedding_to_list(value):
    if hasattr(value, "tolist"):
        return value.tolist()
    return list(value)


def export_collection(store, name, destination, application_context=None, manifest_path=None, profile_path=None):
    settings = Settings.from_env()
    entries = []
    for col_name in store.list_scope_collections(name):
        collection = store.collection(col_name, create=False)
        offset = 0
        while True:
            rows = collection.get(limit=500, offset=offset, include=["documents", "metadatas", "embeddings"])
            batch_ids = rows.get("ids") or []
            if not batch_ids:
                break
            for index, id_ in enumerate(batch_ids):
                entries.append(
                    {
                        "id": id_,
                        "partition_collection": col_name,
                        "document": rows["documents"][index],
                        "metadata": rows["metadatas"][index],
                        "embedding": [round(float(x), 7) for x in _embedding_to_list(rows["embeddings"][index])],
                    }
                )
            offset += len(batch_ids)

    records_sha256 = digest(_json_bytes(entries))
    build_metadata = {
        "exported_at_utc": datetime.now(timezone.utc).isoformat(),
        "embedding_provider": "ollama",
        "embedding_model": settings.embedding_model,
        "embedding_dimension": settings.embedding_dimension,
        "record_count": len(entries),
    }
    if application_context is not None:
        build_metadata.update(
            application_id=application_context.application_id,
            application_version=application_context.application_version,
            rag_scope_id=application_context.rag_scope_id,
        )
    if manifest_path:
        build_metadata["ingestion_manifest_sha256"] = digest(Path(manifest_path).read_bytes())
    if profile_path:
        build_metadata["application_profile_sha256"] = digest(Path(profile_path).read_bytes())

    payload = {
        "format": "sel-sdlc-rag-logical-v2",
        "collection": name,
        "build_metadata": build_metadata,
        "records_sha256": records_sha256,
        "records": entries,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    output = Path(destination)
    output.write_bytes(raw)
    output.with_suffix(output.suffix + ".sha256").write_text(digest(raw), encoding="ascii")
    return len(entries)


def import_collection(
    store,
    source,
    collection=None,
    replace=False,
    confirm_collection=None,
    expected_context=None,
):
    settings = Settings.from_env()
    source = Path(source)
    raw = source.read_bytes()
    checksum = source.with_suffix(source.suffix + ".sha256")
    if not checksum.exists() or checksum.read_text(encoding="ascii").strip() != digest(raw):
        raise ValueError("Export checksum mismatch")
    payload = json.loads(raw)
    if payload.get("format") != "sel-sdlc-rag-logical-v2":
        raise ValueError("Unsupported export format")

    build = payload.get("build_metadata") or {}
    if build.get("embedding_dimension") != settings.embedding_dimension:
        raise ValueError("Export embedding dimension does not match configured query embedding dimension")
    if build.get("embedding_model") != settings.embedding_model:
        raise ValueError("Export embedding model does not match configured query embedding model")
    if digest(_json_bytes(payload.get("records") or [])) != payload.get("records_sha256"):
        raise ValueError("Export records checksum mismatch")

    if expected_context is not None:
        expected = {
            "application_id": expected_context.application_id,
            "application_version": expected_context.application_version,
            "rag_scope_id": expected_context.rag_scope_id,
        }
        for key, value in expected.items():
            if build.get(key) != value:
                raise ValueError(f"Export {key} mismatch: expected {value!r}, got {build.get(key)!r}")

    name = collection or payload["collection"]
    if replace:
        if confirm_collection != name:
            raise ValueError(f"Replace import is destructive. Explicitly confirm collection {name!r}.")
        for col_name in store.list_scope_collections(name):
            store.client.delete_collection(name=col_name)

    base_meta = {
        key: value for key, value in build.items()
        if key in {"application_id", "application_version", "rag_scope_id", "embedding_model", "embedding_dimension"}
        and isinstance(value, (str, int, float, bool))
    }
    base_meta["managed_by"] = "sel-sdlc-rag"
    base_meta["hnsw:space"] = "cosine"

    records = payload.get("records") or []
    by_partition: dict[str, list[dict]] = {}
    for row in records:
        part_name = row.get("partition_collection") or name
        by_partition.setdefault(part_name, []).append(row)

    for part_name, part_records in by_partition.items():
        collection_obj = store.collection(part_name, create=True, metadata=base_meta)
        for offset in range(0, len(part_records), 100):
            batch = part_records[offset : offset + 100]
            collection_obj.upsert(
                ids=[row["id"] for row in batch],
                documents=[row["document"] for row in batch],
                metadatas=[row["metadata"] for row in batch],
                embeddings=[row["embedding"] for row in batch],
            )
    return len(records)