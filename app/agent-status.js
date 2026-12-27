/* Read-only AGENT observations. Exact metadata, no worker commands. */
(function(root){
  "use strict";
  const PAGE_SIZE=20,MAX_PAGE_BYTES=16*1024,MAX_STATUS_BYTES=4096,MAX_LEGACY_BYTES=512*1024;
  const STATUSES=["queued","running","succeeded","failed","cancelled"];
  const FILTER_LABELS={all:"Все",queued:"В очереди",running:"Выполняются",succeeded:"Успешные",failed:"Ошибки",cancelled:"Отменённые",
    paused:"На паузе",blocked:"Заблокированы",waiting:"Ждут зависимости",due:"Срок наступил",eligible:"Готовы к захвату"};
  const FILTERS=Object.keys(FILTER_LABELS);
  const TOOLS=["clock.now","memory.search_count","reminder.local"];
  const DEP_STATES=["ready","waiting","blocked"];
  const WORKER_STATES=["running","stopped","error"];
  const OUTCOMES=["none","idle","succeeded","failed","queue_error"];
  const OBSERVATION_LABELS={not_started:"Нет записи о запуске",running_reported:"Сообщено о работе",stale:"Устаревший heartbeat",stopped_reported:"Сообщено об остановке",error_reported:"Сообщено об ошибке",unavailable:"Нужна схема v3"};
  const OUTCOME_LABELS={none:"ещё нет",idle:"нет готовых задач",succeeded:"успех",failed:"ошибка задачи",queue_error:"ошибка очереди"};
  const own=(x,k)=>Object.hasOwn(x,k);
  const exact=(x,keys)=>x&&typeof x==="object"&&!Array.isArray(x)&&Object.keys(x).length===keys.length&&keys.every(k=>own(x,k));
  const uuid=x=>typeof x==="string"&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(x);
  const count=x=>Number.isSafeInteger(x)&&x>=0;
  const version=x=>[0,2,3].includes(x);
  const revision=x=>count(x)&&x<=2147483647;
  const stamp=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}\+00:00$/.test(x)&&
    !x.startsWith("0000")&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,23)===x.slice(0,23);
  const micros=x=>BigInt(Date.parse(x))*1000n+BigInt(x.slice(23,26));
  const fail=()=>{throw new Error("Некорректное наблюдение AGENT.");};
  const availability=x=>version(x.schema_version)&&typeof x.available==="boolean"&&typeof x.migration_required==="boolean"&&
    x.available===(x.schema_version===3)&&x.migration_required===!x.available;
  const cursor=(scope,x)=>x===null||(typeof x==="string"&&x.startsWith(scope+":")&&uuid(x.slice(scope.length+1)));
  function validateObservation(x){
    if(!exact(x,["available","migration_required","schema_version","observation","observed_at","heartbeat"])||
       !availability(x)||!stamp(x.observed_at)||!own(OBSERVATION_LABELS,x.observation))fail();
    if(!x.available){
      if(x.observation!=="unavailable"||x.heartbeat!==null)fail();
      return x;
    }
    if(x.heartbeat===null){
      if(x.observation!=="not_started")fail();
      return x;
    }
    const h=x.heartbeat;
    if(!exact(h,["format_version","worker_id","state","previous_state","started_at","heartbeat_at","last_outcome","ticks","succeeded","failed","idle"])||
       h.format_version!==1||!uuid(h.worker_id)||!WORKER_STATES.includes(h.state)||![...WORKER_STATES,"none"].includes(h.previous_state)||
       !stamp(h.started_at)||!stamp(h.heartbeat_at)||!OUTCOMES.includes(h.last_outcome)||
       !["ticks","succeeded","failed","idle"].every(k=>count(h[k]))||
       BigInt(h.ticks)!==BigInt(h.succeeded)+BigInt(h.failed)+BigInt(h.idle)||
       (h.state==="error")!==(h.last_outcome==="queue_error")||
       (h.last_outcome==="none"&&h.ticks!==0)||
       (["idle","succeeded","failed"].includes(h.last_outcome)&&!h[h.last_outcome]))fail();
    const age=micros(x.observed_at)-micros(h.heartbeat_at);
    const expected=h.state==="running"?(age>=0n&&age<=180000000n?"running_reported":"stale"):h.state+"_reported";
    if(x.observation!==expected)fail();
    return x;
  }
  function matchesFilter(row,scope){
    if(scope==="all")return true;
    if(STATUSES.includes(scope))return row.status===scope;
    if(row.status!=="queued")return false;
    if(scope==="paused")return row.paused;
    if(scope==="due")return row.is_due;
    if(scope==="eligible")return row.is_due&&!row.paused&&row.dependency_state==="ready";
    return row.dependency_state===scope;
  }
  function validRow(row,observed){
    return exact(row,["id","tool","status","due_at","priority","paused","control_revision","dependency_state","is_due"])&&
      uuid(row.id)&&TOOLS.includes(row.tool)&&STATUSES.includes(row.status)&&stamp(row.due_at)&&
      Number.isInteger(row.priority)&&row.priority>=0&&row.priority<=2&&typeof row.paused==="boolean"&&revision(row.control_revision)&&
      (!row.paused||row.status==="queued")&&
      (row.tool!=="reminder.local"||row.priority===0&&!row.paused&&row.dependency_state==="ready")&&
      DEP_STATES.includes(row.dependency_state)&&(!["running","succeeded"].includes(row.status)||row.dependency_state==="ready")&&
      typeof row.is_due==="boolean"&&row.is_due===(row.status==="queued"&&row.due_at<=observed);
  }
  function validateQueuePage(x,scope,after){
    if(!FILTERS.includes(scope)||!cursor(scope,after)||
       !exact(x,["available","migration_required","schema_version","filter","after","next_after","items","totals","observed_at"])||
       !availability(x)||x.filter!==scope||x.after!==after||!cursor(scope,x.next_after)||!stamp(x.observed_at)||
       !Array.isArray(x.items)||x.items.length>PAGE_SIZE)fail();
    if(!x.available){
      if(x.items.length||x.totals!==null||x.next_after!==null)fail();
      return x;
    }
    const t=x.totals;
    if(!exact(t,FILTERS)||!FILTERS.every(k=>count(t[k]))||
       BigInt(t.all)!==STATUSES.reduce((sum,k)=>sum+BigInt(t[k]),0n)||
       ["paused","waiting","blocked","due","eligible"].some(k=>t[k]>t.queued)||
       BigInt(t.waiting)+BigInt(t.blocked)>BigInt(t.queued)||t.eligible>t.due||t.eligible>t.queued-t.paused||
       t.eligible>t.queued-t.waiting-t.blocked||t[scope]<x.items.length)fail();
    let last=after===null?"":after.slice(scope.length+1);
    for(const row of x.items){
      if(!validRow(row,x.observed_at)||row.id<=last||!matchesFilter(row,scope))fail();
      last=row.id;
    }
    if(FILTERS.some(key=>x.items.filter(row=>matchesFilter(row,key)).length>t[key]))fail();
    if(x.next_after!==null&&(x.items.length!==PAGE_SIZE||x.next_after!==scope+":"+last||t[scope]<=PAGE_SIZE))fail();
    if(after===null&&(x.items.length!==Math.min(t[scope],PAGE_SIZE)||Boolean(x.next_after)!==(t[scope]>PAGE_SIZE)))fail();
    return x;
  }
  // Old server endpoint contains payloads; invoke only after explicit owner
  // choice on positively identified v0/v2, then discard payload fields.
  function projectLegacy(x,schema){
    if(![0,2].includes(schema)||!Array.isArray(x)||x.length>50)fail();
    const seen=new Set();
    return x.map(row=>{
      if(!row||typeof row!=="object"||Array.isArray(row)||!uuid(row.id)||seen.has(row.id)||!TOOLS.includes(row.tool)||
         !STATUSES.includes(row.status)||!stamp(row.due_at)||own(row,"dependencies")||own(row,"dependency_state"))fail();
      seen.add(row.id);
      if(schema===2&&(!Number.isInteger(row.priority)||row.priority<0||row.priority>2||
          typeof row.paused!=="boolean"||!revision(row.control_revision)||row.paused&&row.status!=="queued"||
          row.tool==="reminder.local"&&(row.priority!==0||row.paused)))fail();
      if(schema===0&&["priority","paused","control_revision"].some(k=>own(row,k)))fail();
      return {id:row.id,tool:row.tool,status:row.status,due_at:row.due_at,
        ...(schema===2?{priority:row.priority,paused:row.paused,control_revision:row.control_revision}:{})};
    });
  }
  const api={FILTERS,FILTER_LABELS,OBSERVATION_LABELS,OUTCOME_LABELS,MAX_PAGE_BYTES,MAX_STATUS_BYTES,MAX_LEGACY_BYTES,
    validateObservation,validateQueuePage,projectLegacy};
  if(typeof module!=="undefined"&&module.exports)module.exports=api;
  else root.K01AgentStatus=api;
})(globalThis);
