import pathlib,json,urllib.request,urllib.parse,difflib
root=pathlib.Path('data/theoremqa');url='https://api.github.com/repos/wenhuchen/TheoremQA/git/trees/main?recursive=1';tree=json.load(urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'LandscapeProblemBook/0.2'}),timeout=30));paths=[x['path'] for x in tree['tree'] if x['type']=='blob'];(root/'upstream_tree.json').write_text(json.dumps(tree))
manifest=json.loads((root/'solution_manifest.json').read_text());recovered=[]
for r in manifest:
 if 'error' not in r:continue
 name=r['path'];matches=[p for p in paths if p.casefold()==name.casefold()]
 if not matches and '\u2019' in name:matches=[p for p in paths if p.replace("'",'\u2019').casefold()==name.casefold()]
 if matches:
  actual=matches[0];url='https://raw.githubusercontent.com/wenhuchen/TheoremQA/main/'+urllib.parse.quote(actual)
  try:
   data=urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'LandscapeProblemBook/0.2'}),timeout=30).read();(root/name).write_bytes(data);r.pop('error');r.update(url=url,bytes=len(data),resolved_path=actual);recovered.append(name);continue
  except Exception:pass
 # Retry URL encoding for paths present literally in the source tree.
 if name in paths:
  try:
   url='https://raw.githubusercontent.com/wenhuchen/TheoremQA/main/'+urllib.parse.quote(name);data=urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'LandscapeProblemBook/0.2'}),timeout=30).read();(root/name).write_bytes(data);r.pop('error');r.update(url=url,bytes=len(data));recovered.append(name);continue
  except Exception:pass
 print(json.dumps({'missing':name,'similar_solution_paths':difflib.get_close_matches(name,[p for p in paths if p.startswith('solutions/')],n=2,cutoff=.65)},ensure_ascii=True))
(root/'solution_manifest.json').write_text(json.dumps(manifest,indent=2));print('recovered',len(recovered),'still missing',sum('error' in r for r in manifest))
