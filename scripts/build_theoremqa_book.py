"""Create a complete, source-linked TheoremQA problem book."""
import pathlib,json,sys,re,csv,collections,hashlib,subprocess,unicodedata
HERE=pathlib.Path(__file__).resolve().parent
ROOT=HERE.parent if HERE.name=='scripts' else HERE
sys.path.insert(0,str(ROOT/'src'/'pbg_minimal' if (ROOT/'src'/'pbg_minimal').is_dir() else ROOT/'pbg_minimal'))
from build import analyze
from PIL import Image
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from pypdf import PdfReader,PdfWriter
import pypdfium2 as pdfium
DATA=ROOT/'data/theoremqa';OUT=ROOT/'output/theoremqa';TMP=ROOT/'tmp/pdfs/theoremqa';PDF=ROOT/'output/pdf/theoremqa_landscape_problem_book.pdf'
for d in [OUT,TMP,PDF.parent]:d.mkdir(parents=True,exist_ok=True)
raw=json.loads((DATA/'theoremqa_test.json').read_text(encoding='utf-8'));mapping=json.loads((DATA/'wiki_theorems.json').read_text(encoding='utf-8'));aliases=json.loads((DATA/'solution_aliases.json').read_text());rows=[];missing=[]
for i,r in enumerate(raw):
 asset=r.get('explanation','');asset=aliases.get(asset,asset);path=DATA/asset if asset.startswith('solutions/') else None
 solution=''
 if path and path.is_file() and path.suffix=='.txt':solution=path.read_text(encoding='utf-8-sig',errors='replace')
 elif asset not in ['NONE','',None] and not asset.startswith('solutions/'):solution=asset
 if path and not path.is_file():missing.append({'id':i+1,'asset':asset})
 rows.append({'id':i+1,'source_id':r['id'],'problem':r['Question'],'solution':solution,'answer':r['Answer'],'field':r['field'],'subfield':r['subfield'],'theorem':r['theorem'],'picture':r.get('Picture'),'solution_asset':asset if path and path.is_file() else None,'source':r.get('source','')})
