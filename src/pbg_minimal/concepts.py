"""Problem Book v0.8: evidence graph, solution-aware representation, and reader audits.
Run: python experiment.py --train /mnt/data/math_train.json --test /mnt/data/math5000.json
Wiki crawler (internet required): python experiment.py --crawl-wikipedia --cache wiki_cache.json
Wikipedia-derived seed names are explicitly a sparse starting taxonomy, not a full crawl.
"""
import re,json,csv,math,random,argparse,collections,itertools,pathlib,statistics,urllib.request,html.parser
BASE=pathlib.Path(__file__).resolve().parent
# Two evidence families: subject objects vs solution methods, Wikipedia-linked topic names.
SPECS={
'polynomial_roots':('Algebra','Polynomial','polynomial|quadratic|cubic|discriminant|vieta|root of (?:the|a) polynomial|factor theorem|remainder theorem|zeros of','factori[sz]|solve.*equation|\\\\boxed','https://en.wikipedia.org/wiki/Polynomial'),
'functions':('Algebra','Functions','function|domain|\\brange\\b|inverse function|composite function|piecewise|asymptote|surjective|injective','substitut|evaluat|compos','https://en.wikipedia.org/wiki/Function_(mathematics)'),
'inequalities':('Algebra','Inequalities','inequalit|am.gm|cauchy.schwarz|jensen|upper bound|lower bound|\\\\geq|\\\\leq','bound|maximum|minim','https://en.wikipedia.org/wiki/Inequality_(mathematics)'),
'sequences':('Algebra','Sequences','arithmetic sequence|geometric sequence|arithmetic progression|geometric progression|recurrence|\\\\sum|sequence|series','sum|term|progression','https://en.wikipedia.org/wiki/Sequence'),
'complex_numbers':('Algebra','Complex numbers','complex (?:number|plane)|imaginary|\\\\operatorname\\{Re\\}|\\\\operatorname\\{Im\\}|\\\\overline\\{|\\\\arg','conjugate|real part','https://en.wikipedia.org/wiki/Complex_number'),
'trigonometry':('Geometry','Trigonometry','\\\\sin|\\\\cos|\\\\tan|\\\\cot|trigonometr|law of sines|law of cosines','angle|triangle','https://en.wikipedia.org/wiki/Trigonometry'),
'euclidean_geometry':('Geometry','Euclidean geometry','circumcircle|incircle|incenter|circumcenter|orthocenter|altitude|angle bisector|perpendicular bisector|cyclic quadrilateral|congruent triangles','triangle|circle|angle','https://en.wikipedia.org/wiki/Euclidean_geometry'),
'coordinate_geometry':('Geometry','Coordinate geometry','coordinate plane|cartesian|slope|parabola|ellipse|hyperbola|distance formula|equation of (?:a|the) line|analytic geometry','point|line|origin','https://en.wikipedia.org/wiki/Analytic_geometry'),
'modular_arithmetic':('Number theory','Modular arithmetic','modulo|congruence|\\\\pmod|remainder when|remainder upon|last digit|units digit|residue','divisible|integer|multiple','https://en.wikipedia.org/wiki/Modular_arithmetic'),
'prime_divisor':('Number theory','Primes and divisors','prime number|prime factor|greatest common divisor|least common multiple|\\bgcd\\b|\\blcm\\b|number of divisors|positive divisors','divisib|factor|prime','https://en.wikipedia.org/wiki/Prime_number'),
'diophantine':('Number theory','Diophantine equations','diophantine|integer solutions|positive integer solutions|pell equation|bezout','integer|solution','https://en.wikipedia.org/wiki/Diophantine_equation'),
'combinatorial_counting':('Combinatorics','Enumeration','permutation|combination|binomial coefficient|\\\\binom|pigeonhole|inclusion.exclusion|how many ways|in how many ways|arrangements|subsets','choose|count|distinct','https://en.wikipedia.org/wiki/Enumerative_combinatorics'),
'probability':('Probability','Probability','probability|expected value|conditional probability|independent events|randomly selected|random variable|sample space','dice|coin|drawn','https://en.wikipedia.org/wiki/Probability_theory'),
'functional_equations':('Algebra','Functional equations','functional equation|f\\(x\\+y\\)|f\\(xy\\)|f\\(x\\)\\+f\\(y\\)','function|equation','https://en.wikipedia.org/wiki/Functional_equation'),
'geometry_area':('Geometry','Area and volume','area of|volume of|surface area|perimeter|circumference|diameter|radius','square|rectangle|length','https://en.wikipedia.org/wiki/Area'),
'number_bases':('Number theory','Positional notation','binary|base[- ]?[2-9]|base ten|decimal representation|digit sum|digits of','digit|numeral','https://en.wikipedia.org/wiki/Positional_notation'),
'probability_distributions':('Probability','Distributions','distribution|density function|probability mass|variance|standard deviation|binomial distribution','random|expected','https://en.wikipedia.org/wiki/Probability_distribution'),
'optimization':('Algebra','Optimization','maximize|minimize|maximum value|minimum value|optimal|greatest possible|least possible','largest|smallest','https://en.wikipedia.org/wiki/Mathematical_optimization'),
}
PAT={k:(re.compile(v[2],re.I),re.compile(v[3],re.I)) for k,v in SPECS.items()}
OPS={
'factorization':r'factori[sz]|factor(?:ed|ing)? (?:the |a )?polynomial|\\\\left\\(.*\\\\right\\)',
'substitution':r'substitut|plugging in|let [a-z] =|set [a-z] =',
'counting_cases':r'cases|casework|enumerat|counting|choose|permut|\\\\binom',
'inequality_bound':r'inequal|bound|am.gm|cauchy.schwarz',
'modular_reduction':r'modulo|congruen|remainder|\\\\pmod',
'geometric_construction':r'draw|construct|perpendicular|similar triangles|congruent triangles',
'expected_value':r'expectation|expected value|linearity of expectation',
'algebraic_rearrangement':r'rearrang|simplif|solve|isolat',
'induction':r'by induction|inductive hypothesis|base case',
'contradiction':r'contradiction|suppose.*contrary|assume.*false',
'inclusion_exclusion':r'inclusion.exclusion|complementary count|subtract.*overcount',
}
OPPAT={k:re.compile(v,re.I|re.S) for k,v in OPS.items()}
STOP={'sophie','john','mary','alice','bob','apples','oranges','marmalade','tickets'}
def lift(row):
 q=row['problem'];s=row['solution'];evidence=[]
 for k,(qs,ws) in PAT.items():
  qn=len(qs.findall(q));sn=len(qs.findall(s));weakq=len(ws.findall(q))
  # Strong direct evidence; solution-only evidence retained but downweighted.
  if qn or sn or weakq:
   sc=3*min(qn,3)+1.15*min(sn,3)+.18*min(weakq,3)
   evidence.append({'concept':k,'q':qn,'s':sn,'weak':weakq,'score':round(sc,3)})
 ops=[k for k,p in OPPAT.items() if p.search(s)]
 # Typed surface IR; do not claim semantic compilation.
 atoms={'math_blocks':len(re.findall(r'\$[^$]+\$|\\\\\[',q)), 'fractions':len(re.findall(r'\\\\frac',q)), 'equalities':q.count('='), 'inequalities':len(re.findall(r'[<>]|\\\\(?:ge|le)',q)), 'percentages':q.count('%'), 'quantifiers':len(re.findall(r'\\b(?:every|all|exists|any|for each)\\b',q,re.I))}
 return {'evidence':sorted(evidence,key=lambda x:-x['score']),'solution_methods':ops,'structural_atoms':atoms}
