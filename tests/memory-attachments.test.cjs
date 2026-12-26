const test=require("node:test"),assert=require("node:assert/strict"),{webcrypto}=require("node:crypto");
const {AttachmentPanel,validateCapability,validatePage,validateResult,fileMetadata,readDownload,sha256}=require("../app/memory-attachments.js");
const ID="8c5a37bd-3fce-4a65-a808-65128502ec02",NOW="2026-12-25T00:00:00Z";
const bytes=new TextEncoder().encode("synthetic"),hash="b3cc0475bb78aab4a1a229f003e101a81e4b8078b8b07db14087df097dcceab2";
const caps=(enabled=true)=>({enabled,migration_required:!enabled,max_file_bytes:2097152,max_owner_bytes:20971520,max_owner_attachments:200});
const record=(extra={})=>({id:ID,item_id:"a",filename:"Тест.txt",media_type:"text/plain",size:bytes.length,sha256:hash,status:"active",revision:0,created_at:NOW,updated_at:NOW,...extra});
const listing=(items=[],status="active",id="a",offset=0,total=items.length)=>({items,offset,limit:20,total,scanned:items.length,omitted:0,next_offset:offset+items.length<total?offset+items.length:null,pagination_limited:false,item_id:id,status});
const file=(extra={})=>({name:"Тест.txt",type:"text/plain",size:bytes.length,arrayBuffer:async()=>bytes.buffer,...extra});
function response(data,r,extra={}){
  return new Response(data,{status:200,headers:{"Content-Type":"application/octet-stream","Content-Length":String(r.size),"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","X-Content-SHA256":r.sha256,"Content-Disposition":"attachment; filename=attachment; filename*=UTF-8''"+encodeURIComponent(r.filename),...extra}});
}
class Element{
  constructor(){this.handlers={};this.children=[];this.hidden=false;this.disabled=false;this.textContent="";this.value="";}
  addEventListener(k,f){this.handlers[k]=f;} append(...x){this.children.push(...x);}replaceChildren(...x){this.children=x;}
}
function fixture(handler,dl=async()=>null,subtle=webcrypto.subtle){
  const elements=new Map(),calls=[],delivered=[],downloads=[];let current={id:"a",record:{title:"Synthetic record"}},cleared=0;
  const get=id=>{if(!elements.has(id))elements.set(id,new Element());return elements.get(id);};
  const b=new AttachmentPanel({get,element:()=>new Element(),api:async(path,options)=>{calls.push({path,options});return handler(path,options);},
    download:async(path,signal)=>{downloads.push({path,signal});return dl(path,signal);},deliver:(bytes,name)=>delivered.push({bytes,name}),
    clearDownloads:()=>cleared++,active:s=>s===current,subtle});
  return {b,get,calls,delivered,downloads,selection:current,disable:()=>{current=null;},cleared:()=>cleared};
}
test("capability and metadata page require exact schema, scope, status, bounds and parity",()=>{
  assert.equal(validateCapability(caps()).enabled,true);
  for(const x of [{...caps(),max_file_bytes:1},{...caps(),migration_required:true},{...caps(),unknown:true}])assert.throws(()=>validateCapability(x));
  assert.equal(validatePage(listing([record()]),"a","active",0).items[0].filename,"Тест.txt");
  for(const x of [listing([record({item_id:"other"})]), listing([record({filename:"../x.txt"})]),listing([record({media_type:"text/html"})]),listing([record({size:2097153})]),listing([record({sha256:"BAD"})]),listing([record({status:"archived",revision:0})]),listing([record({revision:1})]),listing([record(),record()]),{...listing([record()]),item_id:"other"},{...listing([record()]),total:201},{...listing([record()]),omitted:1}])assert.throws(()=>validatePage(x,"a","active",0));
  assert.throws(()=>validateResult(record({item_id:"other"}),record()));assert.throws(()=>validateResult(record({revision:2}),record()));
});
test("local file metadata bounds name and allowlist, no read during selection",()=>{
  let reads=0;assert.equal(fileMetadata(file({arrayBuffer:()=>{reads++;}})).filename,"Тест.txt");assert.equal(reads,0);
  assert.equal(fileMetadata(file({name:"Тест.png",type:""})).media_type,"image/png");
  for(const x of [file({size:0}),file({size:2097153}),file({name:"../a.txt"}),file({type:"text/html"}),file({name:"x.svg",type:""})])assert.throws(()=>fileMetadata(x));
});
test("old schema never reads list or sends mutation",async()=>{
  const f=fixture(()=>caps(false));await f.b.open(f.selection);assert.equal(f.calls.length,1);assert.match(f.get("attachmentsStatus").textContent,/миграция v4/);
  f.b.pick(file());await f.b.confirm();assert.equal(f.calls.length,1);
});
test("explicit confirm gates file read, canonical body and exact attestation",async()=>{
  let reads=0,uploaded=null;
  // Return precisely the metadata fields; no file body or confirm in result.
  let saved=null;const g=fixture((path,o)=>{
    if(path.endsWith("capabilities"))return caps();
    if(o.method==="POST"){uploaded=JSON.parse(o.body);saved=record({sha256:uploaded.sha256});return saved;}
    return listing(saved?[saved]:[]);
  });
  await g.b.open(g.selection);g.b.pick(file({arrayBuffer:async()=>{reads++;return bytes.buffer;}}));
  assert.equal(reads,0);assert.equal(g.calls.length,2);assert.match(g.get("attachmentsConfirmText").textContent,/Тест.txt/);
  await g.b.confirm();
  assert.equal(reads,1);assert.equal(g.calls.length,4);assert.deepEqual(uploaded,{item_id:"a",filename:"Тест.txt",media_type:"text/plain",size:bytes.length,sha256:await sha256(bytes,webcrypto.subtle),contents_base64:Buffer.from(bytes).toString("base64"),confirm:true});
  assert.equal(g.b.page.items.length,1);assert.match(g.get("attachmentsStatus").textContent,/подтверждено/);
  await g.b.confirm();assert.equal(g.calls.length,4);
});
test("CAS archive/restore exact and ambiguous response blocks until refresh",async()=>{
  let r=record(),bad=false;
  const f=fixture((path,o)=>{
    if(path.endsWith("capabilities"))return caps();
    if(o.method==="POST"){r={...r,status:path.endsWith("archive")?"archived":"active",revision:r.revision+1};return bad?{...r,item_id:"other"}:r;}
    return listing([r],r.status);
  });
  await f.b.open(f.selection);f.b.prepareStatus(f.b.page.items[0]);await f.b.confirm();
  assert.deepEqual(JSON.parse(f.calls[2].options.body),{expected_revision:0,confirm:true});assert.equal(f.b.kind,"archived");
  bad=true;f.b.prepareStatus(f.b.page.items[0]);await f.b.confirm();assert.equal(f.b.blocked,true);
  assert.match(f.get("attachmentsStatus").textContent,/не подтверждено/);await f.b.confirm();assert.equal(f.calls.length,5);
});
test("download verifies exact inert headers, byte length, digest and rejects corrupt/oversize",async()=>{
  const r=record({sha256:await sha256(bytes,webcrypto.subtle)}),signal=new AbortController().signal;
  assert.deepEqual(await readDownload(response(bytes,r),r,signal,webcrypto.subtle),bytes);
  for(const res of [response(bytes,r,{"Content-Type":"text/plain"}),response(bytes,r,{"Cache-Control":"public"}),response(bytes,r,{"Content-Disposition":"inline"}),response(bytes,r,{"Content-Length":"1"}),response(new Uint8Array(bytes.length),r),response(new Uint8Array(bytes.length+1),r),response(new Uint8Array(bytes.length-1),r)])await assert.rejects(readDownload(res,r,signal,webcrypto.subtle));
});
test("chosen download only, no inline and close invalidates late file/metadata",async()=>{
  const r=record({sha256:await sha256(bytes,webcrypto.subtle)});
  const f=fixture(path=>path.endsWith("capabilities")?caps():listing([r]),async()=>response(bytes,r));
  await f.b.open(f.selection);assert.equal(f.downloads.length,0);await f.b.getFile(f.b.page.items[0]);
  assert.equal(f.downloads.length,1);assert.equal(f.delivered[0].name,"Тест.txt");assert.deepEqual(f.delivered[0].bytes,bytes);
  let resolve;const g=fixture(path=>path.endsWith("capabilities")?caps():listing([r]),()=>new Promise(r=>resolve=r));
  await g.b.open(g.selection);const pending=g.b.getFile(g.b.page.items[0]);g.b.close();resolve(response(bytes,r));await pending;
  assert.equal(g.delivered.length,0);assert.equal(g.get("attachmentsList").children.length,0);assert.equal(g.get("attachmentsSource").textContent,"");
  assert.equal(g.downloads[0].signal.aborted,true);
});
test("late local file read after close never sends request; absent SHA disables I/O",async()=>{
  let resolve;const f=fixture(path=>path.endsWith("capabilities")?caps():listing());
  await f.b.open(f.selection);f.b.pick(file({arrayBuffer:()=>new Promise(r=>resolve=r)}));const pending=f.b.confirm();f.b.close();resolve(bytes.buffer);await pending;
  assert.equal(f.calls.length,2);assert.equal(f.b.pending,null);assert.equal(f.get("attachmentsFile").value,"");
  const g=fixture(path=>path.endsWith("capabilities")?caps():listing([record()]),async()=>null,null);
  await g.b.open(g.selection);assert.equal(g.get("attachmentsFile").disabled,true);g.b.pick(file());await g.b.confirm();await g.b.getFile(g.b.page.items[0]);assert.equal(g.calls.length,2);assert.equal(g.downloads.length,0);
});
