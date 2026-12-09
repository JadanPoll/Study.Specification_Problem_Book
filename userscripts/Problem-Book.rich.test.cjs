const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
const katex=require('katex');
const MarkdownIt=require('markdown-it');
const src=fs.readFileSync(path.join(__dirname,'Problem-Book.user.js'),'utf8');
const start=src.indexOf('(function coreFactory'),end=src.lastIndexOf(')());');
const C=vm.runInNewContext(src.slice(start,end+1)+'()', {URL});
const render=C.makeRichRenderer(katex,MarkdownIt);
test('real DeepScaleR-style inline math, fractions, percentages and display equations',()=>{
  const q=String.raw`The operation $\otimes$ is defined by $a\otimes b=\frac{a^2}{b}$. Determine $20\%$.

1. **Apply the operation:**
\[
(1\otimes 2)\otimes 3
\]

$$
\frac{1}{3}
$$`;
  const html=render(q,'Problem');
  assert.equal((html.match(/<math\b/g)||[]).length,5,html);
  assert.match(html,/<mfrac>/);
  assert.match(html,/<strong>Apply the operation:<\/strong>/);
  assert.match(render(String.raw`-\frac{2}{3}`,'Final answer'),/<mfrac>/);
});
test('code and ordinary currency remain legible, source HTML is inert',()=>{
  const input='The price was $10 and $20. '+String.fromCharCode(96)+'$x$'+String.fromCharCode(96)+'\n<script>alert(1)</script>';
  const html=render(input,'Problem');
  assert.match(html,/\$10 and \$20/);
  assert.match(html,/<code>\$x\$<\/code>/);
  assert.doesNotMatch(html,/<script>/);
  assert.match(html,/&lt;script&gt;/);
  assert.doesNotMatch(render(String.raw`$\href{javascript:alert(1)}{x}$`,'Problem'),/<a\s/);
});
test('generated book contains static math, answer links, and no empty taxonomy',()=>{
  const p=C.normalize({row_idx:0,row:{problem:String.raw`Find $\frac{1}{2}$ of 10.`,answer:'5'}},[{path:['problem'],role:'Problem'},{path:['answer'],role:'Final answer'}],{dataset:'a/b',config:'default',split:'train'});
  const html=C.book([p],{dataset:'a/b',config:'default',splits:['train'],title:'Math',generatedAt:'now',notice:'test'},render);
  assert.match(html,/<mfrac>/);
  assert.match(html,/href="#a1"/);
  assert.match(html,/href="#q1"/);
  assert.doesNotMatch(html,/Unclassified/);
  assert.doesNotMatch(html,/<script\b/);
});