def strong(ir):return {z['concept'] for z in ir['evidence'] if z['score']>=2.8}
def weak(ir):return {z['concept'] for z in ir['evidence'] if z['score']>=1.1}
def spans(ir):return {SPECS[z['concept']][0] for z in ir['evidence'] if z['score']>=2.8}
def coverage(rows,irs):
 result=[]
 for k,v in SPECS.items():
  q=sum(any(z['concept']==k and z['q'] for z in ir['evidence']) for ir in irs)
  s=sum(any(z['concept']==k and z['s'] and not z['q'] for z in ir['evidence']) for ir in irs)
  result.append({'id':k,'concept':v[1],'parent':v[0],'problem_direct':q,'solution_only':s,'wikipedia':v[4], 'status':'not evidenced' if q+s==0 else 'evidenced (adequacy unknown)'})
 return result

def run(train,test):
 tr=[lift(x) for x in train];te=[lift(x) for x in test]
 # Human reader navigation: one primary shelf, multiple cross-index concepts; orphan concepts are not discarded.
 pcount=collections.Counter(c for ir in tr for c in strong(ir))
 def shelf(ir):
  cand=[z for z in ir['evidence'] if z['score']>=2.8]
  if not cand:return 'General mathematical problem solving'
  # Small subjects are consolidated into parent, preserving fine-grained tags in index.
  best=max(cand,key=lambda z:z['score']*(1+0.09*math.log1p(pcount[z['concept']])))
  return SPECS[best['concept']][0]
 # inspect cross-topic bridges and solution-only latent technical evidence
 report={'train_count':len(train),'test_count':len(test),'topic_count':len(SPECS), 'train_shelves':dict(collections.Counter(shelf(x) for x in tr)), 'test_shelves':dict(collections.Counter(shelf(x) for x in te)),
 'train_solution_only_concept_examples':sum(bool([z for z in ir['evidence'] if z['s'] and not z['q'] and z['score']>=1.1]) for ir in tr),
 'test_solution_only_concept_examples':sum(bool([z for z in ir['evidence'] if z['s'] and not z['q'] and z['score']>=1.1]) for ir in te),
 'train_cross_family':sum(len(spans(ir))>=2 for ir in tr),'test_cross_family':sum(len(spans(ir))>=2 for ir in te),
 'train_operator_counts':dict(collections.Counter(o for x in tr for o in x['solution_methods'])),
 'test_operator_counts':dict(collections.Counter(o for x in te for o in x['solution_methods'])),
 'train_coverage':coverage(train,tr),'test_coverage':coverage(test,te)}
 # Mutation: compare a harmless name vs technical perturbation, do not presume changes are semantic ground truth.
 random.seed(51); probes=[]
 for i,r in enumerate(test):
  if len(probes)>=150:break
  for a,b,kind in [('John','Anna','surface'),('Mary','Michael','surface'),('red balls','blue balls','surface'),('apples','oranges','surface'),('prime','composite','technical'),('permutation','combination','technical'),('sin','cos','technical'),('maximum','minimum','technical')]:
   if re.search(r'(?<!\w)'+re.escape(a)+r'(?!\w)',r['problem'],re.I):
    copy=dict(r,problem=re.sub(r'(?<!\w)'+re.escape(a)+r'(?!\w)',b,r['problem'],count=1,flags=re.I));y=lift(copy)
    probes.append({'id':i,'from':a,'to':b,'kind':kind,'changes_direct_concept_set':sorted(strong(te[i]))!=sorted(strong(y)),'original_concepts':sorted(strong(te[i])),'mutated_concepts':sorted(strong(y))});break
 report['mutations']={'surface_count':sum(z['kind']=='surface' for z in probes),'surface_changed':sum(z['kind']=='surface' and z['changes_direct_concept_set'] for z in probes),'technical_count':sum(z['kind']=='technical' for z in probes),'technical_changed':sum(z['kind']=='technical' and z['changes_direct_concept_set'] for z in probes)}
 # Diverse navigational sample: greedy concept + method gain under per-chapter quotas, avoid labels.
 candidates=collections.defaultdict(list)
 for i,ir in enumerate(te):
  if re.search(r'\\\\begin\{asy\}|\\\\begin\{tikzpicture\}',test[i]['problem']):continue
  candidates[shelf(ir)].append(i)
 chosen=[]
 for ch,ids in sorted(candidates.items()):
  if ch=='General mathematical problem solving':cap=10
  else:cap=12
  seen=set(); sigs=set(); pool=ids.copy()
  while pool and sum(c==ch for c,_ in chosen)<cap:
   best=max(pool,key=lambda i:(2*len(strong(te[i])-seen)+len(set(te[i]['solution_methods'])-seen)+ (0.5 if str(te[i]['structural_atoms']) not in sigs else 0),random.random()*0.001))
   chosen.append((ch,best)); seen|=strong(te[best]);seen.update(te[best]['solution_methods']);sigs.add(str(te[best]['structural_atoms']));pool.remove(best)
 # audit simple cross-section chapter coverage, not an adequacy certificate
 report['reader_chapters']=[{'chapter':ch,'n':sum(c==ch for c,_ in chosen),'concepts':sorted(set().union(*(strong(te[i]) for c,i in chosen if c==ch)))} for ch in sorted({c for c,i in chosen})]
 (BASE/'summary.json').write_text(json.dumps(report,indent=2))
 with open(BASE/'reader_selection.csv','w',newline='') as f:
  w=csv.writer(f);w.writerow(['chapter','test_row_id','concepts','solution_methods','source_subject_reference_only','difficulty_reference_only'])
  for ch,i in chosen:w.writerow([ch,i,';'.join(sorted(strong(te[i]))),';'.join(te[i]['solution_methods']),test[i]['type'],test[i]['level']])
 with open(BASE/'mutation_probes.csv','w',newline='') as f:
  w=csv.DictWriter(f,probes[0].keys());w.writeheader();w.writerows(probes)
 # Simple provenance-linked graph cache ready for offline external article crawl.
 graph={'source':'Wikipedia topic links (sparse sourced cache; no claim of full article retrieval)','nodes':[{'id':k,'name':v[1],'parent':v[0],'url':v[4]} for k,v in SPECS.items()],'relations':[{'source':k,'target':v[0],'kind':'editorial_parent_candidate'} for k,v in SPECS.items()]}
 (BASE/'knowledge_graph.json').write_text(json.dumps(graph,indent=2))
 return report,chosen
