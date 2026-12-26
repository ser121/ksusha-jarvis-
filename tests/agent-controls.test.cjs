const test=require("node:test");
const assert=require("node:assert/strict");
const ui=require("../app/agent-controls.js");

const id=n=>"00000000-0000-0000-0000-"+String(n).padStart(12,"0");
const target=id(99),pred=id(1),due="2026-12-25T13:00:00.123456+00:00";
const caps3={control_enabled:true,control_migration_required:false,dependency_enabled:true,dependency_migration_required:false};
const caps2={...caps3,dependency_enabled:false,dependency_migration_required:true};
const caps0={...caps2,control_enabled:false,control_migration_required:true};
const m3=()=>({id:target,tool:"clock.now",due_at:due,status:"queued",priority:0,paused:false,control_revision:0,dependencies:[],dependency_state:"ready"});
const m2=()=>{const {dependencies,dependency_state,...rest}=m3();return rest;};
const candidate=n=>({id:id(n),tool:"memory.search_count",status:"queued",due_at:due});
const page=(meta,after=null,items=[candidate(1)],next_after=null)=>({task_id:meta.id,control_revision:meta.control_revision,after,items,next_after});

test("capabilities and exact metadata reject malformed, leaked or wrong-scope states",()=>{
  for(const caps of [caps0,caps2,caps3])assert.equal(ui.validateCapabilities(caps),caps);
  for(const bad of [{...caps0,dependency_enabled:true,dependency_migration_required:false},{...caps3,control_enabled:1},{...caps3,x:1},{...caps3,dependency_migration_required:true}])assert.throws(()=>ui.validateCapabilities(bad));
  const m=m3();assert.equal(ui.validateMeta(m,target,"clock.now",true),m);
  assert.equal(ui.validateMeta(m2(),target,"clock.now",false).id,target);
  for(const bad of [{...m,id:pred},{...m,tool:"memory.search_count"},{...m,arguments:{private:"x"}},{...m,due_at:"2026-02-31T13:00:00.123456+00:00"},
    {...m,status:"other"},{...m,priority:true},{...m,paused:1},{...m,status:"running",paused:true},{...m,control_revision:2147483648},
    {...m,dependencies:[{id:target,status:"queued"}],dependency_state:"waiting"},
    {...m,dependencies:[{id:pred,status:"queued"},{id:pred,status:"queued"}],dependency_state:"waiting"},
    {...m,dependencies:[{id:pred,status:"failed"}],dependency_state:"ready"},
    {...m,dependencies:[{id:pred,status:"queued",result:"private"}],dependency_state:"waiting"},
    {...m,dependencies:Array.from({length:9},(_,i)=>({id:id(i+1),status:"queued"})),dependency_state:"waiting"}])
    assert.throws(()=>ui.validateMeta(bad,target,"clock.now",true));
  assert.throws(()=>ui.validateMeta(m,target,"clock.now",false));
  assert.throws(()=>ui.validateMeta(m2(),target,"clock.now",true));
});
test("candidate page is bounded, sorted, exact target revision and cursor",()=>{
  const m={...m3(),paused:true};
  const items=Array.from({length:20},(_,i)=>candidate(i+1));
  assert.equal(ui.validatePage(page(m,null,items,id(20)),m,null).items.length,20);
  assert.equal(ui.validatePage(page(m,id(20),[candidate(21)]),m,id(20)).items.length,1);
  for(const bad of [{...page(m),task_id:pred},{...page(m),control_revision:1},{...page(m),after:pred},
    page(m,null,[candidate(2),candidate(1)]),page(m,null,[candidate(1),candidate(1)]),
    page(m,null,[{...candidate(1),id:target}]),page(m,null,[{...candidate(1),tool:"reminder.local"}]),
    page(m,null,[{...candidate(1),arguments:{}}]),page(m,null,[candidate(1)],pred),
    page(m,null,Array.from({length:21},(_,i)=>candidate(i+1)),id(21)),
    page(m,null,items,id(19))])assert.throws(()=>ui.validatePage(bad,m,null));
  assert.throws(()=>ui.validatePage(page(m,id(2),[candidate(1)]),m,id(2)));
  assert.throws(()=>ui.validatePage(page(m),{...m,paused:false},null));
});
test("mutation receipt must attest exact target next revision, control or complete dependency set",()=>{
  const before={...m3(),paused:true,control_revision:1,dependencies:[{id:pred,status:"queued"}],dependency_state:"waiting"};
  const control={kind:"control",priority:2,paused:false};
  const result={...before,control_revision:2,priority:2,paused:false,dependencies:[{id:pred,status:"succeeded"}],dependency_state:"ready"};
  assert.equal(ui.validateResult(before,control,result,true),result);
  for(const bad of [{...result,id:pred},{...result,control_revision:1},{...result,priority:0},{...result,paused:true},
    {...result,dependencies:[],dependency_state:"ready"},{...result,due_at:"2026-12-25T14:00:00.123456+00:00"},
    {...result,status:"succeeded"},{...result,result:{private:1}}])assert.throws(()=>ui.validateResult(before,control,bad,true));
  const change={kind:"dependencies",ids:[id(2)]};
  const next={...before,control_revision:2,dependencies:[{id:id(2),status:"queued"}],dependency_state:"waiting"};
  assert.equal(ui.validateResult(before,change,next,true),next);
  assert.throws(()=>ui.validateResult(before,change,{...next,paused:false},true));
  assert.throws(()=>ui.validateResult(before,change,{...next,dependencies:[],dependency_state:"ready"},true));
  assert.throws(()=>ui.validateResult(before,change,{...next,priority:2},true));
});

