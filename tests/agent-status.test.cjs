const test=require("node:test");
const assert=require("node:assert/strict");
const ui=require("../app/agent-status.js");
const id=n=>"00000000-0000-0000-0000-"+String(n).padStart(12,"0");
const ts="2026-12-25T13:03:00.123456+00:00",earlier="2026-12-25T13:00:00.123456+00:00";
const obs=(heartbeat=null,observation="not_started",schema=3)=>({available:schema===3,migration_required:schema!==3,schema_version:schema,observation,observed_at:ts,heartbeat});
const heartbeat=(state="running")=>({format_version:1,worker_id:id(1),state,previous_state:"none",started_at:earlier,heartbeat_at:earlier,last_outcome:"idle",ticks:2,succeeded:1,failed:0,idle:1});
const totals=(n=1)=>({all:n,queued:n,running:0,succeeded:0,failed:0,cancelled:0,paused:0,blocked:0,waiting:0,due:n,eligible:n});
const row=(n=1)=>({id:id(n),tool:"clock.now",status:"queued",due_at:earlier,priority:0,paused:false,control_revision:0,dependency_state:"ready",is_due:true});
const page=(items=[row()],t=totals(items.length),scope="all",after=null,next=null)=>({available:true,migration_required:false,schema_version:3,filter:scope,after,next_after:next,items,totals:t,observed_at:ts});
test("worker reports exact observational states, including microsecond stale boundary",()=>{
  assert.equal(ui.validateObservation(obs()).observation,"not_started");
  assert.equal(ui.validateObservation(obs(null,"unavailable",0)).migration_required,true);
  assert.equal(ui.validateObservation(obs(heartbeat(),"running_reported")).observation,"running_reported");
  assert.equal(ui.validateObservation(obs({...heartbeat(),heartbeat_at:"2026-12-25T13:00:00.123455+00:00"},"stale")).observation,"stale");
  assert.equal(ui.validateObservation(obs({...heartbeat(),heartbeat_at:"2026-12-25T13:03:00.123457+00:00"},"stale")).observation,"stale");
  assert.equal(ui.validateObservation(obs(heartbeat("stopped"),"stopped_reported")).observation,"stopped_reported");
  assert.equal(ui.validateObservation(obs({...heartbeat("error"),last_outcome:"queue_error"},"error_reported")).observation,"error_reported");
});
test("worker status rejects mismatched availability, enum, timestamps, counters, hidden fields",()=>{
  for(const x of [{...obs(),schema_version:2},{...obs(),available:false},{...obs(),extra:"private"},{...obs(),observation:"stopped"},
    obs(null,"running_reported"),obs(heartbeat(),"stale"),obs(heartbeat("stopped"),"running_reported"),
    obs({...heartbeat(),heartbeat_at:"2026-02-31T13:00:00.000000+00:00"},"running_reported"),
    obs({...heartbeat(),ticks:3},"running_reported"),obs({...heartbeat(),idle:true},"running_reported"),
    obs({...heartbeat(),last_outcome:"none"},"running_reported"),obs({...heartbeat(),state:"error"},"error_reported"),
    obs({...heartbeat(),path:"private"},"running_reported"),obs({...heartbeat(),worker_id:"bad"},"running_reported"),
    obs(null,"not_started",2)])assert.throws(()=>ui.validateObservation(x));
});
test("queue validates exact scoped pages and unavailable legacy schema",()=>{
  const first=Array.from({length:20},(_,i)=>row(i+1));
  assert.equal(ui.validateQueuePage(page(first,totals(21),"all",null,"all:"+id(20)),"all",null).items.length,20);
  assert.equal(ui.validateQueuePage(page([row(21)],totals(21),"all","all:"+id(20)),"all","all:"+id(20)).items.length,1);
  const old={...page([],null),available:false,migration_required:true,schema_version:2};
  assert.equal(ui.validateQueuePage(old,"all",null).schema_version,2);
  assert.equal(ui.validateQueuePage(page([]),"all",null).totals.all,0);
  const paused={...row(),paused:true};
  assert.equal(ui.validateQueuePage(page([paused],{...totals(),paused:1,eligible:0},"paused"),"paused",null).items[0].paused,true);
});
test("queue fails closed on malformed scope, cursor, totals, rows, payload fields, order",()=>{
  const first=Array.from({length:20},(_,i)=>row(i+1));
  for(const x of [{...page(),schema_version:0},{...page(),filter:"due"},{...page(),after:"all:"+id(1)},
    {...page(),next_after:"all:"+id(1)},page(first,totals(21),"all",null,"queued:"+id(20)),
    page(first,totals(21),"all",null,"all:"+id(19)),page([row(1),row(1)]),page([row(2),row(1)]),
    page([{...row(),arguments:{private:"x"}}]),page([{...row(),result:{private:"x"}}]),page([{...row(),is_due:false}]),
    page([{...row(),priority:3}]),page([{...row(),tool:"shell"}]),page([{...row(),tool:"reminder.local",priority:1}]),
    page([{...row(),due_at:"2026-02-31T13:00:00.000000+00:00"}]),page([row()],{...totals(),all:2}),
    page([row()],{...totals(),eligible:2}),page([row()],{...totals(),paused:1,eligible:1}),
    page([row()],{...totals(),due:0,eligible:0},"all"),
    page([row()],{...totals(),all:Number.MAX_SAFE_INTEGER+1}),{...page(),secret:"x"}]){
    // A row says is_due while totals claim zero due; this too must be rejected.
    assert.throws(()=>ui.validateQueuePage(x,"all",null));
  }
  assert.throws(()=>ui.validateQueuePage(page([row()],totals(),"paused"),"paused",null));
  assert.throws(()=>ui.validateQueuePage(page([row()],totals(),"all","all:"+id(2)),"all","all:"+id(2)));
});
test("legacy projection is explicit version-bound and strips all private fields",()=>{
  const old={id:id(1),tool:"clock.now",status:"queued",due_at:earlier,arguments:{private:"secret"},result:{private:"secret"}};
  assert.deepEqual(ui.projectLegacy([old],0),[{id:id(1),tool:"clock.now",status:"queued",due_at:earlier}]);
  assert.deepEqual(ui.projectLegacy([{...old,priority:2,paused:true,control_revision:3}],2)[0],
    {id:id(1),tool:"clock.now",status:"queued",due_at:earlier,priority:2,paused:true,control_revision:3});
  for(const x of [[old,old],[{...old,id:"bad"}],[{...old,dependencies:[]}],Array.from({length:51},(_,i)=>({...old,id:id(i+1)}))])
    assert.throws(()=>ui.projectLegacy(x,0));
  assert.throws(()=>ui.projectLegacy([old],3));assert.throws(()=>ui.projectLegacy([old],2));
});
