import json,pathlib,urllib.request,concurrent.futures,collections,hashlib
root=pathlib.Path('data/theoremqa');rows=json.loads((root/'theoremqa_test.json').read_text());paths=sorted({r['explanation'] for r in rows if isinstance(r.get('explanation'),str) and r['explanation'].startswith('solutions/')})
def fetch(name):
 target=root/name;target.parent.mkdir(parents=True,exist_ok=True)
 if target.exists():return {'path':name,'bytes':target.stat().st_size}
 url='https://raw.githubusercontent.com/wenhuchen/TheoremQA/main/'+name
 try:
  data=urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'LandscapeProblemBook/0.2'}),timeout=30).read();target.write_bytes(data);return {'path':name,'url':url,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}
 except Exception as exc:return {'path':name,'error':str(exc)}
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:result=list(pool.map(fetch,paths))
(root/'solution_manifest.json').write_text(json.dumps(result,indent=2));print('solution assets',len(result),'types',dict(collections.Counter(pathlib.Path(x).suffix for x in paths)),'errors',[x for x in result if 'error' in x]);print('txt sample');print(next((root/x).read_text(encoding='utf-8')[:1700] for x in paths if x.endswith('.txt')))