class Element{
  constructor(){this.handlers={};this.children=[];this.hidden=true;this.disabled=false;this.value="";this.textContent="";}
  addEventListener(name,fn){this.handlers[name]=fn;}
  append(...x){this.children.push(...x);}
  replaceChildren(...x){this.children=x;}
  scrollIntoView(){}
  click(){if(!this.disabled)this.handlers.click?.();}
}
function fixture({cap=caps3,meta=m3(),override=null}={}){
  const elements=new Map(),posts=[],calls=[],locks=[],closes=[];
  let active=true;
  const get=key=>{if(!elements.has(key))elements.set(key,new Element());return elements.get(key);};
  const api=async(path,opts,bytes)=>{
    calls.push({path,opts,bytes});if(opts.method==="POST")posts.push({path,body:JSON.parse(opts.body)});
    if(override){const r=override(path,opts,meta);if(r!==undefined)return await r;}
    if(path.endsWith("capabilities"))return structuredClone(cap);
    if(path.includes("dependency-candidates")){
      if(path.includes("?after="))return page(meta,id(20),[candidate(21)]);
      return page(meta,null,Array.from({length:20},(_,i)=>candidate(i+1)),id(20));
    }
    if(opts.method==="POST"){
      const body=JSON.parse(opts.body);
      if(path.endsWith("/control"))meta={...meta,priority:body.priority,paused:body.paused,control_revision:meta.control_revision+1};
      else meta={...meta,dependencies:body.predecessor_ids.map(id=>({id,status:"queued"})),dependency_state:body.predecessor_ids.length?"waiting":"ready",control_revision:meta.control_revision+1};
      return structuredClone(meta);
    }
    return structuredClone(meta);
  };
  const panel=new ui.TaskControlPanel({get,element:()=>new Element(),api,active:()=>active,onLock:x=>locks.push(x),onClose:()=>closes.push(true)});
  return {panel,get,calls,posts,locks,closes,selection:{id:target,tool:"clock.now",epoch:7},setActive:x=>active=x};
}

