"""Cached Wikipedia outline vocabulary. Standard library; no network during matching."""
import argparse, collections, datetime, hashlib, html.parser, json, math, pathlib, re, time, urllib.parse, urllib.request
API='https://en.wikipedia.org/w/api.php'
ROOTS={'Algebra':'Outline of algebra','Geometry':'Outline of geometry','Number theory':'List of number theory topics','Combinatorics':'Outline of combinatorics','Probability':'Outline of probability','Physics':'Outline of physics','Chemistry':'Outline of chemistry','Biology':'Outline of biology','Linear algebra':'Outline of linear algebra'}
STOP=set('a an and are as at be been by can for from has have if in into is it its may of on or that the their these this those to was were which with not also one two such use used using called known other more all some any both each same first new given find what how when where why who we you they then than through between many most'.split())
def tokens(text):return [x for x in re.findall(r"[a-z]{3,}",text.lower()) if x not in STOP]
def phrase_pattern(text):
    # Permit plurals at the end, but never substring matches such as range/oranges.
    words=re.findall(r"[^\W_]+",text.casefold(),re.UNICODE)
    return re.compile(r'(?<!\w)'+r'[\s\-–]+'.join(re.escape(w) for w in words)+r'(?:s)?(?!\w)',re.I) if words else None
def plain_title(title):return re.sub(r'\s*\([^)]*\)$','',title).strip()
class OutlineParser(html.parser.HTMLParser):
    def __init__(self):
        super().__init__();self.stack=[];self.heading=None;self.heading_text=[];self.section='Introduction';self.links=[];self.anchor=None;self.anchor_text=[]
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs);classes=set(attrs.get('class','').split())
        blocked=tag in {'table','style','script','sup'} or bool(classes & {'navbox','sidebar','toc','reflist','metadata','hatnote','mw-editsection'}) or bool(self.stack and self.stack[-1][1])
        if tag not in {'br','img','hr','meta','link','input','wbr'}:self.stack.append((tag,blocked))
        if blocked:return
        if re.fullmatch(r'h[2-6]',tag):self.heading=tag;self.heading_text=[]
        if tag=='a':self.anchor=attrs.get('href','');self.anchor_text=[]
    def handle_data(self,data):
        if self.stack and self.stack[-1][1]:return
        if self.heading:self.heading_text.append(data)
        if self.anchor:self.anchor_text.append(data)
    def handle_endtag(self,tag):
        if not (self.stack and self.stack[-1][1]):
            if tag==self.heading:self.section=''.join(self.heading_text).strip();self.heading=None
            if tag=='a' and self.anchor:
                href=self.anchor;label=''.join(self.anchor_text).strip();self.anchor=None
                if href.startswith('/wiki/'):
                    title=urllib.parse.unquote(href[6:].split('#')[0]).replace('_',' ')
                    if title and ':' not in title and label and self.section.lower() not in {'references','external links','further reading','see also'}:
                        self.links.append({'title':title,'label':label,'section':self.section})
        for i in range(len(self.stack)-1,-1,-1):
            if self.stack[i][0]==tag:del self.stack[i:];break
class Client:
    def __init__(self,cache):self.path=pathlib.Path(cache);self.path.mkdir(parents=True,exist_ok=True);self.calls=0
    def get(self,**params):
        params.update(format='json',formatversion=2,maxlag=5)
        query=urllib.parse.urlencode(sorted(params.items()));path=self.path/(hashlib.sha256(query.encode()).hexdigest()+'.json')
        if path.exists():return json.loads(path.read_text(encoding='utf-8'))
        url=API+'?'+query
        for attempt in range(3):
            try:
                req=urllib.request.Request(url,headers={'User-Agent':'LandscapeProblemBook/0.1 (educational concept indexing; local research)'})
                with urllib.request.urlopen(req,timeout=45) as response:data=json.load(response)
                if 'error' in data:raise RuntimeError(str(data['error']))
                path.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8');self.calls+=1;time.sleep(.15);return data
            except Exception:
                if attempt==2:raise
                time.sleep(attempt+1)

