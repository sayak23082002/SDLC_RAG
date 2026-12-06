#!/usr/bin/env python3
import json,sys,re,pathlib,collections
root=pathlib.Path(__file__).resolve().parents[1]
ps={p['passage_id']:p for p in map(json.loads,(root/'S1_Passage_Inventory/passages.jsonl').read_text(encoding='utf8').splitlines())}
cs=[json.loads(l) for l in (root/'S04_S05_Generated/S05_full_candidates.jsonl').read_text(encoding='utf8').splitlines() if l.strip()]
errors=[]; counts=collections.Counter()
for c in cs:
 counts[c['query_type']]+=1
 if not c.get('query') or not c.get('primary_passage_id') in ps:errors.append((c['case_id'],'query or passage absent'));continue
 for t in c.get('expected_targets_source_only',[]):
  p=ps.get(t['passage_id']);
  if not p:errors.append((c['case_id'],'missing target passage'));continue
  norm=lambda s:' '.join(s.lower().split())
  if norm(t['answer_span']) not in norm(p['text']):errors.append((c['case_id'],'answer span mismatch'))
  for a in t.get('anchors',[]):
   if norm(a) not in norm(p['text']):errors.append((c['case_id'],'anchor mismatch'))
 if c['query_type']=='paraphrase' and (c.get('overlap') is None or c['overlap']>.25): errors.append((c['case_id'],'paraphrase overlap threshold'))
 if c['query_type']=='single' and (c.get('overlap') is None or c['overlap']>.60): errors.append((c['case_id'],'single overlap threshold'))
 if re.search(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}',c['query']):errors.append((c['case_id'],'possible email'))
print(json.dumps({'cases':len(cs),'counts':counts,'errors':errors,'status':'PASS structural/source-only' if not errors else 'FAIL','caution':'independent judgments, negative verifier, and human review NOT done'},indent=2))
sys.exit(bool(errors))