test("v0 only checks capability, v2 controls only, no implicit POST or runner",async()=>{
  const old=fixture({cap:caps0,meta:m2()});
  await old.panel.open(old.selection);
  assert.equal(old.calls.length,1);assert.match(old.get("taskControlStatus").textContent,/миграция v2/);
  assert.equal(old.get("taskControlFields").hidden,true);
  old.panel.preparePause();await old.panel.confirm();assert.equal(old.posts.length,0);
  const v2=fixture({cap:caps2,meta:m2()});await v2.panel.open(v2.selection);
  assert.equal(v2.get("taskDependencyFields").hidden,true);assert.equal(v2.get("taskDependencyUnavailable").hidden,false);
  v2.get("taskPriority").value="2";v2.panel.preparePriority();assert.equal(v2.posts.length,0);
  await v2.panel.confirm();assert.deepEqual(v2.posts,[{path:"/agent/tasks/"+target+"/control",body:{priority:2,paused:false,expected_revision:0,confirm:true}}]);
  assert.match(v2.get("taskControlStatus").textContent,/подтверждено/);
  await v2.panel.loadPage(null);assert.equal(v2.calls.length,3);
  assert.ok(v2.calls.every(c=>c.opts.redirect==="error"&&c.opts.signal instanceof AbortSignal));
});
test("three independently confirmed actions, dependency picker max8/keyset preservation and exact resume",async()=>{
  const f=fixture();await f.panel.open(f.selection);
  f.panel.preparePause();assert.equal(f.posts.length,0);
  assert.equal(f.get("taskControlConfirmPanel").hidden,false);
  f.get("taskControlCancel").click();assert.equal(f.posts.length,0);
  f.panel.preparePause();await f.panel.confirm();
  assert.equal(f.panel.meta.paused,true);assert.equal(f.panel.meta.control_revision,1);
  await f.panel.loadPage(null);
  for(let i=0;i<8;i++)f.get("taskCandidateList").children[i].children[2].click();
  assert.equal(f.panel.chosen.size,8);assert.equal(f.get("taskCandidateList").children[8].children[2].disabled,true);
  assert.match(f.get("taskSelectedHeading").textContent,/не сохранён/);
  assert.equal(f.get("taskPausePrepare").disabled,true);assert.equal(f.get("taskPriorityPrepare").disabled,true);
  f.panel.preparePause();await f.panel.confirm();assert.equal(f.posts.length,1);
  await f.panel.loadPage(id(20));assert.equal(f.panel.chosen.size,8);
  assert.equal(f.get("taskCandidateList").children[0].children[2].disabled,true);
  f.get("taskSelectedDeps").children[0].children[2].click();
  f.get("taskCandidateList").children[0].children[2].click();
  assert.equal(f.panel.chosen.size,8);assert.ok(f.panel.chosen.has(id(21)));
  f.panel.prepareDependencies();assert.equal(f.posts.length,1);assert.match(f.get("taskControlConfirmText").textContent,/Возобновление отдельно/);
  await f.panel.confirm();assert.equal(f.panel.meta.paused,true);assert.equal(f.panel.meta.control_revision,2);
  assert.equal(f.panel.meta.dependency_state,"waiting");
  assert.deepEqual(f.posts[1].body,{predecessor_ids:[2,3,4,5,6,7,8,21].map(id),expected_revision:1,confirm:true});
  f.panel.preparePause();assert.equal(f.posts.length,2);
  await f.panel.confirm();assert.equal(f.panel.meta.paused,false);
  assert.deepEqual(f.posts[2].body,{priority:0,paused:false,expected_revision:2,confirm:true});
  assert.equal(f.panel.meta.dependency_state,"waiting");
  assert.ok(f.calls.every(c=>!c.path.endsWith("run-one")));
  f.get("taskControlClose").click();assert.equal(f.panel.opened,false);assert.equal(f.closes.length,1);
  assert.equal(f.get("taskControlTitle").textContent,"");assert.equal(f.get("taskCandidateList").children.length,0);
  assert.equal(f.get("taskSelectedDeps").children.length,0);assert.equal(f.panel.meta,null);
});
test("wrong candidate revision, wrong response and ambiguous POST force deliberate refresh",async()=>{
  const wrongPage=fixture({meta:{...m3(),paused:true},override:(path,opts,meta)=>path.includes("dependency-candidates")?{...page(meta),control_revision:123}:undefined});
  await wrongPage.panel.open(wrongPage.selection);await wrongPage.panel.loadPage(null);
  assert.equal(wrongPage.panel.stale,true);assert.equal(wrongPage.panel.meta,null);
  wrongPage.panel.prepareDependencies();await wrongPage.panel.confirm();assert.equal(wrongPage.posts.length,0);
  const mismatch=fixture({override:(path,opts,meta)=>opts.method==="POST"?{...meta,control_revision:0,paused:true}:undefined});
  await mismatch.panel.open(mismatch.selection);mismatch.panel.preparePause();await mismatch.panel.confirm();
  assert.equal(mismatch.panel.stale,true);assert.match(mismatch.get("taskControlStatus").textContent,/могло примениться/);
  mismatch.panel.preparePause();await mismatch.panel.confirm();assert.equal(mismatch.posts.length,1);
  await mismatch.panel.load();assert.equal(mismatch.panel.stale,false);assert.equal(mismatch.panel.meta.control_revision,0);
  const failure=fixture({override:(path,opts)=>opts.method==="POST"?Promise.reject(new Error("network")):undefined});
  await failure.panel.open(failure.selection);failure.panel.preparePause();await failure.panel.confirm();
  assert.equal(failure.panel.stale,true);assert.equal(failure.posts.length,1);
});
test("nav/hidden/session close aborts requests, erases draft and cannot apply late response",async()=>{
  let resolve;
  const f=fixture({meta:{...m3(),paused:true},override:(path,opts,meta)=>path.includes("dependency-candidates")?new Promise(r=>resolve=()=>r(page(meta))):undefined});
  await f.panel.open(f.selection);
  const pending=f.panel.loadPage(null),signal=f.calls.at(-1).opts.signal;
  f.setActive(false);f.panel.close();assert.equal(signal.aborted,true);
  resolve();await pending;
  assert.equal(f.panel.opened,false);assert.equal(f.panel.meta,null);assert.equal(f.get("taskCandidateList").children.length,0);
  assert.equal(f.get("taskControlPanel").hidden,true);assert.equal(f.posts.length,0);
  let done;
  const g=fixture({override:(path,opts,meta)=>opts.method==="POST"?new Promise(r=>done=()=>r({...meta,paused:true,control_revision:1})):undefined});
  await g.panel.open(g.selection);g.panel.preparePause();const mutation=g.panel.confirm();
  g.panel.close();assert.equal(g.calls.at(-1).opts.signal.aborted,true);done();await mutation;
  assert.equal(g.panel.meta,null);assert.equal(g.get("taskControlStatus").textContent,"");assert.equal(g.posts.length,1);
});

test("explicit reset clears unconfirmed dependencies and unlocks independent resume",async()=>{
  const f=fixture({meta:{...m3(),paused:true}});await f.panel.open(f.selection);await f.panel.loadPage(null);
  f.get("taskCandidateList").children[0].children[2].click();
  assert.equal(f.get("taskPausePrepare").disabled,true);
  f.get("taskDependencyReset").click();
  assert.equal(f.panel.chosen.size,0);assert.equal(f.get("taskPausePrepare").disabled,false);
  assert.equal(f.posts.length,0);f.panel.preparePause();await f.panel.confirm();
  assert.equal(f.posts[0].body.paused,false);
});
