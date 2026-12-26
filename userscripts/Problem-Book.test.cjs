const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const src = fs.readFileSync(path.join(__dirname, 'Problem-Book.user.js'), 'utf8');
new vm.Script(src);
const begin = src.indexOf('(function coreFactory');
const end = src.lastIndexOf(')());');
assert.ok(begin >= 0 && end > begin, 'Locate embedded pure core');
const C = vm.runInNewContext(src.slice(begin, end + 1) + '()', {URL, Uint8Array, TextDecoder, AbortController, setTimeout, clearTimeout, fetch});
const source = {dataset:'google-research-datasets/mbpp', config:'sanitized', split:'train'};
const fixture = {row_idx:0,row:{task_id:2,prompt:'<script>alert(1)</script>',code:'def f(): pass',test_list:['assert f()'],nested:{topic:'Python'}},truncated_cells:[]};
test('nested paths, manual override and missing fields preserve source semantics', () => {
  const m = C.fields([fixture]).map(path=>({path,role:C.suggest(path)}));
  assert.equal(m.find(x=>x.path.join('.')==='nested.topic').role,'Topic');
  m.push({path:['absent'],role:'Supporting material'});
  m.find(x=>x.path[0]==='code').role='Code';
  const item=C.normalize(fixture,m,source);
  assert.equal(item.blocks.length,5);
  assert.equal(item.blocks.find(x=>x.field[0]==='code').role,'Code');
  assert.equal(item.source.row,0);
});
test('escaped source content and bidirectional book links',()=>{
  const m=C.fields([fixture]).map(path=>({path,role:C.suggest(path)}));
  const p=C.normalize(fixture,m,source);
  const html=C.book([p],{dataset:source.dataset,config:source.config,splits:['train'],title:'Test',notice:'fixture',generatedAt:'now'});
  assert.ok(html.includes('&lt;script&gt;')&&!html.includes('<script>alert(1)'));
  assert.ok(html.includes('href="#a1"')&&html.includes('href="#q1"')&&html.includes('id="a1"'));
});
test('427-row pagination, cap and cancellation',async()=>{
  const offsets=[];
  const request=async(e,p)=>{offsets.push(p.offset);return {num_rows_total:427,rows:Array.from({length:Math.min(p.length,427-p.offset)},(_,i)=>({row_idx:p.offset+i,row:{prompt:'P'}}))}};
  const all=await C.collect(request,source,500);
  assert.equal(all.rows.length,427);
  assert.equal(offsets.join(','),'0,100,200,300,400');
  assert.equal(all.partial,false);
  const capped=await C.collect(request,source,113);
  assert.equal(capped.rows.length,113);
  assert.equal(capped.partial,true);
  await assert.rejects(C.collect(request,source,500,()=>{},()=>true),/Cancelled/);
});
test('incomplete pages and invalid row indices fail explicitly',async()=>{
  await assert.rejects(C.collect(async()=>({num_rows_total:10,rows:[]}),source,10),/Empty page/);
  await assert.rejects(C.collect(async()=>({num_rows_total:10,rows:[{row_idx:3,row:{}}]}),source,10),/Unexpected row index/);
});

test('cached preview avoids the Parquet scan-limited rows endpoint',async()=>{
  const calls=[];
  const row={row_idx:0,row:{question:'Q',answer:'truncated A'},truncated_cells:['answer']};
  const result=await C.preview(async(endpoint)=>{
    calls.push(endpoint);
    if(endpoint==='rows')throw new Error('HTTP 422: Scan size limit exceeded');
    return {rows:[row],features:[{name:'question'},{name:'answer'}],truncated:true};
  },source);
  assert.equal(calls.join(','),'first-rows');
  assert.equal(result.method,'first-rows');
  assert.equal(result.total,null);
  assert.equal(result.partial,true);
  assert.equal(result.rows[0].truncated_cells[0],'answer');
});
test('preview fallback reports the actual source and preserves both errors',async()=>{
  const result=await C.preview(async(endpoint)=>{
    if(endpoint==='first-rows')throw new Error('cached preview unavailable');
    return {rows:[{row_idx:0,row:{question:'Q'}}],features:[{name:'question'}],num_rows_total:118000};
  },source);
  assert.equal(result.method,'rows');
  assert.equal(result.total,118000);
  assert.match(result.warning,/cached preview unavailable/);
  await assert.rejects(C.preview(async(endpoint)=>{throw new Error(endpoint+' blocked')},source),/first-rows blocked.*rows blocked/);
});

