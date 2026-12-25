const test=require("node:test");
const assert=require("node:assert/strict");
const {spawnSync}=require("node:child_process");
const {createHash}=require("node:crypto");
const {MAX_CODEPOINTS,MAX_UTF8_BYTES,UNICODE_VERSION,wordKind,analyzeText,TextStatsPanel}=require("../app/text-stats.js");
const samples=["Привет, мир! 😀\r\n\nе\u0301ж 42\n","","  \t\r\n","a\u2028b\u2029","e\u0301-é_42 中文 😀","\u0301! 😀",
  "a\u000ba\u000ca\u001ca\u001da\u001ea\u0085a\ra","\u2000\u001f\u0085\uFEFF","\n\n\n","\r\n","\r\r\n","\u1c89\u{11f04}","😀".repeat(8192)];
test("exact Python 3.12 Unicode 15 classification for every scalar and cross-language text metrics",()=>{
  const py=spawnSync("python",["-c",`import hashlib,json,sys,unicodedata as u
from agent.text_stats import analyze_text
def kind(cp):
    c=u.category(chr(cp))[0]
    return 1 if c in "LN" else 2 if c=="M" else 0
print(json.dumps({"unicode":u.unidata_version,"kind_hash":hashlib.sha256(bytes(map(kind,range(0x110000)))).hexdigest(),"results":[analyze_text(s) for s in json.load(sys.stdin)]}))
`],{input:JSON.stringify(samples),encoding:"utf8",timeout:10000});
  assert.equal(py.status,0,py.stderr);
  const reference=JSON.parse(py.stdout),kind=Buffer.alloc(0x110000);
  for(let cp=0;cp<kind.length;cp++)kind[cp]=wordKind(cp);
  assert.equal(reference.unicode,UNICODE_VERSION);
  assert.equal(createHash("sha256").update(kind).digest("hex"),reference.kind_hash);
  assert.deepEqual(samples.map(analyzeText),reference.results);
  assert.deepEqual(analyzeText(samples[0]),{characters:24,utf8_bytes:39,non_whitespace_characters:17,words:4,lines:3,blank_lines:1,longest_line_characters:14});
});
test("bounded scalar count and strict surrogate refusal; no silent truncation",()=>{
  assert.equal(analyzeText("😀".repeat(MAX_CODEPOINTS)).utf8_bytes,MAX_UTF8_BYTES);
  for(const value of [null,1,"\ud800","\udc00","x".repeat(MAX_CODEPOINTS+1),"😀".repeat(MAX_CODEPOINTS)+"a"])assert.throws(()=>analyzeText(value),/invalid_text/);
});
class E{
  constructor(){this.handlers={};this.children=[];this.value="";this.hidden=true;this.textContent="";}
  addEventListener(type,fn){this.handlers[type]=fn;}
  replaceChildren(...children){this.children=children;}
  append(...children){this.children.push(...children);}
  setAttribute(name,value){this[name]=value;}
  focus(){this.focused=true;}
}
test("manual calculate, edit invalidates all results, clear/close/hidden state does not retain text",()=>{
  let active=true;const elements=new Map(),get=id=>{if(!elements.has(id))elements.set(id,new E());return elements.get(id);};
  const panel=new TextStatsPanel({get,element:()=>new E(),active:()=>active});
  get("textStatsOpen").handlers.click();
  assert.equal(get("textStatsPanel").hidden,false);
  assert.equal(get("textStatsOpen")["aria-expanded"],"true");
  const input=get("textStatsInput"),result=get("textStatsResult");
  input.value=samples[0];input.handlers.input();
  assert.equal(result.hidden,true);
  get("textStatsCalculate").handlers.click();
  assert.equal(result.hidden,false);assert.equal(result.children.length,7);
  const values=Object.fromEntries(result.children.map(x=>[x.children[1]["data-stat"],Number(x.children[1].textContent)]));
  assert.deepEqual(values,analyzeText(samples[0]));
  assert.ok(result.children.every(x=>x.children.every(y=>!y.textContent.includes(samples[0]))));
  input.value="changed";input.handlers.input();
  assert.equal(result.hidden,true);assert.equal(result.children.length,0);
  get("textStatsCalculate").handlers.click();get("textStatsClear").handlers.click();
  assert.equal(input.value,"");assert.equal(result.hidden,true);
  input.value="x".repeat(MAX_CODEPOINTS+1);input.handlers.input();
  assert.equal(input.value,"");assert.match(get("textStatsStatus").textContent,/Поле очищено/);
  input.value=samples[0];get("textStatsCalculate").handlers.click();active=false;
  get("textStatsCalculate").handlers.click();
  assert.equal(input.value,"");assert.equal(result.children.length,0);assert.equal(get("textStatsPanel").hidden,true);
  assert.equal(get("textStatsOpen")["aria-expanded"],"false");
  get("textStatsOpen").handlers.click();assert.equal(panel.opened,false);
  active=true;get("textStatsOpen").handlers.click();input.value="private draft";get("textStatsClose").handlers.click();
  assert.equal(input.value,"");assert.equal(result.hidden,true);assert.equal(get("textStatsOpen").focused,true);
});
