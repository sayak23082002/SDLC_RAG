#!/usr/bin/env python3
"""Validate S0-S3 handoff integrity. Run from any working directory."""
from pathlib import Path
import json,hashlib,collections,sys,yaml
ROOT=Path(__file__).resolve().parents[1]
def jlines(path):return [json.loads(l) for l in (ROOT/path).read_text(encoding='utf-8').splitlines() if l.strip()]
def main():
 manifest_bytes=(ROOT/'S0_AVD_Baseline/rag_ingestion_manifest_AVD.yaml').read_bytes()
 sha=hashlib.sha256(manifest_bytes).hexdigest()
 meta=json.loads((ROOT/'S0_AVD_Baseline/baseline.json').read_text())
 assert sha==meta['manifest_sha256'], 'manifest changed'
 m=yaml.safe_load(manifest_bytes);inv=jlines('S1_Passage_Inventory/passages.jsonl');plan=jlines('S3_Sampling_Plan/plan.jsonl')
 byid={p['passage_id']:p for p in inv};assert len(inv)==len(byid), 'duplicate passage IDs'
 permitted={d['document_id'] for d in m['documents'] if 'SDLC-01' in d['consumer_agents']}
 used=collections.Counter()
 for row in plan:
  p=byid[row['primary_passage_id']]
  assert p['document_id'] in permitted,(row['case_id'],'forbidden target')
  assert p['heading_path']!='(root)' and p['n_chars']>=250
  used[p['passage_id']]+=1
  for extra in row['extra_passage_ids']:
   assert extra in byid and byid[extra]['document_id'] in permitted
 assert max(used.values(),default=0)<=3,'primary passage overused'
 assert len(plan)==27
 print('PASS: manifest hash',sha)
 print('PASS: inventory',len(inv),'passages; plan',len(plan),'positive plan rows')
 print('NOTE: Live AVD Chroma IDs, retrieval policy and human labels remain unverified.')
if __name__=='__main__':
 try:main()
 except Exception as e:print('FAIL:',e);sys.exit(1)
