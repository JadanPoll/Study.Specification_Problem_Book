import pathlib,json,urllib.request,urllib.parse
root=pathlib.Path('data/theoremqa');tree=json.loads((root/'upstream_tree.json').read_text());paths={x['path'] for x in tree['tree'] if x['type']=='blob'};manifest=json.loads((root/'solution_manifest.json').read_text());aliases={}
for r in manifest:
 if 'error' not in r:continue
 name=r['path'];p=pathlib.PurePosixPath(name);variants=[str(p.with_name('maxku_'+p.name))]
 variants += [str(p.with_suffix(ext)) for ext in ['.txt','.png','.pdf']]
 variants += [str(p.with_name('maxku_'+p.stem+ext)) for ext in ['.txt','.png','.pdf']]
 if name=='solutions/asicek_model.png':variants.insert(0,'solutions/vasicek_model.png')
 found=list(dict.fromkeys(v for v in variants if v in paths))
 if len(found)==1:
  actual=found[0];url='https://raw.githubusercontent.com/wenhuchen/TheoremQA/main/'+urllib.parse.quote(actual);target=root/actual
  if not target.exists():target.write_bytes(urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'LandscapeProblemBook/0.2'}),timeout=30).read())
  aliases[name]=actual;r.pop('error');r.update(resolved_path=actual,url=url,bytes=target.stat().st_size)
 else:print('unresolved',name,'candidates',found)
(root/'solution_aliases.json').write_text(json.dumps(aliases,indent=2));(root/'solution_manifest.json').write_text(json.dumps(manifest,indent=2));print('remaining',sum('error' in r for r in manifest))
for r in manifest:
 if 'error' in r:print('missing',r['path'])
