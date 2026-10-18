"""Minimal, reproducible landscape problem book. Python build.py --input data.json --out output --per-section 8
Optional external reference: --landscape landscape.json (Wikipedia-derived topic catalog, never required for classification).
"""
import argparse,collections,csv,json,pathlib,re,subprocess,random,math
from concepts import lift,SPECS,strong

EXCLUDE=re.compile(r'\\begin\{asy\}|\[asy\]|\\begin\{tikzpicture\}|(?:shown|pictured|depicted|illustrated) (?:above|below)|(?:figure|drawing|diagram) (?:shown|below|above)',re.I)

def analyze(rows, external=None, wiki=None):
 irs=[lift(x) for x in rows]; catalogs={k:{'name':v[1],'parent':v[0],'url':v[4],'source':'seeded_wikipedia_reference'} for k,v in SPECS.items()}
 if external:
  reference=json.loads(pathlib.Path(external).read_text(encoding='utf-8-sig'))
  if isinstance(reference,dict) and 'pages' in reference:
   from wiki_graph import WikiGraph
   reference=WikiGraph(external).catalog()
  for x in reference:
   if isinstance(x,dict) and 'id' in x and 'name' in x:
    catalogs[x['id']]={'name':x['name'],'parent':x.get('parent','Uncategorized'),'url':x.get('url',''),'source':x.get('source','external_reference'),'assessed':x.get('assessed',True)}
 if wiki is not None:
  from wikipedia import WikiMatcher
  wiki=wiki if isinstance(wiki,WikiMatcher) else WikiMatcher(wiki)
  catalogs.update(wiki.catalog())
 # Remote-only topics remain reference candidates unless direct evidence is found.
 items=[]
 for i,(r,ir) in enumerate(zip(rows,irs)):
  evidence=sorted((z for z in ir['evidence'] if z['score']>=2.8),key=lambda z:-z['score'])
  topic=evidence[0]['concept'] if evidence else None
  parent=SPECS[topic][0] if topic else 'General & unresolved'
  wiki_evidence=wiki.match(r['problem'],r.get('solution',''),r.get('support','')) if wiki else []
  concepts=sorted(strong(ir)|{h['concept'] for h in wiki_evidence});methods=sorted(ir['solution_methods']);atoms=ir['structural_atoms']
  # An outline's editorial membership is context, not an inferred problem concept.
  if topic is None:
   roots={m['parent'] for h in wiki_evidence if h['field']=='question' for m in h['memberships']}
   if len(roots)==1:
    parent=next(iter(roots));topic=next(h['concept'] for h in wiki_evidence if h['field']=='question')
  signature=(tuple(concepts),tuple(methods))
  features={'c:'+c for c in concepts}|{'m:'+m for m in methods}|{'cm:'+c+'|'+m for c in concepts for m in methods}
  features|={'a:'+k for k,v in atoms.items() if v>0}
  items.append(dict(id=i,parent=parent,topic=topic,concepts=concepts,methods=methods,signature=signature,features=features,wiki_evidence=wiki_evidence,figure=bool(EXCLUDE.search(r['problem'])),row=r))
 return items,catalogs

