#!/usr/bin/env python3
"""Read-only ChromaDB collection exporter. Requires chromadb in the AVD Python environment."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path


def export_collection(db_path, collection_name, output, batch_size):
    import chromadb

    client = chromadb.PersistentClient(path=str(Path(db_path).resolve()))
    collection = client.get_collection(name=collection_name)
    total = collection.count()
    rows = []
    for offset in range(0, total, batch_size):
        data = collection.get(
            limit=batch_size,
            offset=offset,
            include=["documents", "metadatas"],
        )
        ids = data.get("ids") or []
        docs = data.get("documents") or [None] * len(ids)
        metas = data.get("metadatas") or [None] * len(ids)
        for chroma_id, doc, metadata in zip(ids, docs, metas):
            metadata = metadata or {}
            document_id = next((metadata.get(k) for k in (
                "document_id", "source_document_id", "doc_id", "source_id"
            ) if metadata.get(k) is not None), None)
            chunk_id = next((metadata.get(k) for k in (
                "chunk_id", "chunk_index_id", "source_chunk_id"
            ) if metadata.get(k) is not None), None)
            rows.append({
                "chroma_record_id": chroma_id,
                "chunk_id": chunk_id,
                "document_id": document_id,
                "chunk_text": doc,
                "metadata": metadata,
            })
    payload = {
        "collection": collection_name,
        "database_path": str(Path(db_path).resolve()),
        "exported_at_utc": datetime.now(timezone.utc).isoformat(),
        "collection_count": total,
        "exported_count": len(rows),
        "records": rows,
    }
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print(f"Exported {len(rows)}/{total} records to {out.resolve()}")
    if any(r["chunk_id"] is None for r in rows):
        print("NOTE: Some chunks have no explicit chunk_id metadata; preserved chroma_record_id and full metadata.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db-path", required=True, help="Existing AVD Chroma persistent directory")
    parser.add_argument("--collection", default="digital_withdrawal")
    parser.add_argument("--output", default="avd_rag_chunks_export.json")
    parser.add_argument("--batch-size", type=int, default=250)
    args = parser.parse_args()
    export_collection(args.db_path, args.collection, args.output, args.batch_size)