items,catalog=analyze(rows,wiki=ROOT/'wiki_cache/concepts.json')
(OUT/'wiki_evidence.json').write_text(json.dumps([{'id':r['id'],'evidence':z['wiki_evidence']} for r,z in zip(rows,items)],ensure_ascii=False,indent=2),encoding='utf-8')
(OUT/'normalized.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
# Source topic labels are retained as the editorial scaffold, not hidden predictions.
groups=collections.defaultdict(list)
for r in rows:groups[(r['field'],r['subfield'],r['theorem'])].append(r)
fields=['Math','Physics','EECS','Finance'];field_names={'Math':'Mathematics','Physics':'Physics','EECS':'Electrical Engineering and Computer Science','Finance':'Finance'}
ordered_keys=sorted(groups,key=lambda k:(fields.index(k[0]),k[1].casefold(),k[2].casefold()))
ordered=[r for k in ordered_keys for r in groups[k]]
with (OUT/'index.csv').open('w',newline='',encoding='utf-8') as f:
 w=csv.writer(f);w.writerow(['book_id','source_id','field','subfield','source_topic','wikipedia_status','wikipedia_url','diagram','worked_explanation'])
 for r in ordered:
  m=mapping[r['theorem']];w.writerow([r['id'],r['source_id'],r['field'],r['subfield'],r['theorem'],m['status'],m.get('url',''),r['picture'] or '',r['solution_asset'] or ''])
coverage=[{'topic':t,'problems':[r['id'] for r in rows if r['theorem']==t],'wikipedia':m} for t,m in sorted(mapping.items())]
(OUT/'coverage.json').write_text(json.dumps(coverage,ensure_ascii=False,indent=2),encoding='utf-8')
repairs=[]
def escape(s):
 return ''.join({'\\':r'\textbackslash{}','&':r'\&','%':r'\%','$':r'\$','#':r'\#','_':r'\_\allowbreak{}','{':r'\{','}':r'\}','~':r'\textasciitilde{}','^':r'\textasciicircum{}'}.get(c,c) for c in str(s))
UNICODE={'\u2212':'-','\u2014':'-','\u2013':'-','\u2019':"'",'\u00a0':' ','\u2220':r'\ensuremath{\angle}', '\u2218':r'\ensuremath{\circ}', '\u2225':r'\ensuremath{\parallel}', '\u25b3':r'\ensuremath{\triangle}', '\u2264':r'\ensuremath{\leq}', '\u2192':r'\ensuremath{\to}', '\u00d7':r'\ensuremath{\times}', '\u00b7':r'\ensuremath{\cdot}', '\u2206':r'\ensuremath{\Delta}', '\u00b0':r'\ensuremath{^\circ}', '\u03be':r'\ensuremath{\xi}', '\u03bc':r'\ensuremath{\mu}', '\u00b5':r'\ensuremath{\mu}', '\u03c4':r'\ensuremath{\tau}', '\u03c0':r'\ensuremath{\pi}', '\u03c3':r'\ensuremath{\sigma}', '\u03b4':r'\ensuremath{\delta}', '\u03a9':r'\ensuremath{\Omega}'}
def normal(s):
 return ''.join(UNICODE.get(c,c) for c in unicodedata.normalize('NFC',s)).replace('\r\n','\n')
def math(s,rid):
 s=normal(s).replace('%',r'\%')
 for old,new in {r'\infy':r'\infty',r'\tims':r'\times',r'\athrm':r'\mathrm',r'\leT':r'\le T'}.items():
  if old in s:repairs.append({'id':rid,'kind':'source_math_command_typo','from':old,'to':new});s=s.replace(old,new)
 if r'\begin{' in s:
  repaired=re.sub(r'(?<!\\)\\(?=\s*[0-9-])',lambda m:r'\\',s)
  if repaired!=s:repairs.append({'id':rid,'kind':'repaired_array_row_separator'});s=repaired
 s=re.sub(r'(?<!\\)\binfty\b',r'\\infty',s)
 # \\ensuremath in math mode is valid; remove redundant wrappers for cleaner TeX.
 s=s.replace('\\tfrac','\\frac').replace('\\dfrac','\\frac')
 balance=0;fixed=[]
 for token in re.findall(r'\\[{}]|.',s,re.S):
  if token=='{':balance+=1;fixed.append(token)
  elif token=='}':
   if balance:balance-=1;fixed.append(token)
   else:fixed.append(r'\}');repairs.append({'id':rid,'kind':'escaped_literal_closing_brace'})
  else:fixed.append(token)
 s=''.join(fixed)
 if balance>0:s+='}'*balance;repairs.append({'id':rid,'kind':'closed_math_braces','count':balance})
 return s

def prose(s):
 # Escape plain text first; Unicode math is then inserted as safe commands.
 s=unicodedata.normalize('NFC',s)
 parts=[]
 for c in s:
  parts.append(UNICODE[c] if c in UNICODE else escape(c))
 return ''.join(parts).replace(',',r',\allowbreak{}').replace('\n\n','\n\\par\\smallskip\n').replace('\n','\n')

def render(s,rid=0):
 s=str(s).replace('\r\n','\n')
 s=re.sub(r'\$(\([ivxlcdm]+\)\s+)(?=\$)',lambda m:m[1],s)
 original=s
 for old,new in {'\x0crac':r'\frac','\right':r'\right','\rfloor':r'\rfloor','\to':r'\to'}.items():s=s.replace(old,new)
 s=re.sub(r'\\u([0-9a-fA-F]{4})',lambda m:chr(int(m[1],16)),s)
 s=re.sub(r'\\n(?=[^a-z]|$)','\n',s)
 if s!=original:repairs.append({'id':rid,'kind':'decoded_source_escape_sequences'})
 out=[];pos=0
 # Source display equations are preserved before handling inline delimiters.
 pat=re.compile(r'\$\$.*?\$\$|\\\[.*?\\\]|\\\(.*?\\\)|\\begin\{tabular\}.*?\\end\{tabular\}',re.S)
 def inline(text):
  ans=[]
  for line in text.split('\n'):
   result=[];i=0;plain=''
   def flush():
    nonlocal plain
    if plain:
     cursor=0
     while cursor<len(plain):
      found=re.search(r'\\[A-Za-z]+',plain[cursor:])
      if not found:result.append(prose(plain[cursor:]));break
      start=cursor+found.start();result.append(prose(plain[cursor:start]));end=start;depth=0
      while end<len(plain):
       char=plain[end]
       if char.isspace() and depth==0:break
       if char=='{' and (end==0 or plain[end-1]!='\\'):depth+=1
       if char=='}' and (end==0 or plain[end-1]!='\\'):depth=max(0,depth-1)
       end+=1
      result.append('$'+math(plain[start:end],rid)+'$');repairs.append({'id':rid,'kind':'wrapped_undelimited_math_command'});cursor=end
     plain=''
   while i<len(line):
    if line[i]=='$' and (i==0 or line[i-1]!='\\'):
     if i>0 and line[i-1].isdigit():plain+='$';i+=1;continue
     j=i+1
     while j<len(line) and not(line[j]=='$' and line[j-1]!='\\'):j+=1
     content=line[i+1:j]
     # Currency does not consume a later mathematical delimiter.
     numeric=re.match(r'\d[\d,]*(?:\.\d+)?',line[i+1:])
     currency=False
     if numeric:
      tail=line[i+1+numeric.end():]
      currency=bool(tail and not tail.startswith('$') and (re.match(r'\s+[A-Za-z]',tail) or re.match(r'[.,;:]\s+[A-Za-z(]',tail)))
      if re.match(r'\s+(?:m|cm|mm|km|kg|s|N|V|W|A|C|Hz|ft)\b',tail):currency=False
     if currency or (j==len(line) and not re.search(r'[\\_=^{}]|[A-Za-z]\(',content)):
      plain+='$';i+=1;continue
     boundary=re.search(r'(?<=[.;])\s+(?=(?:Let|Find|Compute|What|Then|Assume|Suppose|Is|The|where)\b)',content)
     if boundary:
      flush();result.append('$'+math(content[:boundary.start()],rid)+'$');repairs.append({'id':rid,'kind':'closed_math_before_prose_sentence'});i=i+1+boundary.start();continue
     flush()
     if j==len(line):repairs.append({'id':rid,'kind':'closed_inline_math_at_line_end'})
     result.append('$'+math(content,rid)+'$');i=min(j+1,len(line));continue
    if line[i:i+2]=='\\$':plain+='$';i+=2;continue
    plain+=line[i];i+=1
   flush();ans.append(''.join(result))
  return '\n\\par\n'.join(ans)
 for m in pat.finditer(s):
  out.append(inline(s[pos:m.start()]));block=m.group()
  if block.startswith(r'\begin{tabular}'):out.append(r'\begin{center}'+block+r'\end{center}')
  elif block.startswith('$$'):out.append('\\['+math(block[2:-2],rid)+'\\]')
  elif block.startswith('\\['):out.append('\\['+math(block[2:-2],rid)+'\\]')
  else:out.append('$'+math(block[2:-2],rid)+'$')
  pos=m.end()
 out.append(inline(s[pos:]));return ''.join(out)
def href(url,label):return r'\href{'+url.replace('%',r'\%').replace('#',r'\#').replace('&',r'\&')+'}{'+escape(label)+'}'

def image_blocks(path,prefix):
 path=pathlib.Path(path);sources=[]
 if path.suffix.lower()=='.pdf':
  doc=pdfium.PdfDocument(str(path))
  for n in range(len(doc)):
   target=TMP/(prefix+'-page-'+str(n+1)+'.png');doc[n].render(scale=1.8).to_pil().convert('RGB').save(target);sources.append(target)
 else:
  normalized_image=TMP/(prefix+'-normalized.png');Image.open(path).convert('RGB').save(normalized_image);sources=[normalized_image]
 result=[]
 for n,source in enumerate(sources):
  im=Image.open(source).convert('RGB');width,height=im.size;limit=max(250,int(width*1.35));tiles=[];top=0
  while height-top>limit*1.1:
   proposed=top+limit;gray=im.convert('L');start=max(top+int(limit*.75),proposed-55);end=min(height,proposed+55)
   cut=max(range(start,end),key=lambda y:sum(gray.crop((0,y,width,y+1)).getdata()))
   target=TMP/(prefix+'-'+str(n)+'-tile-'+str(len(tiles))+'.png');im.crop((0,top,width,cut)).save(target);tiles.append(target);top=cut
  if top:
   target=TMP/(prefix+'-'+str(n)+'-tile-'+str(len(tiles))+'.png');im.crop((0,top,width,height)).save(target);tiles.append(target)
  else:tiles=[source]
  for tile in tiles:result.append(r'\begin{center}\includegraphics[max width=\linewidth,max height=.76\textheight]{\detokenize{'+tile.resolve().as_posix()+'}}\\end{center}\n')
 return ''.join(result)

# ReportLab creates the designed cover; TeX handles the mathematical interior.
font=pathlib.Path('C:/Windows/Fonts/georgia.ttf')
if font.exists():pdfmetrics.registerFont(TTFont('BookSerif',str(font)));serif='BookSerif'
else:serif='Times-Roman'
c=canvas.Canvas(str(TMP/'cover.pdf'),pagesize=(612,792));c.setTitle('TheoremQA Landscape Problem Book');c.setAuthor('TheoremQA contributors; compiled with Wikipedia reference landscape')
c.setFillColor(HexColor('#142D3A'));c.rect(0,0,612,792,fill=1,stroke=0);c.setFillColor(HexColor('#D6B87A'));c.setFont('Helvetica',11);c.drawString(56,722,'THEOREMQA  /  COMPLETE COLLECTION')
c.setFillColor(HexColor('#FFFFFF'));c.setFont(serif,44)
for y,text in [(604,'Theorem Landscape'),(550,'Problem Book')]:c.drawString(56,y,text)
c.setStrokeColor(HexColor('#D6B87A'));c.setLineWidth(2);c.line(56,503,238,503)
c.setFont('Helvetica',15);c.drawString(56,456,'800 university-level problems');c.setFont('Helvetica',12)
for y,text in [(412,'Mathematics'),(388,'Physics'),(364,'Electrical engineering and computer science'),(340,'Finance')]:c.drawString(56,y,text)
c.setFillColor(HexColor('#B7CAD1'));c.setFont('Helvetica',10)
for y,text in [(122,'Full problem collection, source answers, available worked explanations'),(104,'Topic navigation, retained diagrams, and Wikipedia reference links'),(68,'Reader edition  /  17 October 2026')]:c.drawString(56,y,text)
c.save()
p=[r'''\documentclass[10pt,oneside]{book}
\usepackage[letterpaper,margin=.82in,headheight=14pt]{geometry}
\usepackage{fontspec,unicode-math}
\setmainfont{texgyrepagella-regular.otf}[BoldFont=texgyrepagella-bold.otf,ItalicFont=texgyrepagella-italic.otf,BoldItalicFont=texgyrepagella-bolditalic.otf]\setsansfont{texgyreheros-regular.otf}[BoldFont=texgyreheros-bold.otf]\setmathfont{texgyrepagella-math.otf}
\usepackage{amsmath,mathtools,graphicx,xcolor,hyperref,bookmark,needspace,longtable,array,fancyhdr}
\usepackage[export]{adjustbox}
\definecolor{ink}{HTML}{142D3A}\definecolor{teal}{HTML}{216B75}
\hypersetup{colorlinks=true,linkcolor=teal,urlcolor=teal,pdftitle={TheoremQA Landscape Problem Book},pdfauthor={TheoremQA contributors},bookmarksdepth=2}
\setlength{\parindent}{0pt}\setlength{\parskip}{5pt}\setlength{\emergencystretch}{4em}
\setcounter{tocdepth}{1}\setcounter{secnumdepth}{1}
\pagestyle{fancy}\fancyhf{}\fancyhead[L]{\small\sffamily TheoremQA / Landscape Problem Book}\fancyfoot[C]{\small\thepage}
\renewcommand{\headrulewidth}{.3pt}
\newcommand{\Qhead}[1]{\needspace{6\baselineskip}\hypertarget{q#1}{}\par\medskip{\large\sffamily\bfseries\color{ink}Problem #1}\hfill\hyperlink{a#1}{\small Answer}\par}
\newcommand{\Ahead}[1]{\needspace{5\baselineskip}\hypertarget{a#1}{}\par\medskip{\sffamily\bfseries Problem #1}\hfill\hyperlink{q#1}{\small Return to question}\par}
\DeclareMathOperator{\sech}{sech}\DeclareMathOperator{\csch}{csch}\DeclareMathOperator{\erf}{erf}\DeclareMathOperator{\sinc}{sinc}
\begin{document}
\frontmatter
\chapter*{How to use this book}\addcontentsline{toc}{chapter}{How to use this book}
This edition contains every one of the 800 source questions in TheoremQA. Questions are arranged by the dataset's supplied field, subfield, and topic annotations. The labels are editorial navigation aids; they are not claims that every problem has only one valid interpretation.

Each topic brings its related exercises together. Use the table of contents, PDF bookmarks, and topic directory to move between subjects. An Answer link accompanies every question, and every answer links back. All available question diagrams are retained.

The answer section reproduces the source answers and the available worked explanations. An explanation is included only when a corresponding upstream asset is available. Source answers have not been independently re-solved or corrected. Similar topics can require different insights, so topic groups are not certified redundant exercises.

Wikipedia supplies the external reference landscape. A direct page or redirect match is distinguished from an unresolved article suggestion. The companion coverage file retains source revisions and the full lookup results. A concept unmentioned by this dataset is not automatically a proven gap in the subject.

TheoremQA: Wenhu Chen and collaborators, EMNLP 2023. Dataset and software published under the MIT license. Original source at \url{https://github.com/TIGER-AI-Lab/TheoremQA}. Original problem-source references and dataset IDs are retained in the companion index. Wikipedia reference material retains its own attribution and applicable CC BY-SA terms.
\tableofcontents
\chapter*{Collection map}\addcontentsline{toc}{chapter}{Collection map}
\begin{longtable}{p{.68\linewidth}r} \textbf{Field / subfield}&\textbf{Problems}\\\hline
''']
for field in fields:
 p.append(r'\textbf{'+escape(field_names[field])+r'} & '+str(sum(r['field']==field for r in rows))+r'\\'+'\n')
 for sub,n in sorted(collections.Counter(r['subfield'] for r in rows if r['field']==field).items()):p.append(escape(sub)+' & '+str(n)+r'\\'+'\n')
p.append('\\end{longtable}\n\\mainmatter\n')
previous=(None,None)
for kindex,key in enumerate(ordered_keys):
 field,sub,topic=key;group=groups[key];first=group[0]['id']
 if field!=previous[0]:p.append('\\chapter{'+escape(field_names[field])+'}\n')
 if (field,sub)!=previous:p.append('\\section{'+escape(sub)+'}\n')
 p.append(('\\needspace{.95\\textheight}' if group[0]['picture'] else '\\needspace{10\\baselineskip}')+'\n')
 p.append('\\subsection*{'+escape(topic[:1].upper()+topic[1:])+'}\\pdfbookmark[2]{'+escape(topic[:1].upper()+topic[1:])+'}{topic-'+str(first)+'}\n')
 m=mapping[topic];references=[]
 if m['status']=='resolved_title_or_redirect':references.append(href(m['url'],m['title']))
 label='Wikipedia reference: '+('; '.join(references) if references else 'page correspondence not resolved')
 p.append('{\\small '+label+'. '+str(len(group))+' exercise'+('s' if len(group)!=1 else '')+' in this annotated topic.}')
 if kindex+1<len(ordered_keys):p.append(' \\hyperlink{q'+str(groups[ordered_keys[kindex+1]][0]['id'])+'}{\\small Next topic}')
 p.append('\\par\n')
 for r in group:
  if r['picture']:p.append('\\needspace{.85\\textheight}\n')
  p.append('\\Qhead{'+str(r['id'])+'}\n'+render(r['problem'],r['id'])+'\n')
  if r['picture']:p.append(image_blocks(DATA/r['picture'],'q'+str(r['id'])))
  p.append('{\\scriptsize\\color{gray}Dataset ID: \\nolinkurl{'+r['source_id']+'}}\\par\n')
 previous=(field,sub)
p.append('\\chapter{Answers and worked explanations}\n')
previous=None
for r in ordered:
 if r['field']!=previous:p.append('\\section{'+escape(field_names[r['field']])+'}\n');previous=r['field']
 p.append('\\Ahead{'+str(r['id'])+'}\n')
 answer=str(r['answer']) if not isinstance(r['answer'],(dict,list)) else json.dumps(r['answer'])
 p.append('\\textbf{Source answer:} '+render(answer,r['id'])+'\\par\n')
 asset=r['solution_asset']
 if asset:
  p.append('{\\small\\sffamily Worked explanation supplied with the dataset}\\par\n')
  if pathlib.Path(asset).suffix=='.txt':p.append(render(r['solution'],r['id'])+'\\par\n')
  else:p.append(image_blocks(DATA/asset,'a'+str(r['id'])))
 elif r['solution']:p.append(render(r['solution'],r['id'])+'\\par\n')
p.append('\\backmatter\n\\chapter{Topic directory}\nThis directory lists all supplied topic labels and their first exercise. The source dataset uses the word theorem broadly; some labels denote methods, models, or subject areas.\\par\n\\begin{longtable}{p{.64\\linewidth}r r}\\textbf{Topic}&\\textbf{Count}&\\textbf{First problem}\\\\\\hline\n')
for topic in sorted(mapping,key=str.casefold):
 rr=[r for r in ordered if r['theorem']==topic];p.append(escape(topic)+' & '+str(len(rr))+' & \\hyperlink{q'+str(rr[0]['id'])+'}{'+str(rr[0]['id'])+r'}\\'+'\n')
p.append('\\end{longtable}\n\\chapter{Provenance and scope}\n')
p.append('This edition retains 800 source problems and all '+str(sum(bool(r['picture']) for r in rows))+' diagram references. '+str(sum(bool(r['solution_asset']) or bool(r['solution']) for r in rows))+' questions have a retrieved worked explanation. '+str(len(missing))+' referenced explanation asset could not be located; its question and answer are retained.\\par\n')
p.append('The Wikipedia lookup resolved '+str(sum(m['status']=='resolved_title_or_redirect' for m in mapping.values()))+' of '+str(len(mapping))+' supplied topic labels directly or through redirects. Remaining suggestions are explicitly marked. They are not substituted for the original labels. The reference landscape was retrieved from outlines of mathematics, physics, computer science, electrical engineering, and finance.\\par\n')
p.append('Companion files include the complete normalized dataset, the original license, per-problem index, Wikipedia lookup records, source and asset manifests, and rendering validation. They retain exact source IDs and filenames.\\par\n')
p.append('\\section*{Source license}\n'+prose((DATA/'LICENSE').read_text(encoding='utf-8'))+'\n\\end{document}\n')
(OUT/'book.tex').write_text(''.join(p),encoding='utf-8');(OUT/'markup_repairs.json').write_text(json.dumps(repairs,indent=2));(OUT/'missing_assets.json').write_text(json.dumps(missing,indent=2))
print(json.dumps({'questions':len(rows),'topics':len(groups),'worked_explanations':sum(bool(r['solution_asset']) or bool(r['solution']) for r in rows),'missing_assets':missing,'markup_repairs':len(repairs),'tex':str(OUT/'book.tex')},ensure_ascii=True),flush=True)
if '--compile' in sys.argv:
 command=[str(ROOT/'.book_tools/tectonic.exe'),'--keep-logs','--keep-intermediates','--untrusted','--outdir',str(TMP),str(OUT/'book.tex')]
 result=subprocess.run(command,stdout=subprocess.PIPE,stderr=subprocess.STDOUT);(OUT/'compiler_output.txt').write_bytes(result.stdout)
 print(result.stdout.decode('utf-8',errors='replace')[-7000:].encode('ascii',errors='backslashreplace').decode());sys.exit(result.returncode)
if '--merge' in sys.argv:
 writer=PdfWriter();writer.append(TMP/'cover.pdf');writer.append(TMP/'book.pdf');writer.add_metadata({'/Title':'TheoremQA Landscape Problem Book','/Author':'TheoremQA contributors; compiled reader edition','/Subject':'Complete 800-question collection with answers and Wikipedia references'})
 with PDF.open('wb') as f:writer.write(f)
 print(PDF,flush=True)
