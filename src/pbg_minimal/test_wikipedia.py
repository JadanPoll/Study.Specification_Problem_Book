import sys,pathlib,json,tempfile,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent/'pbg_minimal'))
from wikipedia import OutlineParser,WikiMatcher
class WikipediaTests(unittest.TestCase):
 def test_outline_provenance_and_navigation_exclusion(self):
  p=OutlineParser();p.feed('<div><table><tr><td><a href="/wiki/Noise">Noise</a></td></tr></table><h2>Distributions</h2><ul><li><a href="/wiki/Normal_distribution">Gaussian distribution</a></li></ul><h2>References</h2><a href="/wiki/Noise">Noise</a></div>')
  self.assertEqual(p.links,[{'title':'Normal distribution','label':'Gaussian distribution','section':'Distributions'}])
 def matcher(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);p=pathlib.Path(self.tmp.name)/'cache.json'
  p.write_text(json.dumps({'articles':[{'id':'wiki:1','title':'Normal distribution','aliases':[{'text':'Normal distribution','source':'article_title'},{'text':'Gaussian distribution','source':'redirect'}],'extract':'normal distribution probability variance standard deviation random variable','url':'https://en.wikipedia.org/wiki/Normal_distribution','revision':123,'memberships':[{'parent':'Probability','section':'Distributions','relation':'listed_under_outline_section'}]}]}))
  return WikiMatcher(p)
 def test_redirect_has_direct_field_and_offsets(self):
  m=self.matcher();q='A Gaussian distribution has variance 4.';h=m.match(q)
  self.assertEqual(len(h),1);self.assertEqual(q[h[0]['start']:h[0]['end']],'Gaussian distribution');self.assertEqual(h[0]['alias_source'],'redirect')
 def test_ancestor_not_claimed_as_problem_evidence(self):
  m=self.matcher();self.assertEqual(m.match('Compute a probability.'),[])
 def test_support_is_not_a_solution(self):
  h=self.matcher().match('Describe the variable.',support='It follows a Gaussian distribution.')
  self.assertEqual(h[0]['field'],'support')
 def test_offline_and_word_boundary(self):
  m=self.matcher();self.assertEqual(m.match('abnormal distributions and pseudogaussian distributions'),[])
 def test_title_ablation_excludes_redirect(self):
  m=self.matcher();m=WikiMatcher(pathlib.Path(self.tmp.name)/'cache.json',mode='titles')
  self.assertEqual(m.match('A Gaussian distribution has variance 4.'),[])
 def test_pipeline_writes_traceable_outputs_without_network_or_tex(self):
  from build import compile_book,analyze
  m=self.matcher();rows=[{'problem':'A Gaussian distribution has variance 4.','solution':''}]
  self.assertFalse(any(c.startswith('wiki:') for c in analyze(rows)[0][0]['concepts']))
  out=pathlib.Path(self.tmp.name)/'book';metrics=compile_book(rows,out,wiki=m,pdf=False)
  self.assertIsNone(metrics['latex_success']);self.assertTrue((out/'book.tex').exists())
  h=json.loads((out/'wiki_evidence.json').read_text())[0]['evidence'][0]
  self.assertEqual(h['revision'],123);self.assertEqual(h['field'],'question')
  self.assertEqual(json.loads((out/'selected.json').read_text())[0]['parent'],'Probability')
 def test_diagram_code_does_not_become_concept_evidence(self):
  m=self.matcher();self.assertEqual(m.match('Read the diagram. [asy] label("Gaussian distribution",(0,0)); [/asy]'),[])
 def test_unassessed_outline_candidates_remain_in_catalog(self):
  m=self.matcher();m.cache['candidate_nodes']=[{'title':'Spectral theorem','memberships':[{'parent':'Linear algebra'}]}]
  self.assertFalse(m.catalog()['wiki-title:Spectral theorem']['assessed'])
 def test_article_lead_context_rejects_bare_polysemous_redirect(self):
  m=self.matcher();n=m.nodes[0];n['aliases'].append({'text':'the world','source':'redirect'})
  p=pathlib.Path(self.tmp.name)/'cache.json';p.write_text(json.dumps({'articles':[n]}))
  self.assertEqual(WikiMatcher(p).match('The World Series is a baseball tournament.'),[])
 def test_qualified_redirect_is_not_broadened_to_its_bare_word(self):
  m=self.matcher();n=m.nodes[0];n['aliases'].append({'text':'Height (pyramid)','source':'redirect'})
  p=pathlib.Path(self.tmp.name)/'cache.json';p.write_text(json.dumps({'articles':[n]}))
  self.assertEqual(WikiMatcher(p).match('The height has variance and probability.'),[])
 def test_redirected_article_names_merge_their_outline_memberships(self):
  from wikipedia import merge_articles
  m=self.matcher();a=dict(m.articles[0]);b=dict(a)
  b['memberships']=[{'parent':'Algebra','section':'Functions','relation':'listed_under_outline_section'}]
  b['aliases']=[{'text':'Gaussian law','source':'redirect'}]
  merged=merge_articles([a,b]);self.assertEqual(len(merged),1)
  self.assertEqual(len(merged[0]['memberships']),2)
  self.assertTrue(any(x['text']=='Gaussian law' for x in merged[0]['aliases']))
if __name__=='__main__':unittest.main()




