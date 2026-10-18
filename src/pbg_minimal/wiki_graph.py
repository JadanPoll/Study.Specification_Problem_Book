"""Reusable, bounded Wikipedia traversal with explicit source relations and TeX.

This is infrastructure: links and formulas are retained as source evidence,
without turning them into inferred prerequisites or semantic equivalences.
"""
import argparse, collections, datetime, json, pathlib, re, urllib.parse
from wikipedia import Client, OutlineParser

class ArticleParser(OutlineParser):
    def __init__(self):
        super().__init__();self.sections=[];self.path=[];self.math=[];self.annotation=None;self.math_text=[];self.section_id=None
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs);super().handle_starttag(tag,list(attrs.items()))
        if self.stack and self.stack[-1][1]:return
        if re.fullmatch(r'h[2-6]',tag):self.section_id=attrs.get('id')
        if tag=='annotation' and attrs.get('encoding')=='application/x-tex':self.annotation=True;self.math_text=[]
    def handle_data(self,data):
        super().handle_data(data)
        if self.annotation:self.math_text.append(data)
    def handle_endtag(self,tag):
        heading=tag==self.heading and self.heading is not None
        anchor=self.anchor if tag=='a' else None
        before=len(self.links)
        if tag=='annotation' and self.annotation:
            tex=''.join(self.math_text).strip()
            if tex:self.math.append({'tex':tex,'section_path':[s['title'] for s in self.path],'source_anchor':self.path[-1]['anchor'] if self.path else ''})
            self.annotation=None
        super().handle_endtag(tag)
        if heading:
            level=int(tag[1]);self.path=[s for s in self.path if s['level']<level]
            section={'title':self.section,'level':level,'anchor':self.section_id or self.section.replace(' ','_')}
            self.path.append(section);self.sections.append({**section,'path':[s['title'] for s in self.path]})
        if len(self.links)>before:
            self.links[-1]['section_path']=[s['title'] for s in self.path]
            self.links[-1]['target_anchor']=urllib.parse.unquote(anchor.partition('#')[2]) if anchor else ''

def page_url(title):return 'https://en.wikipedia.org/wiki/'+urllib.parse.quote(title.replace(' ','_'))