def compile_book(rows, out, per_section=8, external=None, wiki=None, pdf=True):
 out=pathlib.Path(out);out.mkdir(parents=True,exist_ok=True)
 items,catalog=analyze(rows,external,wiki)
 if wiki is not None:
  (out/'wiki_evidence.json').write_text(json.dumps([{'id':z['id'],'evidence':z['wiki_evidence']} for z in items],indent=2),encoding='utf-8')
 buckets=collections.defaultdict(list)
 for z in items:
  if not z['figure']:buckets[z['parent']].append(z)
 groups=collections.defaultdict(list)
 for z in items:groups[(z['parent'],z['signature'])].append(z)
 # Heuristic: choose distinct signatures first. Within each chapter, maximize new observed features.
 selected=[]
 for parent,pool in sorted(buckets.items()):
  signatures_seen=set();features_seen=set()
  candidates=pool.copy()
  while candidates and len([x for x in selected if x['parent']==parent])<per_section:
   def score(z):
    novelty=len(z['features']-features_seen)
    return (int(z['signature'] not in signatures_seen)*100+novelty*5+0.005*len(z['row']['problem']),-z['id'])
   chosen=max(candidates,key=score);candidates.remove(chosen)
   signatures_seen.add(chosen['signature']);features_seen.update(chosen['features']);selected.append(chosen)
 # coverage certificate includes absent concepts with external URLs. Does not pretend Wikipedia is complete.
 report=[]
 for key,c in catalog.items():
  match=[z for z in items if key in z['concepts']]
  report.append({'concept':key,'name':c['name'],'parent':c['parent'],'evidenced_problems':len(match), 'observed_method_variety':len({m for z in match for m in z['methods']}),'status':(('direct reference-title evidence; article not assessed' if match else 'not assessed; reference candidate only') if not c.get('assessed',True) else ('not evidenced' if not match else 'evidenced; adequacy not certified')),'source':c['source'],'url':c['url']})
 (out/'coverage.json').write_text(json.dumps(report,indent=2))
 with (out/'index.csv').open('w',newline='') as f:
  w=csv.writer(f);w.writerow(['id','chapter','topic','concepts','methods','group_size','role'])
  ids={z['id'] for z in selected}
  for z in items:w.writerow([z['id'],z['parent'],z['topic'] or '',','.join(z['concepts']),','.join(z['methods']),len(groups[(z['parent'],z['signature'])]), 'representative' if z['id'] in ids else ('figure_needs_rendering' if z['figure'] else 'optional_practice')])
 with (out/'drill_groups.csv').open('w',newline='') as f:
  w=csv.writer(f);w.writerow(['chapter','signature','count','ids'])
  for (parent,sig),zs in sorted(groups.items(),key=lambda kv:(kv[0][0],-len(kv[1]))):
   if len(zs)>1:w.writerow([parent,json.dumps(sig),len(zs),';'.join(str(z['id']) for z in zs)])
 (out/'selected.json').write_text(json.dumps([{**{k:z[k] for k in ('id','parent','concepts','methods')},'question':z['row']['problem'],'solution':z['row'].get('solution','')} for z in selected],indent=2))
 # PDF in LaTeX, preserving original math markup; no rendering of unsupported figures.
 def texescape(s):return s.replace('&',r'\&').replace('#',r'\#')
 p=[r'''\documentclass[10pt]{article}
\usepackage[margin=0.82in]{geometry}
\usepackage{amsmath,amssymb,amsfonts,mathtools,hyperref,microtype,xcolor}
\setlength{\parindent}{0pt}
\begin{document}
\begin{center}{\Large Landscape Problem Book}\\[3pt]Representative exercises and skippable repetitions\end{center}
\textbf{Reading guide.} Exercises are grouped by broad mathematical neighborhood; original subject labels are not used. Refer to the companion index for every exercise and drill groups, and to coverage.json for concepts not evidenced by this dataset. Similarity groups are heuristic, not proofs of equivalence.
\tableofcontents\newpage
''']
 by=collections.defaultdict(list)
 for z in selected:by[z['parent']].append(z)
 for parent,zs in sorted(by.items()):
  p.append('\\section{'+texescape(parent)+'}\n')
  for z in zs:
   p.append('\\subsection*{Problem '+str(z['id'])+'}\n'+texescape(z['row']['problem'])+'\n\\par{\\small\\color{gray}Related practice: '+str(len(groups[(z['parent'],z['signature'])])-1)+' additional problems; see drill groups.}\\par\\medskip\n')
  p.append('\\clearpage\n')
 p.append('\\end{document}\n');(out/'book.tex').write_text(''.join(p))
 cmd=['pdflatex','-interaction=nonstopmode','-halt-on-error','-output-directory',str(out),str(out/'book.tex')]
 completed=None
 if pdf:
  completed=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=90)
  if completed.returncode: (out/'latex_error.log').write_bytes(completed.stdout)
 metrics={'total_problems':len(items),'representatives':len(selected),'detected_repeat_groups':sum(len(z)>1 for z in groups.values()),'indexed_concepts':len(catalog),'concepts_without_evidence':sum(x['evidenced_problems']==0 and x['status']!='not assessed; reference candidate only' for x in report),'unassessed_outline_candidates':sum(x['status']=='not assessed; reference candidate only' for x in report),'latex_success':completed.returncode==0 if completed else None,'pdf_status':'compiled' if completed and completed.returncode==0 else ('failed' if completed else 'not requested'),'selected_ids':[z['id'] for z in selected]}
 (out/'metrics.json').write_text(json.dumps(metrics,indent=2))
 return metrics

if __name__=='__main__':
 a=argparse.ArgumentParser()
 a.add_argument('--input',required=True);a.add_argument('--out',required=True)
 a.add_argument('--per-section',type=int,default=8);a.add_argument('--landscape')
 a.add_argument('--wiki-cache',default=str(pathlib.Path(__file__).resolve().parent.parent/'wiki_cache/concepts.json'))
 a.add_argument('--no-wikipedia',action='store_true',help='Explicit ablation of the Wikipedia evidence stage')
 a.add_argument('--no-pdf',action='store_true');v=a.parse_args()
 wiki=None if v.no_wikipedia else v.wiki_cache
 if wiki is not None and not pathlib.Path(wiki).is_file():
  a.error('Populate the Wikipedia cache first, or supply --wiki-cache. Use --no-wikipedia only for an explicit ablation.')
 print(compile_book(json.load(open(v.input,encoding='utf-8-sig')),v.out,v.per_section,v.landscape,wiki,not v.no_pdf))
