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
const C = vm.runInNewContext(src.slice(begin, end + 1) + '()');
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
