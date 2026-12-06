#!/usr/bin/env python3
"""Build independent lexical query pools; vector/full retriever runs must be supplied by AVD."""
import argparse,json,re,collections,pathlib

def tok(t):return set(re.findall(r"[a-z0-9_]+",t.lower()))
def main():
 p=argparse.ArgumentParser();p.add_argument('--passages',required=True);p.add_argument('--candidates',required=True);p.add_argument('--out',required=True);p.add_argument('--permitted',required=True);a=p.parse_args()
 ps=[json.loads(l) for l in open(a.passages,encoding='utf8') if l.strip()]; allowed=set(a.permitted.split(','));ps=[x for x in ps if x['document_id'] in allowed and x.get('heading_path')!='(root)']
 cs=[json.loads(l) for l in open(a.candidates,encoding='utf8') if l.strip()]
 with open(a.out,'w',encoding='utf8') as out:
  for c in cs:
   q=tok(c['query']); scored=sorted(ps,key=lambda x:len(q&tok(x['text']))/(len(q|tok(x['text'])) or 1),reverse=True)
   source=[c.get('primary_passage_id')]+c.get('extra_passage_ids',[])
   ids=list(dict.fromkeys([x['passage_id'] for x in scored[:20]]+[x for x in source if x]));out.write(json.dumps({'test_id':c['case_id'],'query':c['query'],'lexical_pool_ids':ids,'vector_pool_ids':None,'full_pipeline_pool_ids':None,'judge_1':None,'judge_2':None,'status':'awaiting_AVD_vector_full_and_independent_judges'})+'\n')
 print('Lexical pools created:',len(cs),'— NOT independently judged or complete.')
if __name__=='__main__':main()
