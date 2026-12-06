"""Idempotent curated-document ingestion into an application-scoped vector store."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .chunking import chunks
from .config import Settings
from .embeddings import OllamaEmbeddings
from .policy import consumer_metadata_key
from .validation import digest, validate_pack
from .vectorstore import ChromaStore, partition_collection_name



def _collection_metadata(context, manifest: dict[str, Any], embedder, settings: Settings) -> dict[str, Any]:
    return {
        "application_id": context.application_id,
        "application_version": context.application_version,
        "rag_scope_id": context.rag_scope_id,
        "embedding_model": getattr(embedder, "model", settings.embedding_model),
        "embedding_dimension": int(getattr(embedder, "dimension", settings.embedding_dimension)),
        "managed_by": "sel-sdlc-rag",
        "manifest_version": str(manifest.get("manifest_version", "")),
        "hnsw:space": "cosine",
    }

def _build_chunk_id(context, document: dict[str, Any], index: int) -> str:
    module_key = str(document.get("module_id") or document["knowledge_category"]).strip()
    version = str(document.get("version") or document.get("content_sha256", "")[:8]).strip()
    return f"{context.application_id}:{context.rag_scope_id}:{module_key}:{document['document_id']}:v{version}:c{index:04d}"


def _ingest_single_document(pack: Path, context, manifest: dict[str, Any], document: dict[str, Any], store, embedder, settings: Settings) -> tuple[bool, int, str]:
    base_collection = context.collection_name or manifest["collection"]
    target_col_name = partition_collection_name(
        base_collection,
        document.get("module_id") or document["knowledge_category"],
        settings.partition_by_category,
    )
    meta_header = _collection_metadata(context, manifest, embedder, settings)
    meta_header["partition_category"] = str(document.get("module_id") or document["knowledge_category"])
    collection = store.collection(target_col_name, create=True, metadata=meta_header)

    # Flush any explicitly superseded document IDs in this partition first
    for old_id in document.get("supersedes_document_ids") or []:
        old_rows = collection.get(where={"document_id": old_id}, include=[])
        if old_rows.get("ids"):
            collection.delete(ids=list(old_rows["ids"]))

    existing = collection.get(where={"document_id": document["document_id"]}, include=["metadatas"])
    existing_ids = list(existing.get("ids") or [])
    existing_metas = list(existing.get("metadatas") or [])
    if existing_ids and all(m.get("content_sha256") == document["content_sha256"] for m in existing_metas):
        return False, 0, target_col_name

    source = Path(pack) / document["file"]
    text = source.read_text(encoding="utf-8-sig")
    parts = chunks(text, settings.chunk_size, settings.chunk_overlap)
    contextualized_inputs = [
        f"Title: {document['title']} | Category: {document['knowledge_category']} | Section: {heading_path}\n\n{body}"
        for heading_path, body in parts
    ]
    vectors = embedder.embed(contextualized_inputs)

    ids: list[str] = []
    metadatas: list[dict[str, Any]] = []
    texts: list[str] = []
    module_key = str(document.get("module_id") or document["knowledge_category"])
    doc_version = str(document.get("version") or document.get("content_sha256", "")[:8])

    for index, (heading_path, body) in enumerate(parts):
        chunk_id = _build_chunk_id(context, document, index)
        ids.append(chunk_id)
        texts.append(body)
        metadata = {
            key: value
            for key, value in document.items()
            if isinstance(value, (str, int, float, bool)) and key != "enabled"
        }
        metadata.update(
            application_id=context.application_id,
            application_version=context.application_version,
            rag_scope_id=context.rag_scope_id,
            module_id=module_key,
            version=doc_version,
            chunk_id=chunk_id,
            chunk_index=index,
            heading_path=heading_path,
            section=heading_path,
            source_path=document["file"],
            source_paths=json.dumps(document.get("source_paths", []), ensure_ascii=False),
            consumer_agents=json.dumps(document.get("consumer_agents", []), ensure_ascii=False),
            synthetic_only=bool(document.get("synthetic_only", True)),
            sensitivity=document.get("sensitivity", "unspecified"),
        )
        for agent in document.get("consumer_agents", []):
            metadata[consumer_metadata_key(agent)] = True
        metadatas.append(metadata)

    if ids:
        collection.upsert(ids=ids, documents=texts, embeddings=vectors, metadatas=metadatas)
    stale_ids = [item for item in existing_ids if item not in set(ids)]
    if stale_ids:
        collection.delete(ids=stale_ids)

    return True, len(ids), target_col_name


def ingest(pack, profile, store=None, embedder=None, rebuild: bool = False, confirm_collection: str | None = None):
    context, manifest, documents = validate_pack(pack, profile)
    settings = Settings.from_env()
    store = store or ChromaStore(settings=settings)
    embedder = embedder or OllamaEmbeddings(settings=settings)
    base_collection = context.collection_name or manifest["collection"]

    if rebuild:
        if confirm_collection != base_collection:
            raise ValueError(f"Rebuild is destructive. Pass explicit confirmation for collection {base_collection!r}.")
        for col_name in store.list_scope_collections(base_collection):
            store.client.delete_collection(name=col_name)

    stats = {"documents": len(documents), "updated": 0, "unchanged": 0, "chunks": 0, "pruned_chunks": 0, "collections": []}
    touched_collections: set[str] = set()

    for document in documents:
        updated, count, col_name = _ingest_single_document(Path(pack), context, manifest, document, store, embedder, settings)
        touched_collections.add(col_name)
        if updated:
            stats["updated"] += 1
            stats["chunks"] += count
        else:
            stats["unchanged"] += 1

    # Prune orphan chunks from documents removed or disabled in manifest across all scope partitions
    active_doc_ids = {doc["document_id"] for doc in documents}
    for col_name in store.list_scope_collections(base_collection):
        col = store.collection(col_name, create=False)
        rows = col.get(
            where={"$and": [{"application_id": context.application_id}, {"rag_scope_id": context.rag_scope_id}]},
            include=["metadatas"],
        )
        orphan_ids = [
            cid for cid, meta in zip(rows.get("ids") or [], rows.get("metadatas") or [])
            if meta.get("document_id") not in active_doc_ids
        ]
        if orphan_ids:
            col.delete(ids=orphan_ids)
            stats["pruned_chunks"] += len(orphan_ids)

    stats["collections"] = sorted(touched_collections)
    return stats


def flush_documents(pack, profile, document_ids: list[str], store=None) -> dict[str, Any]:
    """Surgically flush specific expired/retired document_ids without touching other documents in the module cluster."""
    from .profile import ProfileService, load_yaml
    pack_path = Path(pack)
    manifest = load_yaml(pack_path / "manifests" / "rag_ingestion_manifest.yaml")
    context = ProfileService().load(profile, manifest)
    settings = Settings.from_env()
    store = store or ChromaStore(settings=settings)
    base_collection = context.collection_name or manifest["collection"]

    target_set = {d.strip() for d in document_ids if d.strip()}
    if not target_set:
        raise ValueError("document_ids to flush must not be empty")

    flushed_chunks = 0
    affected_collections: list[str] = []
    for col_name in store.list_scope_collections(base_collection):
        col = store.collection(col_name, create=False)
        rows = col.get(where={"document_id": {"$in": list(target_set)}}, include=[])
        ids_to_delete = list(rows.get("ids") or [])
        if ids_to_delete:
            col.delete(ids=ids_to_delete)
            flushed_chunks += len(ids_to_delete)
            affected_collections.append(col_name)

    return {
        "application_id": context.application_id,
        "flushed_document_ids": sorted(target_set),
        "flushed_chunks": flushed_chunks,
        "affected_collections": affected_collections,
    }


def replace_document(
    pack,
    profile,
    old_document_ids: list[str],
    new_document_ids: list[str],
    store=None,
    embedder=None,
) -> dict[str, Any]:
    """Flush expired document_ids (e.g. POL-AUTH-V1) and ingest only the replacement document_ids (e.g. POL-AUTH-V2)."""
    settings = Settings.from_env()
    store = store or ChromaStore(settings=settings)
    embedder = embedder or OllamaEmbeddings(settings=settings)

    flush_report = flush_documents(pack, profile, old_document_ids, store=store)
    context, manifest, documents = validate_pack(pack, profile)
    by_id = {doc["document_id"]: doc for doc in documents}

    missing = [doc_id for doc_id in new_document_ids if doc_id not in by_id]
    if missing:
        raise ValueError(f"Replacement document_ids not found or not enabled in manifest: {missing}")

    ingested_chunks = 0
    updated_docs: list[str] = []
    for doc_id in new_document_ids:
        _, count, _ = _ingest_single_document(Path(pack), context, manifest, by_id[doc_id], store, embedder, settings)
        ingested_chunks += count
        updated_docs.append(doc_id)

    return {
        **flush_report,
        "ingested_document_ids": updated_docs,
        "ingested_chunks": ingested_chunks,
    }

