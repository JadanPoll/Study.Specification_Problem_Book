import sys,pathlib,tempfile,unittest,json
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent/'pbg_minimal'))
from wiki_graph import ArticleParser,crawl,WikiGraph
ROOT_HTML='<h2 id="Models">Models</h2><a href="/wiki/Alias_one">First name</a><a href="/wiki/Alias_two">Second name</a>'
ARTICLE_HTML='<h2 id="Definition">Definition</h2><p><math><semantics><annotation encoding="application/x-tex">P(A|B)=P(A cap B)/P(B)</annotation></semantics></math></p>'
class FakeClient:
 def __init__(self):self.calls=[]
 def get(self,**kw):
  self.calls.append(kw['page'])
  if kw['page']=='Outline of example':return {'parse':{'title':'Outline of example','pageid':1,'revid':11,'text':ROOT_HTML}}
  return {'parse':{'title':'Canonical topic','pageid':2,'revid':22,'text':ARTICLE_HTML}}
class GraphTests(unittest.TestCase):
 def test_formula_and_section_paths_keep_source_structure(self):
  p=ArticleParser();p.feed(ARTICLE_HTML+'<h3 id="Application">Application</h3><a href="/wiki/Other#Target">other</a>')
  self.assertEqual(p.math[0]['section_path'],['Definition'])
  self.assertEqual(p.math[0]['tex'],'P(A|B)=P(A cap B)/P(B)')
  self.assertEqual(p.links[0]['section_path'],['Definition','Application'])
  self.assertEqual(p.links[0]['target_anchor'],'Target')
 def test_bounded_resume_and_canonical_identity(self):
  with tempfile.TemporaryDirectory() as directory:
   first=FakeClient();g=crawl({'Example':'Outline of example'},directory,max_pages=1,client=first)
   self.assertEqual(first.calls,['Outline of example']);self.assertEqual(len(g['frontier']),2)
   second=FakeClient();g=crawl({'Example':'Outline of example'},directory,max_pages=2,resume=True,client=second)
   self.assertEqual(len(g['pages']),2);self.assertEqual(len(second.calls),2)
   store=WikiGraph(pathlib.Path(directory)/'graph.json')
   self.assertEqual(store.page('Alias one')['id'],store.page('Alias two')['id'])
   formula=store.formulas('Alias one')[0];self.assertEqual(formula['source_revision'],22)
   self.assertTrue(formula['source_url'].endswith('#Definition'))
   self.assertEqual({e['resolved_target'] for e in store.outgoing('Outline of example') if 'target_title' in e},{'wiki:2'})
 def test_graph_enters_existing_landscape_as_reference(self):
  from build import compile_book
  with tempfile.TemporaryDirectory() as directory:
   crawl({'Example':'Outline of example'},directory,max_pages=3,client=FakeClient())
   output=pathlib.Path(directory)/'book'
   compile_book([{'problem':'Compute 2+2.','solution':'4'}],output,external=pathlib.Path(directory)/'graph.json',pdf=False)
   coverage=json.loads((output/'coverage.json').read_text())
   candidate=next(x for x in coverage if x['concept']=='wiki:2')
   self.assertEqual(candidate['source'],'wikipedia_graph_reference')
   self.assertEqual(candidate['status'],'not assessed; reference candidate only')
 def test_failures_remain_resumable(self):
  class Failing:
   def get(self,**kw):raise OSError('offline')
  with tempfile.TemporaryDirectory() as directory:
   g=crawl({'Example':'Outline of example'},directory,client=Failing())
   self.assertEqual(len(g['errors']),1);self.assertEqual(g['frontier'][0]['title'],'Outline of example')
if __name__=='__main__':unittest.main()
