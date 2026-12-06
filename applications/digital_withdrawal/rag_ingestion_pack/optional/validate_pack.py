#!/usr/bin/env python3
from pathlib import Path
import hashlib, json, re, sys
try:
    import yaml
except Exception as exc:
    print(f"FAIL: PyYAML required: {exc}"); sys.exit(2)

ROOT=Path(__file__).resolve().parents[1]
profile=yaml.safe_load((ROOT/'application_profile/Digital_Withdrawal_Application_Profile_FINAL.yaml').read_text(encoding='utf-8'))['application_profile']
manifest=yaml.safe_load((ROOT/'manifests/rag_ingestion_manifest.yaml').read_text(encoding='utf-8'))
records=manifest.get('documents') or manifest.get('ingestion_documents') or next(v for v in manifest.values() if isinstance(v,list) and v and isinstance(v[0],dict) and 'file' in v[0])
required={'document_id','title','knowledge_category','consumer_agents','canonicality','source_paths','content_sha256'}
errors=[]; ids=set()
if profile.get('application_id')!='DIGITAL_WITHDRAWAL': errors.append('profile application_id mismatch')
if profile.get('rag_scope_id')!='digital_withdrawal': errors.append('profile rag_scope_id mismatch')
if profile.get('application_version')!='release-baseline-2026-09-26': errors.append('profile application_version mismatch')
for rec in records:
    missing=required-set(rec)
    if missing: errors.append(f"{rec.get('file')}: missing {sorted(missing)}")
    did=rec.get('document_id')
    if did in ids: errors.append(f'duplicate document_id {did}')
    ids.add(did)
    p=ROOT/rec['file']
    if not p.exists(): errors.append(f'missing file {rec["file"]}'); continue
    actual=hashlib.sha256(p.read_bytes()).hexdigest()
    if actual!=rec.get('content_sha256'): errors.append(f'hash mismatch {rec["file"]}')
    txt=p.read_text(encoding='utf-8',errors='replace')
    # Specific raw legacy identifiers and the known prototype CR name must not be embedded in ingestable body content.
    forbidden=[r'/api/sdlc', r'\bsdlc_runs\b', r'Beneficiary Nomination', r'SdlcFactory']
    for pattern in forbidden:
        if re.search(pattern,txt,re.I): errors.append(f'forbidden baseline content {pattern!r} in {rec["file"]}')
if errors:
    print('FAIL')
    for e in errors: print('-',e)
    sys.exit(1)
print(f'PASS: {len(records)} ingestable curated documents validated; profile scope and hashes consistent.')
