const test=require("node:test");
const assert=require("node:assert/strict");
const u=require("../app/plan-runtime-ui.js");
const ID="05afed1b-83e4-4ba2-a034-53085415b17a",HASH="a".repeat(64),T1="8c5a37bd-3fce-4a65-a808-65128502ec02",T2="8c5a37bd-3fce-4a65-a808-65128502ec03",TIME="2027-01-15T07:10:00.000000+00:00";
function cap(mode="confirmed",available=true){return {mode,enabled:["observe","confirmed"].includes(mode),available,schema_version:available?5:null,execution_enabled:available&&mode==="confirmed",memory_count_available:false,max_run_ticks:available&&mode==="confirmed"?1:0};}
function state(active=false){return {plan_id:ID,activated_at:active?TIME:null,steps:[{step_id:"a",task_id:T1,status:active?"queued":"not_activated",started_at:null,finished_at:null},{step_id:"b",task_id:T2,status:active?"queued":"not_activated",started_at:null,finished_at:null}]};}
test("strict capability/identity/state: default off and observe cannot claim enabled execution",()=>{
 assert.equal(u.capability(cap("disabled",false)).enabled,false);assert.equal(u.capability(cap("observe")).execution_enabled,false);
 assert.throws(()=>u.capability({...cap("observe"),execution_enabled:true}));assert.throws(()=>u.capability({...cap("confirmed"),schema_version:4}));
 assert.deepEqual(u.identity(ID,HASH),{plan_id:ID,intent_sha256:HASH});assert.equal(u.identity(ID,"A".repeat(64)),null);
 assert.equal(u.state(state(),ID).steps.length,2);assert.equal(u.state(state(true),ID).activated_at,TIME);
 assert.throws(()=>u.state({...state(),steps:[...state().steps,state().steps[0]]},ID));
 assert.throws(()=>u.state({...state(),steps:state().steps.map(x=>({...x,result:"private"}))},ID));
 assert.throws(()=>u.state({...state(true),steps:state(true).steps.map(x=>({...x,status:"running",started_at:"2027-02-31T07:10:00.000000+00:00"}))},ID));
 assert.throws(()=>u.state({...state(true),steps:state(true).steps.map(x=>({...x,status:"succeeded",started_at:TIME,finished_at:"2027-01-15T07:09:00.000000+00:00"}))},ID));
});
test("mutation responses exact and bound to previous queued tasks; at most one event",()=>{
 assert.equal(u.activation({status:"activated",plan_id:ID,activated_at:TIME},ID).status,"activated");
 assert.throws(()=>u.activation({status:"activated",plan_id:ID,activated_at:TIME,args:{}},ID));
 const result={plan_id:ID,events:[{task_id:T1,status:"succeeded"}],executed:1,execution_bounded:true};
 assert.equal(u.execution(result,ID,state(true)).executed,1);
 assert.throws(()=>u.execution({...result,executed:2},ID,state(true)));
 assert.throws(()=>u.execution({...result,events:[{task_id:ID,status:"succeeded"}]},ID,state(true)));
 assert.throws(()=>u.execution(result,ID,state()));
});
class El{constructor(){this.handlers={};this.children=[];this.value="";this.disabled=false;this.hidden=true;this.textContent="";}addEventListener(k,f){this.handlers[k]=f;}append(...x){this.children.push(...x);}replaceChildren(...x){this.children=x;}setAttribute(k,v){this[k]=v;}}
function panel(){
 const els=new Map(),calls=[];let release,timer,active=true;
 const get=id=>{if(!els.has(id))els.set(id,new El());return els.get(id);};
 const p=new u.RuntimePanel({get,element:()=>new El(),api:(path,opt,max)=>{calls.push({path,opt,max});return new Promise(r=>release=r)},active:()=>active,setTimer:f=>{timer=f;return 5},clearTimer:()=>{}});
 return {p,get,calls,release:r=>release(r),tick:()=>timer(),inactive:()=>active=false,enter:()=>{get("runtimePlanId").value=ID;get("runtimeDigest").value=HASH;get("runtimeDigest").handlers.input();}};
}
async function request(f,a,data){const pending=f.p.request(a);f.release(data);await pending;}
test("manual capability/status, separate confirmation each mutation, no automatic fetch or retry",async()=>{
 const f=panel();f.p.open();f.enter();assert.equal(f.calls.length,0);
 await request(f,"capabilities",cap());assert.equal(f.calls.length,1);assert.equal(f.get("runtimeStatus").disabled,false);
 await request(f,"status",state());assert.equal(f.calls.length,2);assert.equal(f.get("runtimeActivate").disabled,false);assert.equal(f.get("runtimeRunOne").disabled,true);
 f.p.prepare("activate");assert.equal(f.calls.length,2);
 const a=f.p.confirm();assert.deepEqual(JSON.parse(f.calls[2].opt.body),{plan_id:ID,intent_sha256:HASH,confirm_activation:true});
 f.release({status:"activated",plan_id:ID,activated_at:TIME});await a;
 assert.equal(f.calls.length,3);assert.equal(f.get("runtimeRunOne").disabled,true);assert.equal(f.get("runtimeActivate").disabled,true);
 await request(f,"status",state(true));f.p.prepare("run-one");assert.equal(f.calls.length,4);
 const r=f.p.confirm();assert.deepEqual(JSON.parse(f.calls[4].opt.body),{plan_id:ID,intent_sha256:HASH,confirm_run_one:true});
 f.release({plan_id:ID,events:[{task_id:T1,status:"succeeded"}],executed:1,execution_bounded:true});await r;
 assert.equal(f.calls.length,5);assert.equal(f.get("runtimeRunOne").disabled,true);
 await f.p.confirm();assert.equal(f.calls.length,5);
});
test("disabled/observe, edits cancel stale response and mutation timeout requires explicit re-inspection",async()=>{
 const f=panel();f.p.open();f.enter();await request(f,"capabilities",cap("disabled",false));assert.equal(f.get("runtimeStatus").disabled,true);assert.equal(f.get("runtimeActivate").disabled,true);
 await request(f,"capabilities",cap("observe"));await request(f,"status",state());assert.equal(f.get("runtimeActivate").disabled,true);
 await request(f,"capabilities",cap());const old=f.p.request("status");f.get("runtimeDigest").value="b".repeat(64);f.get("runtimeDigest").handlers.input();assert.equal(f.calls.at(-1).opt.signal.aborted,true);f.release(state());await old;assert.equal(f.p.observed,null);
 f.enter();await request(f,"status",state());f.p.prepare("activate");const a=f.p.confirm();f.tick();assert.equal(f.calls.at(-1).opt.signal.aborted,true);assert.equal(f.p.cap,null);assert.match(f.get("runtimeMessage").textContent,/мог выполниться/);
 f.release({status:"activated",plan_id:ID,activated_at:TIME});await a;assert.equal(f.get("runtimeActivate").disabled,true);assert.equal(f.get("runtimeActionResult").textContent,"");
 f.inactive();f.p.close();assert.equal(f.get("runtimePlanId").value,"");assert.equal(f.get("runtimeDigest").value,"");assert.equal(f.get("runtimeState").children.length,0);
});
test("running observed claim disables any run despite another queued row",async()=>{
 const f=panel();f.p.open();f.enter();await request(f,"capabilities",cap());
 const s=state(true);s.steps[0]={...s.steps[0],status:"running",started_at:TIME};
 await request(f,"status",s);assert.equal(f.get("runtimeRunOne").disabled,true);assert.match(f.get("runtimeMessage").textContent,/незавершённый захват/);
});
function report(){
 const T3="8c5a37bd-3fce-4a65-a808-65128502ec04",later="2027-01-15T07:25:00.000000+00:00";
 return {plan_id:ID,activated_at:TIME,counts:{tool_succeeded:1,tool_failed:1,interruption_resolved:1},
  events:[{event_id:T1+":tool_succeeded",step_id:"a",task_id:T1,status:"succeeded",outcome:"tool_succeeded",started_at:TIME,finished_at:TIME,tool_attempt_finished:true},
          {event_id:T2+":tool_failed",step_id:"b",task_id:T2,status:"failed",outcome:"tool_failed",started_at:TIME,finished_at:TIME,tool_attempt_finished:true},
          {event_id:T3+":interruption_resolved",step_id:"c",task_id:T3,status:"failed",outcome:"interruption_resolved",started_at:TIME,finished_at:later,tool_attempt_finished:false}]};
}
test("strict terminal report schema: fixed outcomes, stable event IDs, counts, time order and resolved interruption",()=>{
 const good=report();assert.deepEqual(u.terminalReport(good,ID),good);
 const empty={plan_id:ID,activated_at:null,counts:{tool_succeeded:0,tool_failed:0,interruption_resolved:0},events:[]};assert.deepEqual(u.terminalReport(empty,ID),empty);
 for(const mutate of [
  x=>x.events[2].tool_attempt_finished=true,x=>x.events[0].event_id="wrong",x=>x.events[0].status="failed",x=>x.events[1].outcome="raw-error",
  x=>x.events.reverse(),x=>x.events[0].finished_at="2027-01-15T07:09:00.000000+00:00",x=>x.events[1].started_at="0000-01-01T00:00:00.000000+00:00",
  x=>x.events[1].step_id="a",x=>x.events[1].task_id=T1,x=>x.events[0].result="secret",x=>x.counts.tool_succeeded=2,x=>x.counts.extra=1,x=>x.activated_at=null,
  x=>x.plan_id=T1,x=>x.events=Array(9).fill(x.events[0])
 ]){const copy=structuredClone(good);mutate(copy);assert.throws(()=>u.terminalReport(copy,ID));}
});
test("report is explicit read-only owner request in observe/confirmed, stable replacement and no automatic execution",async()=>{
 const f=panel();f.p.open();f.enter();assert.equal(f.get("runtimeReport").disabled,true);
 await request(f,"capabilities",cap("disabled",false));assert.equal(f.get("runtimeReport").disabled,true);
 await request(f,"capabilities",cap("observe"));assert.equal(f.get("runtimeReport").disabled,false);
 const first=f.p.request("report");assert.deepEqual(JSON.parse(f.calls.at(-1).opt.body),{plan_id:ID,intent_sha256:HASH});assert.equal(f.calls.at(-1).path,"/agent/plan-runtime/report");assert.equal(f.calls.at(-1).max,16*1024);
 f.release(report());await first;
 assert.equal(f.get("runtimeReportPanel").hidden,false);assert.equal(f.get("runtimeReportEvents").children.length,3);
 assert.match(f.get("runtimeReportEvents").children[2].children[1].textContent,/Разрешение UTC.*\nЗавершение инструмента не подтверждено/);
 const n=f.calls.length;await request(f,"report",report());assert.equal(f.calls.length,n+1);assert.equal(f.get("runtimeReportEvents").children.length,3);
 assert.equal(f.get("runtimeRunOne").disabled,true);assert.equal(f.get("runtimeActivate").disabled,true);
 f.get("runtimeDigest").value="b".repeat(64);f.get("runtimeDigest").handlers.input();assert.equal(f.get("runtimeReportPanel").hidden,true);
});
test("report does not reuse mutation confirmation; edit, timeout and hidden scope discard stale results",async()=>{
 const f=panel();f.p.open();f.enter();await request(f,"capabilities",cap());await request(f,"status",state());
 f.p.prepare("activate");const a=f.p.request("report");assert.equal(f.get("runtimeConfirmPanel").hidden,true);assert.equal(f.get("runtimeActivate").disabled,true);
 f.tick();assert.equal(f.calls.at(-1).opt.signal.aborted,true);f.release(report());await a;assert.equal(f.get("runtimeReportPanel").hidden,true);
 const next=f.p.request("report");f.get("runtimeDigest").value="b".repeat(64);f.get("runtimeDigest").handlers.input();
 assert.equal(f.calls.at(-1).opt.signal.aborted,true);f.release(report());await next;assert.equal(f.get("runtimeReportPanel").hidden,true);
 f.enter();const third=f.p.request("report");f.inactive();f.p.close();f.release(report());await third;assert.equal(f.get("runtimeDigest").value,"");assert.equal(f.get("runtimeReportEvents").children.length,0);
});
