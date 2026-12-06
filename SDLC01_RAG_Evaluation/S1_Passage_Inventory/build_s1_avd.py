from pathlib import Path
import sys,collections,hashlib,json,yaml,csv
root=Path('/mnt/data/sdlc01_inventory/sdlc-rag')
sys.path.insert(0,str(root))
from rag.chunking import chunks
pack=root/'applications/digital_withdrawal/rag_ingestion_pack'
m=pack/'manifests/rag_ingestion_manifest.yaml'
manifest=yaml.safe_load(m.read_text(encoding='utf-8-sig'))
inv=[]
for d in manifest['documents']:
 if not d.get('enabled',True): continue
 body=(pack/d['file']).read_text(encoding='utf-8-sig')
 by=collections.OrderedDict()
 for heading,part in chunks(body,900,140):by.setdefault(heading,[]).append(part)
 for order,(heading,bodies) in enumerate(by.items()):
  t='\n'.join(bodies)
  inv.append({'passage_id': f"{d['document_id']}::{hashlib.sha1(heading.encode()).hexdigest()[:8]}",'document_id':d['document_id'],'heading_path':heading,'order':order,'text':t,'n_chars':len(t),'consumer_agents':d['consumer_agents'],'canonicality':d['canonicality'],'knowledge_category':d['knowledge_category']})
output=Path('/mnt/data/SDLC01_passages_AVD.jsonl')
with output.open('w',encoding='utf-8') as f:
 for x in inv:f.write(json.dumps(x,ensure_ascii=False)+'\n')
sha=hashlib.sha256(m.read_bytes()).hexdigest()
eli=[p for p in inv if p['heading_path']!='(root)' and p['n_chars']>=250 and 'SDLC-01' in p['consumer_agents']]
short=[p for p in inv if p['heading_path']!='(root)' and 150<=p['n_chars']<250 and 'SDLC-01' in p['consumer_agents']]
forbidden=[p for p in inv if p['heading_path']!='(root)' and p['n_chars']>=250 and 'SDLC-01' not in p['consumer_agents']]
summary={'corpus_version':sha,'manifest_path':'manifests/rag_ingestion_manifest.yaml','total_documents':len(set(p['document_id'] for p in inv)),'total_passages':len(inv),'root_passages':sum(p['heading_path']=='(root)' for p in inv),'passages_ge_150':sum(p['n_chars']>=150 for p in inv),'passages_ge_250':sum(p['n_chars']>=250 for p in inv),'sdlc01_eligible_ge250_nonroot':len(eli),'sdlc01_optional_150_249_nonroot':len(short),'sdlc01_prohibited_ge250_nonroot':len(forbidden),'eligible_by_document':dict(sorted(collections.Counter(p['document_id'] for p in eli).items())),'prohibited_by_document':dict(sorted(collections.Counter(p['document_id'] for p in forbidden).items()))}
Path('/mnt/data/SDLC01_S1_inventory_summary_AVD.json').write_text(json.dumps(summary,indent=2)+'\n')
print(json.dumps(summary,indent=2))