def crawl(roots,cache_dir,max_pages=24,max_depth=1,resume=False,client=None):
    cache_dir=pathlib.Path(cache_dir);cache_dir.mkdir(parents=True,exist_ok=True)
    path=cache_dir/'graph.json';client=client or Client(cache_dir/'responses')
    old=json.loads(path.read_text(encoding='utf-8')) if resume and path.exists() else {}
    graph={'schema':1,'roots':dict(old.get('roots',{}),**roots),'pages':old.get('pages',{}),'edges':old.get('edges',[]),'errors':[],'license':'Wikipedia text and formulas: retain source attribution and applicable CC BY-SA terms.'}
    queue=collections.deque(old.get('frontier',[]));known={(x['title'],x['root']) for x in queue}
    for label,title in roots.items():
        if (title,label) not in known:queue.append({'title':title,'root':label,'depth':0});known.add((title,label))
    completed={(title,root) for p in graph['pages'].values() for title in p['requested_titles'] for root in p['roots']}
    errors=[];deferred=[];fetched=0
    def edge(record):
        if record not in graph['edges']:graph['edges'].append(record)
    while queue and fetched<max_pages:
        request=queue.popleft();title=request['title'];root=request['root'];depth=request['depth']
        if (title,root) in completed:continue
        if depth>max_depth:deferred.append(request);continue
        try:
            raw=client.get(action='parse',page=title,prop='text|revid')['parse'];parser=ArticleParser();parser.feed(raw['text'])
            pageid=str(raw.get('pageid',raw['title']));key='wiki:'+pageid;url=page_url(raw['title']);revision=raw['revid']
            page=graph['pages'].setdefault(key,{'id':key,'title':raw['title'],'url':url,'revision':revision,'requested_titles':[],'roots':[],'sections':parser.sections,'formulas':parser.math,'retrieved_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()})
            if title not in page['requested_titles']:page['requested_titles'].append(title)
            if root not in page['roots']:page['roots'].append(root)
            edge({'source':root,'target':key,'relation':'traversal_root_context','source_url':url,'source_revision':revision})
            for section in parser.sections:
                edge({'source':key,'target':key+'#'+section['anchor'],'relation':'has_section','path':section['path'],'source_url':url+'#'+urllib.parse.quote(section['anchor']),'source_revision':revision})
            for formula in page['formulas']:formula['source_url']=url+('#'+urllib.parse.quote(formula['source_anchor']) if formula['source_anchor'] else '');formula['source_revision']=revision
            for link in parser.links:
                target=link['title'];relation='listed_under_outline_section' if title.startswith(('Outline of ','List of ','Index of ')) else 'links_to'
                edge({'source':key,'target':'wiki-title:'+target,'target_title':target,'relation':relation,'section_path':link.get('section_path',[]),'target_anchor':link.get('target_anchor',''),'source_url':url,'source_revision':revision})
            # Section links precede introductory broad context; source ordering is otherwise preserved.
            links=sorted(enumerate(parser.links),key=lambda x:(not bool(x[1].get('section_path')),x[0]))
            for _,link in links:
                nxt=(link['title'],root)
                if nxt not in known and nxt not in completed:
                    queue.append({'title':link['title'],'root':root,'depth':depth+1});known.add(nxt)
            completed.add((title,root));completed.add((raw['title'],root));fetched+=1
            print('page',fetched,title,'formulas',len(parser.math),flush=True)
        except Exception as exc:errors.append({**request,'error':str(exc)})
    graph['frontier']=deferred+list(queue)+[{k:e[k] for k in ['title','root','depth']} for e in errors]
    graph['errors']=errors;graph['new_pages_this_run']=fetched;graph['max_depth_this_run']=max_depth
    graph['fetched_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat()
    # Resolve links only where the target was actually retrieved, retaining aliases.
    aliases={t:key for key,p in graph['pages'].items() for t in p['requested_titles']+[p['title']]}
    for e in graph['edges']:
        if e.get('target_title') in aliases:e['resolved_target']=aliases[e['target_title']]
    path.write_text(json.dumps(graph,ensure_ascii=False,indent=2),encoding='utf-8');return graph

class WikiGraph:
    """Read the persisted knowledge graph without network access."""
    def __init__(self,path):
        self.data=json.loads(pathlib.Path(path).read_text(encoding='utf-8'))
        self.pages=self.data['pages']
        self.aliases={title:key for key,page in self.pages.items() for title in page['requested_titles']+[page['title']]}
    def page(self,title):return self.pages[self.aliases.get(title,title)]
    def formulas(self,title):return self.page(title)['formulas']
    def outgoing(self,title):
        key=self.page(title)['id'];return [e for e in self.data['edges'] if e['source']==key]
    def catalog(self):
        records={}
        for edge in self.data['edges']:
            if 'target_title' not in edge:continue
            title=edge['target_title'];key=edge.get('resolved_target',edge['target']);source=self.pages[edge['source']]
            page=self.pages.get(key);record=records.setdefault(key,{'id':key,'name':page['title'] if page else title,'parent':' / '.join(source['roots']),'url':page['url'] if page else page_url(title),'source':'wikipedia_graph_reference','assessed':False,'relationships':[]})
            relation={k:edge[k] for k in ['source','relation','section_path','source_url','source_revision']}
            if relation not in record['relationships']:record['relationships'].append(relation)
        return list(records.values())

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',action='append',required=True,help='Domain=Wikipedia page title');p.add_argument('--out',required=True);p.add_argument('--pages',type=int,default=24);p.add_argument('--depth',type=int,default=1);p.add_argument('--resume',action='store_true');a=p.parse_args()
    if a.pages<1 or a.depth<0:p.error('pages must be positive and depth nonnegative')
    if any('=' not in x for x in a.root):p.error('roots use Domain=Wikipedia page title')
    roots=dict(x.split('=',1) for x in a.root);g=crawl(roots,a.out,a.pages,a.depth,a.resume)
    print(json.dumps({'pages':len(g['pages']),'formulas':sum(len(x['formulas']) for x in g['pages'].values()),'edges':len(g['edges']),'frontier':len(g['frontier']),'errors':len(g['errors'])}))
