import pathlib,json,urllib.request,zipfile,concurrent.futures,hashlib
root=pathlib.Path('.book_tools');root.mkdir(exist_ok=True)
d=json.loads(pathlib.Path('tmp/pdfs/tectonic_release.json').read_text());asset=next(a for a in d['assets'] if 'x86_64-pc-windows-msvc' in a['name'])
archive=root/asset['name']
if not archive.exists():
 archive.write_bytes(urllib.request.urlopen(urllib.request.Request(asset['browser_download_url'],headers={'User-Agent':'LandscapeProblemBook/0.2'}),timeout=60).read())
with zipfile.ZipFile(archive) as z:
 for name in z.namelist():
  if name.endswith('tectonic.exe'):(root/'tectonic.exe').write_bytes(z.read(name))
rows=json.load(open('data/theoremqa/theoremqa_test.json',encoding='utf-8'));base=pathlib.Path('data/theoremqa');pictures=sorted({r['Picture'] for r in rows if r.get('Picture')});errors=[]
def fetch(pic):
 target=base/pic;target.parent.mkdir(parents=True,exist_ok=True)
 if target.exists():return {'path':pic,'bytes':target.stat().st_size}
 for source in ['https://raw.githubusercontent.com/wenhuchen/TheoremQA/main/','https://raw.githubusercontent.com/TIGER-AI-Lab/TheoremQA/main/']:
  try:
   data=urllib.request.urlopen(urllib.request.Request(source+pic,headers={'User-Agent':'LandscapeProblemBook/0.2'}),timeout=30).read();target.write_bytes(data);return {'path':pic,'bytes':len(data),'url':source+pic,'sha256':hashlib.sha256(data).hexdigest()}
  except Exception as exc:last=str(exc)
 return {'path':pic,'error':last}
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:results=list(pool.map(fetch,pictures))
(base/'image_manifest.json').write_text(json.dumps(results,indent=2));print('images',len(results),'errors',[r for r in results if 'error' in r]);print('compiler',root/'tectonic.exe')
