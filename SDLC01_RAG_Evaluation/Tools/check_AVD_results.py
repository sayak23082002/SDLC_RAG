#!/usr/bin/env python3
import json,sys
if len(sys.argv)<2:raise SystemExit('Usage: python check_AVD_results.py retrieved.jsonl')
count=0
for line in open(sys.argv[1],encoding='utf8'):
 if not line.strip():continue
 x=json.loads(line)
 assert isinstance(x['test_id'],str) and isinstance(x['retrieved'],list)
 for p in x['retrieved']:assert 'passage_id' in p and 'document_id' in p
 count+=1
print('Valid retrieval rows:',count)
