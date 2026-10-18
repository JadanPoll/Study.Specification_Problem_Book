import pathlib,sys,json,collections,urllib.parse
sys.path.insert(0,str(pathlib.Path('src/pbg_minimal') if pathlib.Path('src/pbg_minimal').is_dir() else pathlib.Path('pbg_minimal')))
from wikipedia import Client
root=pathlib.Path('data/theoremqa');rows=json.loads((root/'theoremqa_test.json').read_text(encoding='utf-8'));client=Client(root/'wiki_responses')
labels=sorted({r['theorem'] for r in rows});mapping={}
for start in range(0,len(labels),20):
 batch=labels[start:start+20];data=client.get(action='query',titles='|'.join(batch),redirects=1,prop='info|pageprops|extracts',inprop='url',exintro=1,explaintext=1,exlimit=20)
 q=data.get('query',{});pages={p['title']:p for p in q.get('pages',[])}
 redirects={r['from']:r['to'] for r in q.get('normalized',[])+q.get('redirects',[])}
 for label in batch:
  title=label;seen=set()
  while title in redirects and title not in seen:seen.add(title);title=redirects[title]
  page=pages.get(title,{})
  if page and 'missing' not in page and 'disambiguation' not in page.get('pageprops',{}):
   mapping[label]={'status':'resolved_title_or_redirect','title':page['title'],'pageid':page['pageid'],'revision':page.get('lastrevid'),'url':page.get('fullurl'),'extract':page.get('extract','')}
  else:mapping[label]={'status':'unresolved','requested_title':label,'candidates':[]}
 print('Wikipedia labels',min(start+20,len(labels)),'/',len(labels),flush=True)
# Search unresolved names for actual article candidates; do not silently equate them.
for label,item in mapping.items():
 if item['status']!='unresolved':continue
 data=client.get(action='query',list='search',srsearch=label,srlimit=2,srprop='')
 item['candidates']=[{'title':p['title'],'pageid':p['pageid'],'url':'https://en.wikipedia.org/wiki/'+urllib.parse.quote(p['title'].replace(' ','_'))} for p in data.get('query',{}).get('search',[])]
(root/'wiki_theorems.json').write_text(json.dumps(mapping,ensure_ascii=False,indent=2),encoding='utf-8')
normalized=[]
for i,r in enumerate(rows):
 explanation=r.get('explanation');explanation='' if explanation in [None,'','NONE'] else str(explanation)
 normalized.append({'id':i+1,'source_id':r['id'],'problem':r['Question'],'solution':explanation,'answer':r['Answer'],'field':r['field'],'subfield':r['subfield'],'theorem':r['theorem'],'picture':r.get('Picture'),'source':r.get('source','')})
(root/'normalized.json').write_text(json.dumps(normalized,ensure_ascii=False,indent=2),encoding='utf-8');print(collections.Counter(v['status'] for v in mapping.values()))
