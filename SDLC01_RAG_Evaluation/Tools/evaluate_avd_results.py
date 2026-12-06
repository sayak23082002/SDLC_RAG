#!/usr/bin/env python3
"""Scores independent AVD retrieval logs against reviewed approved datasets. No invented metrics."""
import argparse,json,math,collections,statistics,random,hashlib

def read_cases(path):
 d=json.load(open(path,encoding='utf8'))
 if d.get('validation_status') or 'provisional' in str(d.get('dataset_version','')).lower():raise SystemExit('BLOCKED: dataset is provisional; supply approved dataset after S6-S9')
 return d['test_cases']
def score(case,retrieved,k):
 ids=[r['passage_id'] for r in retrieved[:k]]
 if case.get('must_not_retrieve'):return {'gate_pass':int(not any(r.get('document_id') in case['must_not_retrieve'] for r in retrieved))}
 if case.get('expect_empty'):return {'negative_empty':int(not retrieved)}
 labels={t['passage_id']:t['grade'] for t in case['expected_targets']}
 rank=next((i+1 for i,x in enumerate(ids) if labels.get(x,0)>=2),None)
 hit=sum(labels.get(x,0)>=2 for x in ids)
 rel=sum(v>=2 for v in labels.values())
 dcg=sum((2**labels.get(x,0)-1)/math.log2(i+2) for i,x in enumerate(ids)); ideal=sorted(labels.values(),reverse=True)[:k];idcg=sum((2**v-1)/math.log2(i+2) for i,v in enumerate(ideal))
 return {'mrr':1/rank if rank else 0,'recall':hit/rel if rel else 0,'precision':hit/k,'ndcg':dcg/idcg if idcg else 0}
def main():
 p=argparse.ArgumentParser();p.add_argument('--dataset',required=True);p.add_argument('--results',required=True,help='JSONL: {test_id,retrieved:[{passage_id,document_id},...]}');p.add_argument('--output',required=True);a=p.parse_args()
 cases=read_cases(a.dataset); logs={x['test_id']:x for x in map(json.loads,open(a.results,encoding='utf8'))}; missing=[c['test_id'] for c in cases if c['test_id'] not in logs]
 if missing:raise SystemExit('Missing AVD results for: '+','.join(missing))
 report={'case_count':len(cases),'by_k':{},'gates_failed':[]}
 for k in (1,3,5,10):
  rows=[(c,score(c,logs[c['test_id']]['retrieved'],k)) for c in cases]
  bytype=collections.defaultdict(list)
  for c,s in rows:bytype[c['query_type']].append(s)
  report['by_k'][str(k)]={t:{metric:round(statistics.mean(s[metric] for s in values if metric in s),5) for metric in sorted(set().union(*(s.keys() for s in values)))} for t,values in bytype.items()}
  if k==10:report['gates_failed']=[c['test_id'] for c,s in rows if s.get('gate_pass')==0]
 json.dump(report,open(a.output,'w'),indent=2);print(json.dumps(report,indent=2));raise SystemExit(bool(report['gates_failed']))
if __name__=='__main__':main()
