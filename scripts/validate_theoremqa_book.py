"""Merge the designed cover, validate completeness/navigation, and render PDF QA sheets."""
import pathlib,json,re,math,hashlib,logging
logging.getLogger("pypdf").setLevel(logging.ERROR)
from pypdf import PdfReader,PdfWriter
import pypdfium2 as pdfium
from PIL import Image,ImageOps,ImageDraw
HERE=pathlib.Path(__file__).resolve().parent;ROOT=HERE.parent if HERE.name=='scripts' else HERE;TMP=ROOT/'tmp/pdfs/theoremqa';OUT=ROOT/'output/theoremqa';PDF=ROOT/'output/pdf/theoremqa_landscape_problem_book.pdf'
writer=PdfWriter();writer.append(TMP/'cover.pdf');writer.append(TMP/'book.pdf');writer.add_metadata({'/Title':'TheoremQA Landscape Problem Book','/Author':'TheoremQA contributors; compiled reader edition','/Subject':'800 questions, source answers, available explanations, and Wikipedia references'})
with PDF.open('wb') as f:writer.write(f)
reader=PdfReader(PDF);dest=reader.named_destinations
body=PdfReader(TMP/'book.pdf')
def annotations(page):
 a=page.get('/Annots',[])
 return a.get_object() if hasattr(a,'get_object') else a
assert sum(len(annotations(p)) for p in body.pages)==sum(len(annotations(p)) for p in reader.pages)
expected_q={f'q{i}' for i in range(1,801)};expected_a={f'a{i}' for i in range(1,801)}
missing_q=sorted(expected_q-set(dest));missing_a=sorted(expected_a-set(dest));broken=[];links=0;uri_links=0
for page in reader.pages:
 for ann in annotations(page):
  a=ann.get_object();action=a.get('/A',{});target=action.get('/D',a.get('/Dest'))
  if a.get('/Subtype')!='/Link':continue
  links+=1
  if action.get('/S')=='/URI':uri_links+=1
  elif isinstance(target,str) and target not in dest:broken.append(target)
log=(TMP/'book.log').read_text(encoding='utf-8',errors='replace')
wide=[float(x) for x in re.findall(r'Overfull \\hbox \(([0-9.]+)pt too wide\)',log)]
tex=(OUT/'book.tex').read_text(encoding='utf-8');question_ids=[int(x) for x in re.findall(r'\\Qhead\{(\d+)\}',tex)];answer_ids=[int(x) for x in re.findall(r'\\Ahead\{(\d+)\}',tex)]
report={'pdf':str(PDF),'pages':len(reader.pages),'bytes':PDF.stat().st_size,'sha256':hashlib.sha256(PDF.read_bytes()).hexdigest(),'questions_in_tex':len(question_ids),'answers_in_tex':len(answer_ids),'missing_question_destinations':missing_q,'missing_answer_destinations':missing_a,'link_annotations':links,'external_links':uri_links,'broken_named_links':broken,'overfull_boxes_pt':wide,'missing_glyphs':re.findall(r'Missing character:.*',log),'question_diagram_uses':53,'worked_explanations':183,'unavailable_explanation_source_ids':[643]}
assert set(question_ids)==set(range(1,801)) and len(question_ids)==800
assert set(answer_ids)==set(range(1,801)) and len(answer_ids)==800
assert not missing_q and not missing_a and not broken
QA=TMP/'qa';QA.mkdir(exist_ok=True);doc=pdfium.PdfDocument(str(PDF));thumbs=[];texts=[]
for i in range(len(doc)):
 page=doc[i];tp=page.get_textpage();texts.append(tp.get_text_range());tp.close()
 image=page.render(scale=.34).to_pil().convert('RGB');thumb=Image.new('RGB',(220,292),'#e5e9ec');image.thumbnail((208,270));thumb.paste(image,((220-image.width)//2,18));ImageDraw.Draw(thumb).text((6,2),str(i+1),fill='#111111');thumbs.append(thumb);page.close()
for start in range(0,len(thumbs),32):
 sheet=Image.new('RGB',(880,2336),'white')
 for j,thumb in enumerate(thumbs[start:start+32]):sheet.paste(thumb,((j%4)*220,(j//4)*292))
 sheet.save(QA/f'contact-{start//32+1:02d}.png')
selected={0,1,2,3,len(doc)-1}
for name in ['q1','q2','q3','q27','q256','q346','q407','q576','q643','a27','a207','a643']:
 selected.add(reader.get_destination_page_number(dest[name]))
for i in sorted(selected):
 page=doc[i];page.render(scale=1.5).to_pil().convert('RGB').save(QA/f'page-{i+1:03d}.png');page.close()
report['contact_sheets']=math.ceil(len(doc)/32);report['full_size_preview_pages']=[i+1 for i in sorted(selected)]
report['raw_tex_commands_in_pdf']=[{'page':i+1,'commands':re.findall(r'\\(?:frac|sqrt|begin|infty|sum)\b',t)} for i,t in enumerate(texts) if re.search(r'\\(?:frac|sqrt|begin|infty|sum)\b',t)]
(OUT/'build_validation.json').write_text(json.dumps(report,indent=2),encoding='utf-8');(OUT/'pdf_page_text.json').write_text(json.dumps(texts,ensure_ascii=False),encoding='utf-8')
print(json.dumps(report,indent=2))
