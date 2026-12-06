#!/usr/bin/env python3
"""Reference utility: ingest the curated pack using the RAGStore shipped in the analyzed ZIP.
This is a compatibility helper, not the required target Release-1 RAG architecture.
Usage: python ingest_with_zip16_rag.py /path/to/extracted/Digital-Withdrawal-main [db_path]
"""
from pathlib import Path
import json, sys
ROOT=Path(__file__).resolve().parents[1]
repo=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else None
if not repo or not (repo/'backend/app/rag.py').exists():
    raise SystemExit('Pass the extracted Digital-Withdrawal-main repository path as argument 1')
sys.path.insert(0,str(repo))
from backend.app.database import Database
from backend.app.rag import RAGStore

db_path=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else ROOT/'optional/zip16_compat_rag.db'
if db_path.exists(): db_path.unlink()
db=Database(db_path); db.initialize(); store=RAGStore(db,chunk_size=900,overlap=140)
count=0
for line in (ROOT/'manifests/ingestion_records.jsonl').read_text(encoding='utf-8').splitlines():
    if not line.strip(): continue
    item=json.loads(line); meta=item['metadata']
    result=store.ingest(ROOT/item['path'],title=meta['title'],collection=item['collection'],metadata=meta,tenant_id='tenant-demo')
    print(meta['document_id'], result['chunks'], item['path']); count+=1
print(f'Ingested {count} curated documents into {db_path}')