test('Kaggle selected-file CSV preserves quoted commas, quotes and multiline cells',()=>{
  const rows=C.parseDelimited('question,answer\r\n"Why, now?","a ""quote""\nsecond line"\r\n',',');
  assert.equal(rows.length,1);
  assert.equal(rows[0].question,'Why, now?');
  assert.equal(rows[0].answer,'a "quote"\nsecond line');
  assert.throws(()=>C.parseDelimited('a,b\n1,2,3',','),/Column count mismatch/);
  assert.throws(()=>C.parseDelimited('a,a\n1,2',','),/unique/);
});
test('Kaggle file URL and platform-specific book provenance',()=>{
  assert.equal(C.kaggleDownload('asteriospanoras/qcc-circuit-atlas','circuits.csv','11'),'https://www.kaggle.com/api/v1/datasets/download/asteriospanoras/qcc-circuit-atlas/circuits.csv?datasetVersionNumber=11');
  assert.throws(()=>C.kaggleDownload('a/b','../x.csv','11'),/Invalid/);
  const row={row_idx:0,row:{question:'Q',answer:'A'}};
  const item=C.normalize(row,[{path:['question'],role:'Problem'},{path:['answer'],role:'Solution'}],{platform:'kaggle',dataset:'a/b',config:'q.csv',split:'file',version:'11'});
  const h=C.book([item],{platform:'kaggle',dataset:'a/b',config:'q.csv',splits:['file'],title:'Test',generatedAt:'now',notice:'test',version:'11'});
  assert.ok(h.includes('https://www.kaggle.com/datasets/a/b'));
  assert.ok(h.includes('href="#a1"'));
});

test('selected ZIP file is extracted without inflating unrelated entries',async()=>{
  const zip=Uint8Array.of(80,75,3,4);
  const payload=Uint8Array.of(1,2,3);
  let inflated=[];
  const load=async()=>({unzipSync:(_,opts)=>{
    const entries=[{name:'folder/data.csv',originalSize:3},{name:'huge.csv',originalSize:1000000000}];
    const out={};for(const f of entries)if(opts.filter(f)){inflated.push(f.name);out[f.name]=payload;}return out;
  }});
  assert.equal(await C.unwrapFile('folder/data.csv',zip,load),payload);
  assert.deepEqual(inflated,['folder/data.csv']);
  await assert.rejects(C.unwrapFile('huge.csv',zip,load),/unpacked limit/);
  assert.deepEqual(inflated,['folder/data.csv']);
});
test('Parquet fallback preserves source shard and row and rejects unsafe decode size',async()=>{
  const source={dataset:'a/b',config:'default',split:'train'};
  const request=async()=>({parquet_files:[{config:'default',split:'train',url:'https://huggingface.co/datasets/a/b/resolve/main/0.parquet',filename:'0.parquet',size:1000}]});
  let size=500;
  const reader=async()=>({parquetMetadataAsync:async()=>({num_rows:10,row_groups:[{num_rows:10,total_byte_size:size}]}),parquetSchema:()=>({children:[{element:{name:'question'}}]}),parquetReadObjects:async({rowEnd})=>Array.from({length:rowEnd},(_,i)=>({question:'Q'+i}))});
  const run=()=>C.collectParquet(request,source,3,['question'],{remaining:1024},()=>false,()=>{},reader,async()=>({compressors:{}}),()=>{throw Error('unexpected fetch')});
  const p=await run();
  assert.equal(p.rows.length,3);
  assert.equal(p.partial,true);
  assert.equal(p.rows[2].parquet.row,2);
  size=200*1024*1024;
  await assert.rejects(run(),/decode budget/);
});
test('v0.2.7 content-based suggest sniffs unlabelled roles without overriding aliases',()=>{
  const rows=[
    {row:{col_q:'Evaluate $\\frac{1}{2} + \\frac{1}{3}$ for positive integers?',col_a:'5/6',col_c:'def solve(x):\n  return x+1',col_t:'assert solve(1) == 2'}},
    {row:{col_q:'Compute the sum $\\sum_{i=1}^n i$ for $n=10$?',col_a:'55',col_c:'def tri(n):\n  return n*(n+1)//2',col_t:'assert tri(4) == 10'}},
  ];
  assert.equal(C.suggest(['col_q'],rows),'Problem');
  assert.equal(C.suggest(['col_a'],rows),'Final answer');
  assert.equal(C.suggest(['col_c'],rows),'Code');
  assert.equal(C.suggest(['col_t'],rows),'Tests');
  assert.equal(C.suggest(['question'],rows),'Problem');
});
test('v0.2.7 repairTex fixes known typos and balances braces; book emits SVG chart and quick-jump index',()=>{
  const r=C.repairTex('\\infy + \\tims \\frac{1}{2');
  assert.equal(r.repaired,true);
  assert.match(r.text,/\\infty/);
  assert.match(r.text,/\\times/);
  assert.ok(r.text.endsWith('}'));
  assert.equal(C.repairTex('x^2 + 1').repaired,false);
  const items=[
    {id:'a/b/0',source:{config:'default',split:'train',row:0},truncated_cells:[],blocks:[{role:'Topic',field:['t'],value:'Algebra'},{role:'Problem',field:['q'],value:'Solve x=1'},{role:'Final answer',field:['a'],value:'1'}]},
    {id:'a/b/1',source:{config:'default',split:'train',row:1},truncated_cells:[],blocks:[{role:'Topic',field:['t'],value:'Geometry'},{role:'Problem',field:['q'],value:'Area?'},{role:'Final answer',field:['a'],value:'4'}]},
  ];
  const html=C.book(items,{title:'V27 Book',platform:'huggingface',dataset:'a/b',config:'default',splits:['train'],generatedAt:'2026-12-26',notice:'Test',acquisition:'rows'});
  assert.match(html,/class="topic-chart"/);
  assert.match(html,/id="quick-index"/);
  assert.match(html,/@page\{/);
});

