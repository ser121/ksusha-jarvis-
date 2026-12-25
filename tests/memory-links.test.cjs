const test=require("node:test");
const assert=require("node:assert/strict");
const {LinksPanel,validatePage,validateResult}=require("../app/memory-links.js");
const ID="8c5a37bd-3fce-4a65-a808-65128502ec02",OTHER="8c5a37bd-3fce-4a65-a808-65128502ec03";
const now="2026-12-25T00:00:00Z";
const row=(extra={})=>({id:ID,item_a:"a",item_b:"b",status:"active",revision:0,created_at:now,updated_at:now,...extra});
const preview=(extra={})=>({...row(),related_id:"b",related_type:"project",related_title:"<fixture>",...extra});
const listing=(items=[],status="active",id="a",offset=0,total=items.length)=>({items,offset,limit:20,total,scanned:items.length,omitted:0,next_offset:offset+items.length<total?offset+items.length:null,pagination_limited:false,item_id:id,status});
const item=(id,title)=>({id,item_type:"project",status:"active",title,content:"Synthetic",item_key:null,valid_until:null,preview_truncated:false});
const picker=(items=[item("a","Source"),item("b","Target")])=>({folder:"all",offset:0,limit:20,total_active:items.length,counts:{fact:0,event:0,preference:0,decision:0,task:0,project:items.length,conversation_note:0},page_total:items.length,scanned:items.length,omitted:0,next_offset:null,pagination_limited:false,items});
class Element{
  constructor(){this.handlers={};this.children=[];this.hidden=false;this.disabled=false;this.textContent="";}
  addEventListener(k,f){this.handlers[k]=f;} append(...x){this.children.push(...x);}replaceChildren(...x){this.children=x;}
}
function fixture(handler){
  const elements=new Map(),calls=[],opened=[];let current={id:"a",record:{title:"Source"}};
  const get=id=>{if(!elements.has(id))elements.set(id,new Element());return elements.get(id);};
  const b=new LinksPanel({get,element:()=>new Element(),api:async(path,options)=>{calls.push({path,options});return handler(path,options);},active:s=>s===current,openEdit:id=>opened.push(id)});
  return {b,get,calls,opened,selection:current,disable:()=>{current=null;}};
}
test("link pages attest owner-record scope, status, counterpart, canonical pair and pagination",()=>{
  assert.equal(validatePage(listing([preview()]),"a","active",0).items[0].related_id,"b");
  for(const x of [listing([preview({related_id:"c"})]),listing([preview({item_a:"b",item_b:"a"})]),listing([preview({revision:1})]),listing([preview({status:"archived",revision:1})]),listing([preview({item_a:"b",item_b:"c",related_id:"c"})]),listing([preview({related_type:"__proto__"})]),listing([preview({related_title:"x".repeat(161)})]),listing([preview(),preview({id:OTHER})]),{...listing([preview()]),item_id:"c"},{...listing([preview()]),next_offset:20},{...listing([preview()]),total:2001}])assert.throws(()=>validatePage(x,"a","active",0));
});
test("mutation response must attest exact pair, resulting status and revision",()=>{
  const p={a:"a",b:"b",id:ID,status:"archived",revision:1};
  assert.equal(validateResult(p,row({status:"archived",revision:1})).id,ID);
  for(const r of [row(),row({id:OTHER,status:"archived",revision:1}),row({item_b:"c",status:"archived",revision:1}),row({status:"archived",revision:3})])assert.throws(()=>validateResult(p,r));
});
test("v1/v2 unavailable never requests links or migration",async()=>{
  const f=fixture(()=>({enabled:false,migration_required:true}));
  await f.b.open(f.selection);assert.equal(f.calls.length,1);assert.equal(f.get("linksControls").hidden,true);
  assert.match(f.get("linksStatus").textContent,/миграция v3/);await f.b.confirm();assert.equal(f.calls.length,1);
});
test("create selects bounded owner page, excludes self, requires separate confirmation",async()=>{
  let exists=false;
  const f=fixture((path,opts)=>{
    if(path.endsWith("capabilities"))return {enabled:true,migration_required:false};
    if(path.startsWith("/v2/memory/page"))return picker();
    if(opts.method==="POST"){exists=true;return row();}
    return listing(exists?[preview()]:[]);
  });
  await f.b.open(f.selection);assert.equal(f.calls.length,2);
  await f.b.loadPicker(0);assert.equal(f.get("linksPickerList").children.length,1);
  f.get("linksPickerList").children[0].children[3].children[0].handlers.click();
  assert.equal(f.calls.length,3);assert.match(f.get("linksConfirmText").textContent,/Source.*Target/);
  await f.b.confirm();assert.equal(f.calls.length,5);assert.deepEqual(JSON.parse(f.calls[3].options.body),{item_a:"a",item_b:"b",confirm:true});
  assert.equal(f.get("linksList").children[0].children[0].textContent,"<fixture>");
  await f.b.confirm();assert.equal(f.calls.length,5);
  f.get("linksList").children[0].children[2].children[0].handlers.click();assert.deepEqual(f.opened,["b"]);
});
test("archive and restore use exact visible CAS and opposite resulting list",async()=>{
  let status="active",revision=0;
  const f=fixture((path,opts)=>{
    if(path.endsWith("capabilities"))return {enabled:true,migration_required:false};
    if(opts.method==="POST"){status=path.endsWith("archive")?"archived":"active";revision++;return row({status,revision});}
    return listing([preview({status,revision})],status);
  });
  await f.b.open(f.selection);f.b.prepareStatus(f.b.page.items[0]);await f.b.confirm();
  assert.equal(f.calls[2].path,"/v2/memory/links/"+ID+"/archive");assert.deepEqual(JSON.parse(f.calls[2].options.body),{expected_revision:0,confirm:true});
  assert.equal(f.b.kind,"archived");f.b.prepareStatus(f.b.page.items[0]);await f.b.confirm();
  assert.equal(f.calls[4].path,"/v2/memory/links/"+ID+"/restore");assert.deepEqual(JSON.parse(f.calls[4].options.body),{expected_revision:1,confirm:true});
  assert.equal(f.b.kind,"active");
});
test("ambiguous response blocks retries until explicit refresh",async()=>{
  const f=fixture((path,o)=>path.endsWith("capabilities")?{enabled:true,migration_required:false}:o.method==="POST"?row({item_b:"c"}):listing([preview()]));
  await f.b.open(f.selection);f.b.prepareStatus(f.b.page.items[0]);await f.b.confirm();
  assert.match(f.get("linksStatus").textContent,/не подтверждено/);await f.b.confirm();assert.equal(f.calls.length,3);
  assert.equal(f.get("linksList").children.length,0);f.b.reload();await new Promise(r=>setImmediate(r));assert.equal(f.calls.length,4);
});
test("stale asynchronous and detached controls cannot leak or mutate after close",async()=>{
  let resolve;
  const f=fixture((path)=>path.endsWith("capabilities")?{enabled:true,migration_required:false}:path.startsWith("/v2/memory/page")?new Promise(r=>resolve=r):listing([preview()]));
  await f.b.open(f.selection);
  const old=f.get("linksList").children[0].children[2].children[1].handlers.click;
  const pending=f.b.loadPicker(0);f.b.close();resolve(picker());await pending;
  old();await f.b.confirm();assert.equal(f.calls.length,3);assert.equal(f.get("linksPanel").hidden,true);
  assert.equal(f.get("linksSource").textContent,"");assert.equal(f.get("linksList").children.length,0);assert.equal(f.get("linksPickerList").children.length,0);
});
test("malformed target response has no fallback or draft",async()=>{
  const f=fixture(path=>path.endsWith("capabilities")?{enabled:true,migration_required:false}:path.startsWith("/v2/memory/page")?{...picker(),folder:"projects"}:listing());
  await f.b.open(f.selection);await f.b.loadPicker(0);assert.equal(f.calls.length,3);
  assert.equal(f.b.picker,null);assert.equal(f.get("linksPickerList").children.length,0);await f.b.confirm();assert.equal(f.calls.length,3);
});
