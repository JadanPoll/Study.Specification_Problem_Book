// ==UserScript==
// @name         Pocket – Dataset Problem Book
// @namespace    https://github.com/JadanPoll/Study.Specification_Problem_Book
// @version      0.1.2
// @description  Map Hugging Face dataset fields into navigable problem books; export HTML and JSON.
// @match        https://huggingface.co/*
// @grant        GM_xmlhttpRequest
// @grant        GM.xmlHttpRequest
// @connect      datasets-server.huggingface.co
// @run-at       document-idle
// @updateURL    https://raw.githubusercontent.com/JadanPoll/Study.Specification_Problem_Book/main/userscripts/Problem-Book.user.js
// @downloadURL  https://raw.githubusercontent.com/JadanPoll/Study.Specification_Problem_Book/main/userscripts/Problem-Book.user.js
// ==/UserScript==

(async function main(core){
  'use strict';
  const VERSION='0.1.2', API='https://datasets-server.huggingface.co/';
  const route=()=>{
    const p=location.pathname.split('/').filter(Boolean).map(x=>{try{return decodeURIComponent(x)}catch{return x}});
    if(p[0]!=='datasets'||!p[1])return null;
    const sub=new Set(['viewer','tree','blob','resolve','discussions','commit','commits','settings','community','edit','raw','preview']);
    return p[2]&&!sub.has(p[2])?p[1]+'/'+p[2]:p[1];
  };
  const el=(tag,attrs={},children=[])=>{
    const node=document.createElement(tag);
    for(const [k,v] of Object.entries(attrs)){
      if(k==='text')node.textContent=v;
      else if(k==='class')node.className=v;
      else if(k.startsWith('on'))node.addEventListener(k.slice(2),v);
      else if(k==='value')node.value=v;
      else node.setAttribute(k,v);
    }
    for(const c of children)node.append(c);
    return node;
  };
  const request=async(endpoint,params)=>{
    const url=API+endpoint+'?'+new URLSearchParams(params);
    let status,body;
    const legacy=typeof GM_xmlhttpRequest==='function'?GM_xmlhttpRequest:null;
    const modern=typeof GM!=='undefined'&&typeof GM.xmlHttpRequest==='function'?GM.xmlHttpRequest.bind(GM):null;
    if(legacy||modern){
      const r=await new Promise((resolve,reject)=>{
        try{
          const pending=(legacy||modern)({method:'GET',url,anonymous:true,timeout:25000,onload:resolve,onerror:()=>reject(new Error('Network request failed')),ontimeout:()=>reject(new Error('Request timed out')),onabort:()=>reject(new Error('Request aborted'))});
          if(pending&&typeof pending.then==='function')pending.then(resolve,reject);
        }catch(e){reject(e)}
      });status=r.status;body=r.responseText;
    }else{
      const c=new AbortController(), timer=setTimeout(()=>c.abort(),25000);
      try{const r=await fetch(url,{signal:c.signal,credentials:'omit'});status=r.status;body=await r.text();}finally{clearTimeout(timer)}
    }
    let json;try{json=JSON.parse(body)}catch{throw new Error(endpoint+' returned non-JSON (HTTP '+status+')')}
    if(status<200||status>=300||json.error)throw new Error(endpoint+' HTTP '+status+': '+core.display(json.error??json).slice(0,350));
    return json;
  };
  let host=null,current=null,generation=0;
  const mount=()=>{
    const dataset=route();
    if(dataset===current&&host?.isConnected)return;
    if(dataset===current&&!dataset)return;
    current=dataset;generation++;host?.remove();host=null;
    if(!dataset||!document.body)return;
    host=el('div');host.style.cssText='position:fixed;right:12px;bottom:16px;z-index:2147483646;';document.body.append(host);
    const shadow=host.attachShadow({mode:'open'}), session=generation;
    const active=()=>session===generation&&host?.isConnected;
    const css=`:host{all:initial;color:#18313b;font:13px/1.4 system-ui}*{box-sizing:border-box}button,select,input{font:inherit;color:#18313b;background:#fff;border:1px solid #bdcbd0;border-radius:7px;padding:7px;min-height:34px}button{cursor:pointer}button:disabled{opacity:.45;cursor:default}.pill,.primary{background:#183d49;color:white;border-color:#183d49}.pill{border-radius:999px;padding:9px 15px;box-shadow:0 3px 15px #0003}.panel{width:min(440px,calc(100vw - 24px));max-height:min(78vh,710px);max-height:min(78dvh,710px);overflow:auto;background:#fff;border:1px solid #c4d0d4;border-radius:12px;padding:12px;box-shadow:0 5px 30px #0003;overscroll-behavior:contain}.row{display:flex;align-items:center;gap:7px;flex-wrap:wrap}.head{justify-content:space-between}.grow{flex:1;min-width:0}.muted{color:#637781;font-size:11px;overflow-wrap:anywhere}.status{white-space:pre-wrap;overflow-wrap:anywhere;margin:8px 0}.err{color:#a13b32}label{display:block;margin:8px 0 3px;font-size:11px;color:#536b75}select,input{max-width:100%}.wide{width:100%}.field{border-top:1px solid #e1e7e9;padding:6px 0}.sample{font:11px/1.35 monospace;white-space:pre-wrap;overflow-wrap:anywhere;max-height:65px;overflow:auto;color:#536b75;margin:3px 0}.preview{background:#f3f6f7;border-radius:8px;padding:8px;max-height:210px;overflow:auto}.preview pre{white-space:pre-wrap;overflow-wrap:anywhere;margin:2px 0 8px;font:12px/1.4 system-ui}.preview b{font-size:11px;color:#536b75}details{margin:8px 0}summary{cursor:pointer;font-weight:600}a{color:#216b75}hr{border:0;border-top:1px solid #e1e7e9;margin:10px 0}[hidden]{display:none!important}`;
    shadow.append(el('style',{text:css}));
    const pill=el('button',{class:'pill',text:'▤ Book · '+VERSION,title:'Dataset Problem Book',onclick:()=>{pill.hidden=true;panel.hidden=false;if(!loaded&&!busy)load();}});
    const panel=el('div',{class:'panel'});panel.hidden=true;shadow.append(pill,panel);
    const status=el('div',{class:'status',role:'status','aria-live':'polite'});
    const config=el('select',{class:'wide','aria-label':'Dataset subset'});
    const split=el('select',{class:'wide','aria-label':'Dataset split'});
    const title=el('input',{class:'wide',value:dataset.split('/').at(-1)+' Problem Book','aria-label':'Book title'});
    const limit=el('input',{type:'number',min:'1',max:'10000',value:'500','aria-label':'Maximum rows'});
    const fieldsBox=el('div'), preview=el('div',{class:'preview'}), outputs=el('div',{class:'row'}), counter=el('span',{class:'muted'});
    const prev=el('button',{text:'‹',title:'Previous sample',onclick:()=>{if(sampleIndex>0){sampleIndex--;paint();}}});
    const next=el('button',{text:'›',title:'Next sample',onclick:()=>{if(sampleIndex+1<samples.length){sampleIndex++;paint();}}});
    const refresh=el('button',{text:'↻',title:'Reload dataset',onclick:()=>load()});
    const generate=el('button',{text:'Generate book',class:'primary',onclick:()=>build(false)});
    const previewBook=el('button',{text:'Generate cached preview book',title:'Export available preview rows only; may contain truncated cells',onclick:()=>build(true)});previewBook.hidden=true;
    const sourceLink=el('a',{href:'https://huggingface.co/datasets/'+dataset.split('/').map(encodeURIComponent).join('/')+'/tree/main',target:'_blank',rel:'noopener noreferrer',text:'Dataset files'});
    const cancel=el('button',{text:'Cancel',onclick:()=>{cancelled=true;message('Cancelling after current request…')}});cancel.hidden=true;
    const save=el('button',{text:'Save mapping',onclick:()=>{if(store())message('Mapping saved for '+config.value);}});
    const exportRecipe=el('button',{text:'Recipe JSON',onclick:()=>download('mapping.json',JSON.stringify(recipe(),null,2),'application/json')});
    const importFile=el('input',{type:'file',accept:'.json,application/json','aria-label':'Import mapping recipe'});importFile.hidden=true;
    const importRecipe=el('button',{text:'Import recipe',onclick:()=>importFile.click()});
    importFile.addEventListener('change',async()=>{
      try{
        const f=importFile.files?.[0];if(!f)return;
        const spec=JSON.parse(await f.text());
        if(spec.schema!==1||!Array.isArray(spec.mapping))throw new Error('Not a version 1 mapping recipe');
        const incoming=new Map(spec.mapping.filter(m=>Array.isArray(m.path)&&m.path.every(k=>typeof k==='string')&&core.roles.includes(m.role)).map(m=>[JSON.stringify(m.path),m.role]));
        let matches=0;
        for(const m of mapping){const role=incoming.get(JSON.stringify(m.path));if(role!==undefined){m.role=role;matches++;}}
        if(!matches)throw new Error('No matching field paths in this dataset');
        paint();if(store())message('Imported '+matches+' of '+incoming.size+' recipe fields; unmatched fields left unchanged.');
      }catch(e){message('Import failed: '+e.message,true)}finally{importFile.value=''}
    });
    const copy=el('button',{text:'Copy log',onclick:async()=>{const t=logs.join('\n');try{await navigator.clipboard.writeText(t);message('Log copied');}catch{download('log.txt',t,'text/plain')}}});
    const mapDetails=el('details',{},[el('summary',{text:'Field mapping'}),el('div',{class:'row'},[prev,counter,next]),fieldsBox,el('div',{class:'row'},[save,exportRecipe,importRecipe,importFile])]);mapDetails.open=true;
    panel.append(el('div',{class:'row head'},[el('b',{text:'Dataset Problem Book '+VERSION}),el('div',{class:'row'},[refresh,el('button',{text:'×',title:'Minimize',onclick:()=>{panel.hidden=true;pill.hidden=false;}})])]),el('div',{class:'muted',text:dataset}),status,el('label',{text:'Subset'}),config,el('label',{text:'Split'}),split,mapDetails,el('label',{text:'Live problem / answer preview'}),preview,el('label',{text:'Book title'}),title,el('label',{text:'Maximum records per book (1–10,000; across selected splits)'}),el('div',{class:'row'},[limit,generate,cancel]),el('div',{class:'row'},[previewBook,sourceLink]),outputs,el('hr'),el('div',{class:'row'},[copy,el('span',{class:'muted',text:'Public dataset viewer · no code execution'})]));
    let loaded=false,busy=false,cancelled=false,splits=[],samples=[],sampleIndex=0,mapping=[],logs=[],urls=[],partial=false,sourceCount=null,cached=new Map(),sizeBySplit=new Map();
    const message=(s,error=false)=>{if(!active())return;status.textContent=s;status.className='status'+(error?' err':'');logs.push(new Date().toISOString()+' '+s);if(logs.length>100)logs.shift();};
    function setBusy(v){
      busy=v;for(const n of [config,split,refresh,generate,save,exportRecipe,importRecipe,limit,title,previewBook])n.disabled=v;
      for(const n of fieldsBox.querySelectorAll('select'))n.disabled=v;
      cancel.hidden=!v;generate.disabled=v||!samples.length||!mapping.some(m=>m.role==='Problem');previewBook.disabled=generate.disabled||!cached.size;
    }
    function options(node,values,chosen){node.replaceChildren(...values.map(([v,t])=>el('option',{value:v,text:t})));if(values.some(([v])=>v===chosen))node.value=chosen;}
    const selected=()=>splits.filter(s=>s.config===config.value&&(split.value==='*'||s.split===split.value));
    const storageKey=()=>`pbg.v1:${dataset}:${config.value}`;
    const recipe=()=>({schema:1,dataset,config:config.value,mapping:mapping.map(m=>({path:m.path,role:m.role}))});
    function store(){try{localStorage.setItem(storageKey(),JSON.stringify(recipe()));return true;}catch(e){message('Could not save mapping: '+e.message,true);return false}}
    function restore(){
      let saved;try{saved=JSON.parse(localStorage.getItem(storageKey())||'null')}catch{}
      return new Map((Array.isArray(saved?.mapping)?saved.mapping:[]).filter(m=>Array.isArray(m.path)&&core.roles.includes(m.role)).map(m=>[JSON.stringify(m.path),m.role]));
    }
    function paint(){
      if(!active())return;const sample=samples[sampleIndex];counter.textContent=sample?`${sampleIndex+1}/${samples.length} · ${sample.split} #${sample.row_idx}`:'No rows';
      prev.disabled=sampleIndex<=0;next.disabled=sampleIndex>=samples.length-1;
      fieldsBox.replaceChildren(...mapping.map(m=>{
        const sel=el('select',{'aria-label':'Role for '+core.label(m.path),onchange:()=>{m.role=sel.value;renderPreview();generate.disabled=busy||!mapping.some(x=>x.role==='Problem');previewBook.disabled=generate.disabled||!cached.size;store();}});
        options(sel,core.roles.map(x=>[x,x]),m.role);sel.disabled=busy;
        const value=sample?core.get(sample.row,m.path):undefined;
        return el('div',{class:'field'},[el('div',{class:'row'},[el('b',{class:'grow',text:core.label(m.path)}),sel]),el('div',{class:'sample',text:core.display(value).slice(0,500)||'(empty in this record)'})]);
      }));renderPreview();generate.disabled=busy||!samples.length||!mapping.some(m=>m.role==='Problem');previewBook.disabled=generate.disabled||!cached.size;
    }
    function renderPreview(){
      preview.replaceChildren();
      const s=samples[sampleIndex];if(!s)return;
      const p=core.normalize(s,mapping,{dataset,config:config.value,split:s.split});
      for(const b of p.blocks)preview.append(el('b',{text:b.role+' · '+core.label(b.field)}),el('pre',{text:core.display(b.value).slice(0,2500)}));
      if(!p.blocks.some(b=>b.role==='Problem'))preview.prepend(el('div',{class:'err',text:'No problem content mapped for this record.'}));
    }
    function clearOutputs(){outputs.replaceChildren();for(const u of urls)URL.revokeObjectURL(u);urls=[];}
    function fileLink(name,content,type,label){
      const url=URL.createObjectURL(new Blob([content],{type}));urls.push(url);
      return el('a',{href:url,download:name,text:label});
    }
    function download(name,content,type){const a=fileLink(name,content,type,name);outputs.append(a);a.click();}
    async function load(){
      if(busy)return;setBusy(true);cancelled=false;loaded=false;clearOutputs();samples=[];mapping=[];paint();message('Inspecting dataset splits…');
      try{
        const data=await request('splits',{dataset});
        if(!active()||cancelled)throw new Error('Cancelled');
        splits=(data.splits??[]).filter(s=>typeof s.config==='string'&&typeof s.split==='string');
        if(!splits.length)throw new Error('No viewer-ready splits. Dataset may be gated, unsupported or still processing.');
        const configs=[...new Set(splits.map(s=>s.config))];
        const p=location.pathname.split('/').map(x=>{try{return decodeURIComponent(x)}catch{return x}}), i=p.indexOf('viewer');
        const wanted=i>=0?p[i+1]:config.value;
        options(config,configs.map(c=>[c,c]),wanted|| (configs.includes('sanitized')?'sanitized':configs[0]));
        fillSplits(i>=0?p[i+2]:'*');loaded=true;
        sizeBySplit=new Map();
        try{const sizes=await request('size',{dataset});for(const row of sizes.size?.splits??[])if(Number.isSafeInteger(row.num_rows)&&row.num_rows>=0)sizeBySplit.set(JSON.stringify([row.config,row.split]),row.num_rows);}
        catch(e){logs.push('Size metadata unavailable: '+e.message);}
        await inspect();
      }catch(e){message(e.message,true)}finally{if(active())setBusy(false)}
    }
    function fillSplits(chosen='*'){options(split,[['*','All splits in subset'],...splits.filter(s=>s.config===config.value).map(s=>[s.split,s.split])],chosen)}
    async function inspect(){
      samples=[];sampleIndex=0;mapping=[];partial=false;sourceCount=null;cached=new Map();previewBook.hidden=true;paint();clearOutputs();
      const found=[],features=[],warnings=[];let total=0,known=true;
      for(const s of selected()){
        if(!active()||cancelled)throw new Error('Cancelled');
        const source={dataset,config:s.config,split:s.split};
        message('Inspecting '+s.config+' / '+s.split+' via cached preview…');
        let result, method='first-rows';
        try{result=await core.preview(request,source);}
        catch(e){warnings.push(s.split+': '+e.message);continue;}
        if(!active()||cancelled)throw new Error('Cancelled');
        method=result.method;
        const count=sizeBySplit.get(JSON.stringify([s.config,s.split]))??result.total;
        if(count===null||count===undefined)known=false;else total+=count;
        partial=partial||result.partial;
        cached.set(s.split,{rows:result.rows,total:count??null,method,partial:result.partial});
        found.push(...result.rows.slice(0,5).map(r=>({...r,split:s.split})));features.push(...result.features);
        logs.push(s.split+': '+method+' returned '+result.rows.length+' rows; truncated cells in '+result.rows.filter(r=>r.truncated_cells?.length).length+' rows');
        if(result.warning)logs.push(result.warning);
      }
      sourceCount=known&&!warnings.length?total:null;
      samples=found;const saved=restore();
      mapping=core.fields(samples,features).map(path=>({path,role:saved.get(JSON.stringify(path))??core.suggest(path)}));
      previewBook.hidden=!cached.size;
      paint();
      if(!samples.length){message('No preview rows available. '+warnings.join(' | '),true);return;}
      const cachedCount=[...cached.values()].reduce((n,x)=>n+x.rows.length,0);
      message((sourceCount===null?'Dataset size unknown':sourceCount.toLocaleString()+' dataset rows')+' · '+mapping.length+' fields · '+cachedCount+' cached preview rows. Review mappings; generate full rows or explicitly export the cached preview. '+warnings.join(' | '),Boolean(warnings.length));
    }
    async function change(){if(busy)return;setBusy(true);cancelled=false;try{await inspect()}catch(e){message(e.message,true)}finally{if(active())setBusy(false)}}
    config.addEventListener('change',()=>{fillSplits();change()});split.addEventListener('change',change);
    async function build(previewOnly=false){
      const cap=Number(limit.value);
      if(busy||!Number.isSafeInteger(cap)||cap<1||cap>10000){message('Choose a maximum between 1 and 10,000.',true);return;}
      if(!mapping.some(m=>m.role==='Problem')){message('Map at least one Problem field.',true);return;}
      setBusy(true);cancelled=false;clearOutputs();
      const spec=recipe(), chosen=selected(), bookTitle=title.value.trim()||dataset+' Problem Book';
      const items=[], stats=[];let missing=0;
      try{
        for(const s of chosen){
          if(cancelled||!active())throw new Error('Cancelled');
          const remaining=cap-items.length;if(!remaining)break;
          const source={dataset,config:s.config,split:s.split};
          let page;
          if(previewOnly){
            const cache=cached.get(s.split);if(!cache){stats.push({split:s.split,total:null,exported:0,partial:true,method:'unavailable'});continue;}
            page={rows:cache.rows.slice(0,remaining),total:cache.total,partial:true,method:cache.method};
          }else{
            page=await core.collect(request,source,remaining,(n,total)=>message(`${s.split}: ${n}/${total} · ${items.length+n} collected`),()=>cancelled||!active());
            page.method='rows';
          }
          stats.push({split:s.split,total:page.total,exported:page.rows.length,partial:page.partial,method:page.method});
          for(const row of page.rows){const p=core.normalize(row,spec.mapping,source);if(!p.blocks.some(b=>b.role==='Problem'))missing++;items.push(p);}
        }
        if(cancelled||!active())throw new Error('Cancelled');
        if(!items.length)throw new Error('No records retrieved.');
        if(missing===items.length)throw new Error('None of the retrieved rows contains a mapped problem. Correct the mapping.');
        const truncated=items.filter(p=>p.truncated_cells.length).length;
        const incomplete=previewOnly||stats.some(s=>s.partial)||stats.length!==chosen.length||(sourceCount!==null&&items.length!==sourceCount);
        const notice=(previewOnly?'Cached preview edition only; cells may be shortened by Hugging Face.':incomplete?'Partial edition (row cap or viewer limits).':'All rows reported by the selected viewer splits were retrieved.')+` ${missing} records without problem content retained; ${truncated} records flagged as truncated by viewer.`;
        const meta={schema:1,title:bookTitle,dataset,config:spec.config,splits:chosen.map(s=>s.split),generatedAt:new Date().toISOString(),notice,stats,missing,truncated,incomplete,acquisition:previewOnly?'cached-preview':'rows'};
        const basename=(dataset+'-'+spec.config).replace(/[^a-z0-9_-]+/gi,'-')+'-book'+(previewOnly?'-preview':'');
        outputs.append(fileLink(basename+'.html',core.book(items,meta),'text/html;charset=utf-8','↓ HTML book'),fileLink(basename+'.json',JSON.stringify({meta,recipe:spec,items},null,2),'application/json','↓ Mapped JSON'));
        store();message(`${items.length} records ready. ${notice} Open the HTML and use Print / Save as PDF.`);
      }catch(e){message('Generation stopped: '+e.message+' · no partial file exported.'+(!previewOnly&&cached.size?' You can explicitly generate the cached preview book instead.':''),true)}finally{if(active())setBusy(false)}
    }
  };
  const start=()=>{mount();setInterval(mount,1000);};
  if(document.body)start();else document.addEventListener('DOMContentLoaded',start,{once:true});
})((function coreFactory(){
  const roles=['Ignore','Problem','Solution','Final answer','Tests','Topic','Difficulty','Supporting material','Source ID','Choices','Code','Asset'];
  const aliases={
    'Problem':['question','problem','prompt','instruction','query','problem_statement','question_text','task','input','text'],
    'Solution':['solution','reference_solution','reference_implementation','canonical_solution','explanation','rationale','worked_solution','completion','response','output','code'],
    'Final answer':['answer','answers','final_answer','target','correct_answer','answer_key','label','answer_idx'],
    'Tests':['tests','test','test_list','test_cases','unit_tests','test_imports','assertions','challenge_test_list'],
    'Topic':['topic','theorem','field','subfield','subject','category','domain','tags','concept','concepts'],
    'Difficulty':['difficulty','level'],
    'Supporting material':['context','support','passage','background','supporting_material','hint'],
    'Source ID':['id','task_id','problem_id','question_id','uid','source_id','index'],
    'Choices':['choices','options','answer_choices','candidates'],
    'Code':['starter_code','initial_code','reference_code','workload','program'],
    'Asset':['image','picture','diagram','figure','images','audio','video','assets']
  };
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const display=v=>typeof v==='string'?v:JSON.stringify(v,null,2)??'';
  const norm=s=>s.toLowerCase().replace(/[^a-z0-9]/g,'');
  const label=p=>p.join(' › ');
  function fields(rows,features=[]){
    const out=new Map();
    const put=(path,value)=>{
      if(value && typeof value==='object' && !Array.isArray(value) && Object.keys(value).length && !('src' in value)){
        for(const [k,v] of Object.entries(value))put([...path,k],v);
      }else{const key=JSON.stringify(path);if(!out.has(key))out.set(key,path);}
    };
    for(const r of rows)for(const [k,v] of Object.entries(r.row??{}))put([k],v);
    for(const f of features)if(![...out.values()].some(p=>p[0]===f.name))put([f.name],null);
    return [...out.values()];
  }
  function suggest(path){
    const name=norm(path[path.length-1]);
    for(const [role,keys] of Object.entries(aliases))if(keys.some(k=>norm(k)===name))return role;
    return 'Ignore';
  }
  function get(row,path){return path.reduce((o,k)=>o!=null&&Object.prototype.hasOwnProperty.call(o,k)?o[k]:undefined,row);}
  function normalize(item,mapping,source){
    const blocks=[];
    for(const m of mapping){
      if(!roles.includes(m.role)||m.role==='Ignore')continue;
      const value=get(item.row,m.path);
      if(value===undefined||value===null||value==='')continue;
      blocks.push({role:m.role,field:m.path,value});
    }
    return {id:source.config+'/'+source.split+'/'+item.row_idx,source:{...source,row:item.row_idx},blocks,truncated_cells:item.truncated_cells??[]};
  }
  function topics(item){
    return item.blocks.filter(b=>b.role==='Topic').map(b=>Array.isArray(b.value)?b.value.map(display).join(', '):display(b.value)).filter(Boolean).join(' / ')||'Unclassified';
  }
  function blockHTML(b){
    const title=esc(b.field.join(' / '));
    const val=b.value;
    const text=esc(display(val));
    if(b.role==='Asset'){
      const values=Array.isArray(val)?val:[val];
      return `<div class="block"><b>${title}</b>${values.map(v=>{
        let url;try{url=new URL(typeof v==='object'?v.src:v);}catch{}
        if(url?.protocol==='https:'&&typeof v==='object'&&typeof v.src==='string'&&('height' in v||'width' in v))
          return `<img loading="lazy" src="${esc(url.href)}" alt="${title}" referrerpolicy="no-referrer">`;
        return `<pre>${esc(display(v))}</pre>`;
      }).join('')}</div>`;
    }
    const pre=['Tests','Code'].includes(b.role)||typeof val==='object'||/^(code|referenceimplementation|canonicalsolution)$/.test(norm(b.field.at(-1)));
    return `<div class="block"><b>${esc(b.role)} · ${title}</b><${pre?'pre':'div class="prose"'}>${text}</${pre?'pre':'div'}></div>`;
  }
  function book(items,meta){
    const groups=new Map();
    for(const item of items){const t=topics(item);if(!groups.has(t))groups.set(t,[]);groups.get(t).push(item);}
    const grouped=[...groups].sort((a,b)=>a[0].localeCompare(b[0]));
    const index=new Map(items.map((p,i)=>[p.id,i+1]));
    const solutions=new Set(['Solution','Final answer']);
    const sourceURL='https://huggingface.co/datasets/'+meta.dataset.split('/').map(encodeURIComponent).join('/');
    const renderItem=(p,answer)=>{
      const n=index.get(p.id);
      const answerBlocks=p.blocks.filter(b=>solutions.has(b.role));
      const chosen=answer?answerBlocks:p.blocks.filter(b=>!solutions.has(b.role)&&b.role!=='Topic');
      return `<article id="${answer?'a':'q'}${n}"><h3>${answer?'Answer':'Problem'} ${n}</h3><div class="meta">${esc(p.source.config)} / ${esc(p.source.split)} / row ${esc(p.source.row)}${p.truncated_cells.length?' · Source API marked truncated cells':''} · <a href="${sourceURL}">Dataset</a>${answer?` · <a href="#q${n}">Return to problem</a>`:answerBlocks.length?` · <a href="#a${n}">Reference answer</a>`:''}</div>${chosen.map(blockHTML).join('')}</article>`;
    };
    return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${esc(meta.title)}</title><style>
    *{box-sizing:border-box}body{margin:0 auto;padding:28px 20px;max-width:850px;color:#162d38;background:#fff;font:17px/1.55 Georgia,serif}a{color:#216b75}h1,h2,h3{line-height:1.2}h1{font-size:2.4em}h2{border-bottom:1px solid #a6b8bd;padding-bottom:8px;margin-top:40px}h3{margin:0 0 6px;font:600 18px system-ui}.meta,small,.block>b{font:12px/1.5 system-ui;color:#536b75}.block{margin:10px 0}.block>b{display:block;font-weight:600}.prose{white-space:pre-wrap;overflow-wrap:anywhere}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f0f4f5;padding:10px;font:13px/1.45 monospace;margin:4px 0}img{max-width:100%;max-height:500px;display:block}article{padding:20px 0;border-bottom:1px solid #dce5e7}nav li{margin:5px 0}.cover{padding:35px 0}.warning{color:#845232}.no-print{font:14px system-ui}button{font:inherit;padding:8px 12px} @media print{body{font-size:11pt;max-width:none;padding:0}.no-print{display:none}h2,h3{break-after:avoid}article{break-inside:auto}.block>b{break-after:avoid}.cover{break-after:page}#answers{break-before:page}img{max-height:180mm}pre{font-size:9pt}a{text-decoration:none}}
    </style></head><body><button class="no-print" onclick="window.print()">Print / Save as PDF</button><header class="cover"><small>SPECIFICATION PROBLEM BOOK · DATASET EDITION</small><h1>${esc(meta.title)}</h1><p>${items.length} mapped records · ${groups.size} topic groups</p><p><a href="${sourceURL}">${esc(meta.dataset)}</a> · ${esc(meta.config)} · ${esc(meta.splits.join(', '))}</p><p class="warning">${esc(meta.notice)} Source answers are not independently verified. Topic groups reflect selected fields; no inferred curriculum coverage. Math markup is retained as source text. External media may expire.</p><small>Generated ${esc(meta.generatedAt)} · Dataset viewer snapshot; revision not pinned.</small></header><nav><h2>Contents</h2><ul>${grouped.map(([t,ps],i)=>`<li><a href="#topic${i}">${esc(t)}</a> (${ps.length})</li>`).join('')}<li><a href="#answers">Reference answers</a></li></ul></nav>${grouped.map(([t,ps],i)=>`<section id="topic${i}"><h2>${esc(t)}</h2>${ps.map(p=>renderItem(p,false)).join('')}</section>`).join('')}<section id="answers"><h2>Reference answers</h2>${items.filter(p=>p.blocks.some(b=>solutions.has(b.role))).map(p=>renderItem(p,true)).join('')||'<p>No reference answers mapped.</p>'}</section></body></html>`;
  }
  async function collect(request,source,limit,onProgress=()=>{},isCancelled=()=>false){
    const result=[];let total=null,offset=0,partial=false;
    while(offset<limit&&(total===null||offset<total)){
      if(isCancelled())throw new Error('Cancelled');
      const length=Math.min(100,limit-offset,total===null?100:total-offset);
      const data=await request('rows',{...source,offset,length});
      if(isCancelled())throw new Error('Cancelled');
      if(!Array.isArray(data.rows)||!Number.isSafeInteger(data.num_rows_total)||data.num_rows_total<0)throw new Error('Invalid rows response');
      if(total!==null&&total!==data.num_rows_total)throw new Error('Dataset row count changed during retrieval');
      total=data.num_rows_total;partial=partial||data.partial===true;
      if(data.rows.length>length)throw new Error('Unexpected page length');
      for(let i=0;i<data.rows.length;i++){
        const r=data.rows[i];if(r.row_idx!==offset+i||!r.row||typeof r.row!=='object')throw new Error('Unexpected row index at '+(offset+i));
      }
      result.push(...data.rows);offset+=data.rows.length;onProgress(offset,total);
      if(data.rows.length===0&&offset<Math.min(limit,total))throw new Error('Empty page at '+offset+' of '+total);
    }
    return {rows:result,total:total??0,partial:partial||result.length<(total??0)};
  }
  async function preview(request,source){
    function validate(data){
      if(!Array.isArray(data.rows)||!Array.isArray(data.features))throw new Error('Invalid preview response');
      for(let i=0;i<data.rows.length;i++){const r=data.rows[i];if(!r||r.row_idx!==i||!r.row||typeof r.row!=='object')throw new Error('Invalid preview row '+i);}
      return data;
    }
    try{
      const d=validate(await request('first-rows',source));
      if(!d.rows.length)throw new Error('Cached preview returned no rows');
      return {rows:d.rows,features:d.features,total:null,partial:true,method:'first-rows'};
    }catch(first){
      try{
        const d=validate(await request('rows',{...source,offset:0,length:5}));
        return {rows:d.rows,features:d.features,total:Number.isSafeInteger(d.num_rows_total)?d.num_rows_total:null,partial:d.partial===true,method:'rows',warning:'first-rows failed: '+first.message};
      }catch(second){throw new Error('first-rows: '+first.message+'; rows: '+second.message);}
    }
  }
  return {roles,display,label,fields,suggest,get,normalize,book,collect,preview};
})());
