import pathlib,urllib.request,json,hashlib,importlib.util
root=pathlib.Path('data/theoremqa');root.mkdir(parents=True,exist_ok=True)
base='https://raw.githubusercontent.com/TIGER-AI-Lab/TheoremQA/main/'
for name in ['theoremqa_test.json','LICENSE','README.md']:
 req=urllib.request.Request(base+name,headers={'User-Agent':'LandscapeProblemBook/0.2'})
 data=urllib.request.urlopen(req,timeout=30).read();(root/name).write_bytes(data)
rows=json.loads((root/'theoremqa_test.json').read_text(encoding='utf-8'))
print('rows',len(rows),'schema',list(rows[0]));print(json.dumps(rows[:3],ensure_ascii=True,indent=2)[:7000])
print({m:importlib.util.find_spec(m) is not None for m in ['reportlab','pypdf','pdfplumber','fitz','PIL']})
manifest={'dataset':'TheoremQA','source':base+'theoremqa_test.json','sha256':hashlib.sha256((root/'theoremqa_test.json').read_bytes()).hexdigest(),'rows':len(rows),'license_file':'LICENSE'}
(root/'manifest.json').write_text(json.dumps(manifest,indent=2))
