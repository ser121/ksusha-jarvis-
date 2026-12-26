const test=require("node:test");
const assert=require("node:assert/strict");
const ui=require("../app/agent-notifications.js");
const id=n=>"00000000-0000-0000-0000-"+String(n).padStart(12,"0");
const ts="2026-12-25T13:03:00.123456+00:00",earlier="2026-12-25T13:03:00.123455+00:00";
const row=(n=1,status="succeeded",finished_at=ts,tool="clock.now")=>({event_key:id(n)+":"+status,task_id:id(n),tool,status,finished_at});
const cursor=(scope,r)=>scope+"|"+r.finished_at+"|"+r.task_id;
const page=(items=[row()],scope="all",after=null,next_after=null)=>({available:true,migration_required:false,schema_version:3,filter:scope,after,next_after,items,observed_at:ts});
test("terminal pages exactly attest scope, cursor, microsecond and UUID descending order",()=>{
  const items=Array.from({length:20},(_,i)=>row(21-i));
  const next=cursor("all",items.at(-1));
  assert.equal(ui.validatePage(page(items,"all",null,next),"all",null).items.length,20);
  assert.equal(ui.validatePage(page([row(1)],"all",next),"all",next).items.length,1);
  assert.equal(ui.validatePage(page([row(3),row(5,"failed",earlier)]),"all",null).items[1].status,"failed");
  assert.equal(ui.validatePage(page([row(1,"cancelled",earlier,"reminder.local")],"cancelled"),"cancelled",null).items[0].tool,"reminder.local");
  assert.equal(ui.validatePage(page([]),"all",null).items.length,0);
  assert.equal(ui.validatePage({...page([]),available:false,migration_required:true,schema_version:2},"all",null).migration_required,true);
});
test("fail closed on malformed events, payload fields, duplicate identity/order, filters and cursors",()=>{
  const one=row(),two=row(2),items=Array.from({length:20},(_,i)=>row(20-i));
  for(const x of [{...page(),schema_version:2},{...page(),available:false},{...page(),filter:"failed"},
    {...page(),after:cursor("all",two)},page([one],"all",null,cursor("all",one)),page(items,"all",null,cursor("all",two)),
    page([...items,row(0)]),page([one,two]),page([one,one]),page([one,{...one,status:"failed",event_key:id(1)+":failed"}]),
    page([{...one,event_key:id(1)+":failed"}]),page([{...one,status:"queued",event_key:id(1)+":queued"}]),
    page([{...one,tool:"shell"}]),page([{...one,tool:["clock.now"]}]),page([{...one,task_id:"x"}]),
    page([{...one,finished_at:"2026-02-31T13:00:00.000000+00:00"}]),page([{...one,args:{secret:"private"}}]),
    page([{...one,result:"x"}]),page([{...one,text:"x"}]),{...page(),unread:true},{...page(),delivered:true},
    {...page(),available:false,migration_required:true,schema_version:0}]){
    assert.throws(()=>ui.validatePage(x,"all",null));
  }
  assert.throws(()=>ui.validatePage(page([one],"failed"),"failed",null));
  assert.throws(()=>ui.validatePage(page([two],"all",cursor("all",one)),"all",cursor("all",one)));
  assert.throws(()=>ui.validatePage(page([row(2,"succeeded",earlier)],"all",cursor("all",two)),"all",cursor("all",two)));
  assert.throws(()=>ui.validatePage(page([],"all",cursor("failed",one)),"all",cursor("failed",one)));
});
class Element{
  constructor(){this.handlers={};this.children=[];this.hidden=true;this.disabled=false;this.value="";this.textContent="";this.dataset={};}
  addEventListener(name,fn){this.handlers[name]=fn;}
  append(...x){this.children.push(...x);}
  replaceChildren(...x){this.children=x;}
  scrollIntoView(){}
  setAttribute(){}
  click(){if(!this.disabled)this.handlers.click?.();}
}
function fixture(override=null){
  const elements=new Map(),calls=[];let active=true,can=true;
  const get=key=>{if(!elements.has(key))elements.set(key,new Element());return elements.get(key);};
  const items=Array.from({length:20},(_,i)=>row(21-i)),next=cursor("all",items.at(-1));
  const api=async(path,opts,bytes)=>{
    calls.push({path,opts,bytes});if(override){const r=override(path,opts);if(r!==undefined)return await r;}
    if(path.includes("filter=failed"))return page([row(2,"failed")],"failed");
    if(path.includes("&after="))return page([row(1)],"all",next);
    return page(items,"all",null,next);
  };
  const feed=new ui.NotificationFeed({get,element:()=>new Element(),api,active:()=>active,canRequest:()=>can});
  return {feed,get,calls,setActive:x=>active=x,setCan:x=>can=x};
}
test("explicit opening/refresh/page/filter reads only, replacement prevents duplicates and close clears",async()=>{
  const f=fixture();assert.equal(f.calls.length,0);
  await f.feed.open();assert.equal(f.calls[0].path,"/agent/notifications/page?filter=all");
  assert.ok(f.calls.every(x=>x.opts.method===undefined&&x.opts.redirect==="error"&&x.bytes===ui.MAX_WIRE));
  assert.equal(f.get("notificationItems").children.length,20);
  await f.feed.load(f.feed.page.next_after);assert.equal(f.get("notificationItems").children.length,1);
  assert.ok(f.calls[1].path.endsWith(encodeURIComponent(cursor("all",row(2)))));
  await f.feed.load(null);assert.equal(f.get("notificationItems").children.length,20);
  await f.feed.load(null);assert.equal(f.get("notificationItems").children.length,20);
  f.get("notificationFilter").value="failed";f.get("notificationFilter").handlers.change();
  await new Promise(resolve=>setImmediate(resolve));assert.equal(f.get("notificationItems").children.length,1);
  assert.equal(f.get("notificationItems").children[0].dataset.outcome,"failed");
  assert.equal(f.calls.at(-1).path,"/agent/notifications/page?filter=failed");
  f.feed.close();assert.equal(f.get("notificationItems").children.length,0);
  assert.equal(f.get("notificationObserved").textContent,"");assert.equal(f.get("notificationFilter").value,"all");
  assert.equal(f.get("notificationPanel").hidden,true);
});
test("exact review facts expose UTC microseconds, event key and scoped cursor without writes or retained rows",async()=>{
  const f=fixture();await f.feed.open();
  const metadata=()=>f.get("notificationItems").children[0].children[4].children[1].textContent;
  assert.deepEqual(JSON.parse(metadata()),{event_key:row(21).event_key,finished_at:ts,filter:"all",after:null});
  assert.equal(f.calls.length,1);
  const previous=f.feed.page.next_after;await f.feed.load(previous);
  assert.deepEqual(JSON.parse(metadata()),{event_key:row(1).event_key,finished_at:ts,filter:"all",after:previous});
  assert.equal(f.calls.length,2);
  f.get("notificationFilter").value="failed";f.get("notificationFilter").handlers.change();
  await new Promise(resolve=>setImmediate(resolve));
  assert.deepEqual(JSON.parse(metadata()),{event_key:row(2,"failed").event_key,finished_at:ts,filter:"failed",after:null});
  assert.equal(f.calls.length,3);assert.ok(f.calls.every(x=>x.opts.method===undefined));
  f.feed.close();assert.equal(f.get("notificationItems").children.length,0);
});
test("unavailable/malformed response is truthful, no stale rows or automatic retry",async()=>{
  for(const bad of [{...page([]),available:false,migration_required:true,schema_version:0},page([{...row(),text:"private"}])]){
    const f=fixture(()=>bad);await f.feed.open();
    assert.equal(f.get("notificationItems").children.length,0); assert.equal(f.calls.length,1);
    assert.ok(/недоступны|копия v3/.test(f.get("notificationStatus").textContent));
    assert.equal(f.get("notificationPagination").hidden,true);
  }
  const f=fixture();await f.feed.open();f.setCan(false);await f.feed.load(null);
  assert.equal(f.calls.length,1);
});
test("abort and detached responses cannot repopulate closed or hidden feed",async()=>{
  let resolve;
  const f=fixture(()=>new Promise(r=>resolve=r));
  const p=f.feed.open();assert.ok(f.feed.busy);const signal=f.calls[0].opts.signal;
  f.setActive(false);f.feed.close();assert.ok(signal.aborted);
  resolve(page());await p;
  assert.equal(f.get("notificationItems").children.length,0);
  assert.equal(f.get("notificationPanel").hidden,true);
  assert.equal(f.get("notificationStatus").textContent,"");
  assert.equal(f.calls.length,1);
});