def merge_articles(articles):
    # Several outline names can redirect to one canonical Wikipedia page.
    unique={}
    for article in articles:
        key=article['id']
        if key not in unique:unique[key]=dict(article);continue
        node=unique[key]
        for field in ['aliases','memberships','outline_labels']:
            node[field]=node.get(field,[])+[v for v in article.get(field,[]) if v not in node.get(field,[])]
        if len(article['extract'])>len(node['extract']):node['extract']=article['extract']
    return list(unique.values())

def build_cache(training_texts,destination,max_articles=200,resume=False):
    destination=pathlib.Path(destination);destination.mkdir(parents=True,exist_ok=True);client=Client(destination/'responses')
    previous=json.loads((destination/'concepts.json').read_text(encoding='utf-8')) if resume else None
    if previous:
        candidates={n['title']:n for n in previous['candidate_nodes']};outlines=previous['outlines'];errors=[]
    else:
        candidates={};outlines=[];errors=[]
        for parent,title in ROOTS.items():
            try:
                page=client.get(action='parse',page=title,prop='text|revid')['parse'];parser=OutlineParser();parser.feed(page['text'])
                outlines.append({'title':title,'parent':parent,'revision':page['revid'],'url':'https://en.wikipedia.org/wiki/'+urllib.parse.quote(title.replace(' ','_'))})
                for link in parser.links:
                    target=link['title']
                    if target.startswith(('Outline of ','List of ','Index of ')) or target==title:continue
                    node=candidates.setdefault(target,{'title':target,'memberships':[],'outline_labels':[]})
                    member={'parent':parent,'section':link['section'],'outline':title,'revision':page['revid'],'relation':'listed_under_outline_section'}
                    if member not in node['memberships']:node['memberships'].append(member)
                    if link['label'] not in node['outline_labels']:node['outline_labels'].append(link['label'])
                print('outline',title,'links',len(parser.links),flush=True)
            except Exception as exc:errors.append({'title':title,'error':str(exc)});print('outline failed',title,str(exc),flush=True)
        # Only training text chooses which article bodies to fetch. No test labels/text.
        corpus=' '.join(' '.join(re.findall(r'[^\W_]+',text.casefold(),re.UNICODE)) for text in training_texts)
        corpus=' '+corpus+' '
        for node in candidates.values():
            term=' '.join(re.findall(r'[^\W_]+',plain_title(node['title']).casefold(),re.UNICODE))
            node['training_mentions']=corpus.count(' '+term+' ')+corpus.count(' '+term+'s ') if term else 0
    eligible=[n for n in candidates.values() if n['training_mentions'] and len(plain_title(n['title']))>=4]
    ranked=sorted(eligible,key=lambda n:(-min(n['training_mentions'],100)*math.sqrt(len(tokens(n['title'])) or 1),n['title']))
    # Round-robin roots prevent the largest source domain swallowing the cache budget.
    queues={parent:[n for n in ranked if any(m['parent']==parent for m in n['memberships'])] for parent in ROOTS};selected=[];seen=set()
    while len(selected)<max_articles and any(queues.values()):
        for parent,queue in queues.items():
            while queue and queue[0]['title'] in seen:queue.pop(0)
            if queue and len(selected)<max_articles:
                node=queue.pop(0);seen.add(node['title']);selected.append(node)
    enriched=[]
    for offset in range(0,len(selected),1):
        batch=selected[offset:offset+1]
        try:
            data=client.get(action='query',titles='|'.join(n['title'] for n in batch),redirects=1,prop='extracts|redirects|info|pageprops',explaintext=1,exlimit=1,rdlimit=50,inprop='url')
            aliases=collections.defaultdict(list)
            for r in data.get('query',{}).get('redirects',[]):aliases[r['to']].append(r['from'])
            pages=data.get('query',{}).get('pages',[])
            for page in pages:
                if 'missing' in page or 'disambiguation' in page.get('pageprops',{}) or not page.get('extract'):continue
                title=page['title'];source=next((n for n in batch if n['title']==title or n['title'] in aliases[title]),None)
                if source is None:continue
                alias_records=[{'text':plain_title(title),'source':'article_title'}]
                alias_records += [{'text':r['title'],'source':'redirect'} for r in page.get('redirects',[])]
                alias_records += [{'text':x,'source':'resolved_redirect'} for x in aliases[title]]
                # Outline labels are retained for inspection, not blindly treated as synonyms.
                enriched.append({**source,'id':'wiki:'+str(page['pageid']),'title':title,'pageid':page['pageid'],'revision':page.get('lastrevid'),'url':page.get('fullurl'),'aliases':alias_records,'extract':page['extract'],'extract_limit':None,'redirect_limit':50,'redirects_may_be_truncated':bool(data.get('continue'))})
            print('articles',offset+1,'/',len(selected),title,flush=True) if (offset+1)%10==0 else None
        except Exception as exc:errors.append({'batch':[n['title'] for n in batch],'error':str(exc)});print('batch failed',str(exc),flush=True)
    enriched=merge_articles(enriched)
    cache={'schema':1,'retrieved_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'license':'Wikipedia text: CC BY-SA; URLs, page IDs and revision IDs retained','outlines':outlines,'candidate_nodes':list(candidates.values()),'articles':enriched,'errors':errors,'network_requests':client.calls,'training_only_article_selection':True,'max_articles':max_articles}
    (destination/'concepts.json').write_text(json.dumps(cache,ensure_ascii=False,indent=2),encoding='utf-8');return cache

class WikiMatcher:
    def __init__(self,path,mode='aliases'):
        self.cache=json.loads(pathlib.Path(path).read_text(encoding='utf-8'));self.articles=self.cache['articles'];self.nodes=list(self.articles);self.mode=mode
        fetched={n['title'] for n in self.articles}|{a['text'] for n in self.articles for a in n['aliases']}
        for n in self.cache.get('candidate_nodes',[]):
            if n['title'] in fetched:continue
            self.nodes.append({**n,'id':'wiki-title:'+n['title'],'aliases':[{'text':plain_title(n['title']),'source':'outline_title'}],'extract':'','url':'https://en.wikipedia.org/wiki/'+urllib.parse.quote(n['title'].replace(' ','_')),'revision':None})
        self.context={n['id']:set(tokens(n['extract'].split('\n\n')[0])) for n in self.nodes}
        self.df=collections.Counter(t for n in self.nodes for t in self.context[n['id']])
        self.lexicon=collections.defaultdict(list)
        for n in self.nodes:
            for alias in n['aliases']:
                if mode=='titles' and alias['source'] not in {'article_title','outline_title'}:continue
                # A qualified redirect is not a license to use its ambiguous bare word.
                if alias['source'] not in {'article_title','outline_title'} and '(' in alias['text']:continue
                term=plain_title(alias['text']);words=tokens(term)
                # Abbreviations and extremely broad short names stay review candidates.
                if len(term)<4 or not words:continue
                pat=phrase_pattern(term)
                if pat:self.lexicon[term.casefold()].append((n,alias,pat))
        self.lookup=collections.defaultdict(set)
        for term in self.lexicon:
            first=re.findall(r'[^\W_]+',term,re.UNICODE)[0]
            self.lookup[first].add(term)
    def match(self,problem,solution='',support=''):
        fields={'question':problem,'solution':solution,'support':support};hits={}
        # Preserve offsets while removing executable figure source and TeX commands.
        def clean(text):
            for pattern in [r'\[asy\].*?\[/asy\]',r'\\begin\{(?:asy|tikzpicture)\}.*?\\end\{(?:asy|tikzpicture)\}',r'\\(?:begin|end)\{[^}]+\}|\\[a-zA-Z]+']:
                text=re.sub(pattern,lambda m:' '*len(m.group()),text,flags=re.S)
            return text
        fields={k:clean(v) for k,v in fields.items()}
        context_words=set(tokens(' '.join(fields.values())))
        candidates=set()
        for text in fields.values():
            for word in re.findall(r'[^\W_]+',text.casefold(),re.UNICODE):candidates.update(self.lookup.get(word,()))
        for term in sorted(candidates):
            for node,alias,pat in self.lexicon[term]:
                overlaps=sorted((self.context[node['id']] & context_words)-set(tokens(term)),key=lambda w:(self.df[w],w))
                distinctive=[w for w in overlaps if self.df[w]<=max(2,len(self.articles)*.12)]
                # Single-word polysemy needs independent article-context evidence.
                if len(tokens(term))==1 and len(distinctive)<2:continue
                qualifier=re.search(r'\(([^)]*)\)$',node['title'])
                if qualifier and not (set(tokens(qualifier.group(1))) & context_words):
                    # Preserve the sense attached to a parenthesized title.
                    if len([w for w in distinctive if self.df[w]<=2])<2:continue
                for field,text in fields.items():
                    m=pat.search(text)
                    if not m:continue
                    hit={'concept':node['id'],'name':node['title'],'matched_text':m.group(),'alias_source':alias['source'],'field':field,'start':m.start(),'end':m.end(),'context_terms':distinctive[:8],'url':node['url'],'revision':node['revision'],'memberships':node['memberships'],'relation':'direct_text_match','source_url':node['url'] if node['revision'] is not None else 'https://en.wikipedia.org/wiki/'+urllib.parse.quote(node['memberships'][0]['outline'].replace(' ','_')),'source_revision':node['revision'] if node['revision'] is not None else node['memberships'][0]['revision']}
                    key=(node['id'],field)
                    if key not in hits or len(m.group())>len(hits[key]['matched_text']):hits[key]=hit
        return list(hits.values())
    def catalog(self):
        # Preserve the wider landscape even when an article was not fetched.
        catalog={}
        for n in self.cache.get('candidate_nodes',[]):
            key='wiki-title:'+n['title']
            catalog[key]={'name':n['title'],'parent':' / '.join(sorted({m['parent'] for m in n['memberships']})),'url':'https://en.wikipedia.org/wiki/'+urllib.parse.quote(n['title'].replace(' ','_')),'source':'wikipedia_outline_candidate','assessed':False}
        for n in self.articles:
            catalog.pop('wiki-title:'+n['title'],None)
            # Redirected outline title can differ from the canonical article.
            for alias in n['aliases']:catalog.pop('wiki-title:'+alias['text'],None)
            catalog[n['id']]={'name':n['title'],'parent':' / '.join(sorted({m['parent'] for m in n['memberships']})),'url':n['url'],'source':'retrieved_wikipedia_article','assessed':True}
        return catalog

def read_training(paths):
    texts=[]
    for path in paths:
        path=pathlib.Path(path)
        if path.suffix=='.parquet':
            import pyarrow.parquet as pq
            rows=pq.read_table(path).to_pylist()
        else:rows=json.loads(path.read_text(encoding='utf-8'))
        for r in rows:texts.append('\n'.join(str(r.get(k,'')) for k in ['problem','solution','question','support']))
    return texts
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--training',nargs='+',required=True);p.add_argument('--out',required=True);p.add_argument('--max-articles',type=int,default=200);p.add_argument('--resume',action='store_true');a=p.parse_args()
    c=build_cache([] if a.resume else read_training(a.training),a.out,a.max_articles,a.resume);print(json.dumps({'articles':len(c['articles']),'candidates':len(c['candidate_nodes']),'errors':c['errors']}))
