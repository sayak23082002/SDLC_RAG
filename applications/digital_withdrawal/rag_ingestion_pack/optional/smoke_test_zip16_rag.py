#!/usr/bin/env python3
"""Run retrieval smoke tests against the RAGStore shipped in the analyzed ZIP.
Usage: python smoke_test_zip16_rag.py /path/to/extracted/Digital-Withdrawal-main
"""
from pathlib import Path
import json, sys, tempfile
ROOT=Path(__file__).resolve().parents[1]
repo=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else None
if not repo or not (repo/'backend/app/rag.py').exists(): raise SystemExit('Pass extracted repository path')
sys.path.insert(0,str(repo))
from backend.app.database import Database
from backend.app.rag import RAGStore

tests=[
('R01','business capabilities personas Digital Withdrawal member administrator approver',['DW-KB-001','DW-SDD-001']),
('R02','full withdrawal workflow decision routes hard stop eligibility identity tax bank risk human review',['DW-KB-002','DW-KB-003','DW-KB-011']),
('R03','current architecture services ports React Vite BFF Withdrawal API Tenant Identity SQLite',['DW-SDD-001','DW-KB-004']),
('R04','security tenancy JWT BFF session approval four eyes requester cannot approve own withdrawal',['DW-KB-007','DW-KB-011']),
('R05','eligibility identity tax destination account balance risk policy deterministic business rules',['DW-KB-011','DW-KB-003','DW-KB-002']),
('R06','member administrator approver frontend user journeys',['DW-KB-009','DW-KB-001']),
('R07','data persistence audit workflows approvals documents chunks mock executions hash chain',['DW-KB-006','DW-KB-007']),
('R08','non functional production boundaries IAM MFA managed database WAF resilience',['DW-KB-012','DW-KB-007']),
('R09','release audit acceptance tests regression current state evidence',['DW-KB-010']),
('R10','RAG evidence retrieval chunking semantic lexical optional LLM deterministic fallback',['DW-KB-008','DW-KB-003']),
]
with tempfile.TemporaryDirectory() as td:
    db=Database(Path(td)/'rag.db'); db.initialize(); store=RAGStore(db,chunk_size=900,overlap=140)
    title_to_id={}
    for line in (ROOT/'manifests/ingestion_records.jsonl').read_text(encoding='utf-8').splitlines():
        if not line.strip(): continue
        item=json.loads(line); meta=item['metadata']; title_to_id[meta['title']]=meta['document_id']
        store.ingest(ROOT/item['path'],title=meta['title'],collection=item['collection'],metadata=meta,tenant_id='tenant-demo')
    failures=0
    for tid,q,expected in tests:
        results=store.search(q,top_k=5,collection='digital_withdrawal',tenant_id='tenant-demo')
        got=[title_to_id.get(r['title'],r['title']) for r in results]
        top3=got[:3]; ok=any(e in top3 for e in expected)
        print(f"{tid} {'PASS' if ok else 'FAIL'} top3={top3}")
        if not ok: failures+=1
    if failures: raise SystemExit(f'{failures} retrieval smoke tests failed')
    print(f'PASS: {len(tests)} retrieval smoke tests')