# Optional standalone Wiki page reader fetches actual HTML not search snippets, records internal article links.
class LinkParser(html.parser.HTMLParser):
 def __init__(self):super().__init__();self.href=None;self.links=[];self.text=[]
 def handle_starttag(self,tag,attrs):
  if tag=='a':self.href=dict(attrs).get('href')
 def handle_data(self,data):
  if self.href and self.href.startswith('/wiki/') and ':' not in self.href[6:] and data.strip():self.links.append((data.strip(),self.href))
 def handle_endtag(self,tag):
  if tag=='a':self.href=None
def crawl():
 pages=['https://en.wikipedia.org/wiki/Outline_of_algebra','https://en.wikipedia.org/wiki/List_of_number_theory_topics','https://en.wikipedia.org/wiki/Outline_of_probability','https://en.wikipedia.org/wiki/Outline_of_geometry','https://en.wikipedia.org/wiki/Outline_of_combinatorics']
 items=[]
 for url in pages:
  try:
   req=urllib.request.Request(url,headers={'User-Agent':'SpecificationProblemBook/0.8 (educational corpus indexing)'})
   data=urllib.request.urlopen(req,timeout=15).read().decode('utf-8','replace');p=LinkParser();p.feed(data)
   items.append({'source':url,'links':list(dict.fromkeys(p.links))})
  except Exception as e:items.append({'source':url,'error':str(e)})
 (BASE/'wiki_crawl.json').write_text(json.dumps(items,indent=2));return items
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--train',default='/mnt/data/math_train.json');p.add_argument('--test',default='/mnt/data/math5000.json');p.add_argument('--crawl-wikipedia',action='store_true');args=p.parse_args()
 if args.crawl_wikipedia:print([(v['source'],len(v.get('links',[])),v.get('error')) for v in crawl()])
 else:
  tr=json.loads(pathlib.Path(args.train).read_text());te=json.loads(pathlib.Path(args.test).read_text());z,selection=run(tr,te)
  print('n',z['train_count'],z['test_count'],'solution only',z['test_solution_only_concept_examples'],'cross-family',z['test_cross_family'],'mutations',z['mutations']);print('reader',z['reader_chapters'])
