/* Explicit owner-only staged v5 operations. Never auto-requests or auto-runs. */
(function(root){"use strict";
const BASE="/agent/plan-runtime/",MAX_RESPONSE=16*1024;
const exact=(obj,keys)=>obj&&typeof obj==="object"&&!Array.isArray(obj)&&Object.keys(obj).length===keys.length&&keys.every(k=>Object.hasOwn(obj,k));
const uuid=x=>typeof x==="string"&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(x);
const digest=x=>typeof x==="string"&&/^[0-9a-f]{64}$/.test(x);
const stepId=x=>typeof x==="string"&&/^[a-z][a-z0-9_-]{0,31}$/.test(x);
const validTime=x=>{
  if(typeof x!=="string"||x.startsWith("0000-")||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}\+00:00$/.test(x))return false;
  const stamp=x.slice(0,23)+"Z",n=Date.parse(stamp);return Number.isFinite(n)&&new Date(n).toISOString()===stamp;
};
const invalid=()=>{throw Error("Invalid staged runtime response");};
function capability(data){
  if(!exact(data,["mode","enabled","available","schema_version","execution_enabled","memory_count_available","max_run_ticks"])||
    !["disabled","invalid","observe","confirmed"].includes(data.mode)||
    data.enabled!==["observe","confirmed"].includes(data.mode)||typeof data.available!=="boolean"||(data.available&&!data.enabled)||
    data.schema_version!==(data.available?5:null)||data.execution_enabled!==(data.available&&data.mode==="confirmed")||
    typeof data.memory_count_available!=="boolean"||(data.memory_count_available&&!data.available)||data.max_run_ticks!==(data.execution_enabled?1:0))invalid();
  return data;
}
function identity(id,hash){return uuid(id)&&digest(hash)?{plan_id:id,intent_sha256:hash}:null;}
function state(data,id){
  if(!exact(data,["plan_id","activated_at","steps"])||data.plan_id!==id||
    !(data.activated_at===null||validTime(data.activated_at))||!Array.isArray(data.steps)||data.steps.length<1||data.steps.length>8)invalid();
  let prev="";const tasks=new Set();
  for(const s of data.steps){
    if(!exact(s,["step_id","task_id","status","started_at","finished_at"])||!stepId(s.step_id)||s.step_id<=prev||!uuid(s.task_id)||tasks.has(s.task_id))invalid();
    prev=s.step_id;tasks.add(s.task_id);
    if(data.activated_at===null){if(s.status!=="not_activated"||s.started_at!==null||s.finished_at!==null)invalid();}
    else if(s.status==="queued"){if(s.started_at!==null||s.finished_at!==null)invalid();}
    else if(s.status==="running"){if(!validTime(s.started_at)||s.started_at<data.activated_at||s.finished_at!==null)invalid();}
    else if(["succeeded","failed"].includes(s.status)){if(!validTime(s.started_at)||!validTime(s.finished_at)||s.started_at<data.activated_at||s.finished_at<s.started_at)invalid();}
    else invalid();
  }
  return data;
}
function activation(data,id){
  if(!exact(data,["status","plan_id","activated_at"])||data.plan_id!==id||
    !["activated","already_activated"].includes(data.status)||!validTime(data.activated_at))invalid();
  return data;
}
function execution(data,id,previous){
  if(!exact(data,["plan_id","events","executed","execution_bounded"])||data.plan_id!==id||
    ![0,1].includes(data.executed)||data.execution_bounded!==true||!Array.isArray(data.events)||data.events.length!==data.executed)invalid();
  for(const e of data.events)if(!exact(e,["task_id","status"])||!uuid(e.task_id)||!["succeeded","failed"].includes(e.status)||
    !previous.steps.some(s=>s.task_id===e.task_id&&s.status==="queued"))invalid();
  return data;
}
const OUTCOMES=["tool_succeeded","tool_failed","interruption_resolved"];
const reportNames={
  tool_succeeded:"Попытка инструмента завершена успешно",
  tool_failed:"Попытка инструмента завершена ошибкой",
  interruption_resolved:"Прерванный захват разрешён владельцем"
};
function terminalReport(data,id){
  if(!exact(data,["plan_id","activated_at","events","counts"])||data.plan_id!==id||
    !(data.activated_at===null||validTime(data.activated_at))||!Array.isArray(data.events)||data.events.length>8||
    !exact(data.counts,OUTCOMES)||OUTCOMES.some(key=>!Number.isSafeInteger(data.counts[key])||data.counts[key]<0||data.counts[key]>8)||
    (data.activated_at===null&&data.events.length!==0))invalid();
  const actual=Object.fromEntries(OUTCOMES.map(key=>[key,0])),tasks=new Set(),steps=new Set(),events=new Set();let previous=null;
  for(const row of data.events){
    if(!exact(row,["event_id","step_id","task_id","status","outcome","started_at","finished_at","tool_attempt_finished"])||
      !uuid(row.task_id)||!stepId(row.step_id)||!OUTCOMES.includes(row.outcome)||
      row.status!==(row.outcome==="tool_succeeded"?"succeeded":"failed")||
      row.tool_attempt_finished!==(row.outcome!=="interruption_resolved")||
      row.event_id!==row.task_id+":"+row.outcome||tasks.has(row.task_id)||steps.has(row.step_id)||events.has(row.event_id)||
      !validTime(row.started_at)||!validTime(row.finished_at)||row.started_at<data.activated_at||row.finished_at<row.started_at||
      (previous&&(row.finished_at<previous.finished_at||(row.finished_at===previous.finished_at&&row.step_id<=previous.step_id))))invalid();
    tasks.add(row.task_id);steps.add(row.step_id);events.add(row.event_id);actual[row.outcome]++;previous=row;
  }
  if(OUTCOMES.some(key=>actual[key]!==data.counts[key]))invalid();
  return data;
}
const names={not_activated:"Не активирован",queued:"В очереди",running:"Захвачен / не завершён",succeeded:"Успешно",failed:"Ошибка"};
class RuntimePanel{
  constructor({get,element,api,active,setTimer=root.setTimeout.bind(root),clearTimer=root.clearTimeout.bind(root)}){
    Object.assign(this,{get,element,api,active,setTimer,clearTimer});this.opened=false;this.cap=null;this.observed=null;this.pending=null;this.controller=null;this.timeout=null;this.action=null;this.gen=0;
    const bind=(id,fn)=>get(id).addEventListener("click",fn);
    bind("runtimeOpen",()=>this.open());bind("runtimeClose",()=>this.close());
    bind("runtimeCapabilities",()=>void this.request("capabilities"));
    bind("runtimeStatus",()=>void this.request("status"));bind("runtimeReport",()=>void this.request("report"));
    bind("runtimeActivate",()=>this.prepare("activate"));bind("runtimeRunOne",()=>this.prepare("run-one"));
    bind("runtimeConfirm",()=>void this.confirm());bind("runtimeCancel",()=>{this.clearPending();this.refresh();});
    for(const id of ["runtimePlanId","runtimeDigest"])get(id).addEventListener("input",()=>this.changed());
  }
  ready(){return this.opened&&this.active();}
  input(){return identity(this.get("runtimePlanId").value.trim(),this.get("runtimeDigest").value.trim());}
  status(text){this.get("runtimeMessage").textContent=text;}
  clearPending(){this.pending=null;this.get("runtimeConfirmPanel").hidden=true;this.get("runtimeConfirmText").textContent="";}
  clearObserved(){this.observed=null;this.get("runtimeState").replaceChildren();this.get("runtimeActivation").textContent="";}
  clearCapability(){this.cap=null;this.get("runtimeMode").textContent="Не проверено. Исполнение по умолчанию отключено.";}
  clearActionResult(){this.get("runtimeActionResult").textContent="";}
  clearReport(){this.get("runtimeReportPanel").hidden=true;this.get("runtimeReportCounts").textContent="";this.get("runtimeReportEvents").replaceChildren();}

  invalidate(){this.gen++;this.controller?.abort();this.controller=null;this.action=null;if(this.timeout!==null)this.clearTimer(this.timeout);this.timeout=null;this.clearPending();}
  changed(){
    const mutating=["activate","run-one"].includes(this.action);this.invalidate();this.clearObserved();this.clearActionResult();this.clearReport();if(mutating)this.clearCapability();
    this.status(mutating?"ID изменён во время подтверждённого запроса. Запрос мог выполниться; сначала проверь возможности и состояние вручную.":"ID или хеш изменён. Проверь состояние заново.");this.refresh();
  }
  open(){if(!this.active()||this.opened)return;this.opened=true;this.get("runtimePanel").hidden=false;this.get("runtimeOpen").setAttribute("aria-expanded","true");this.clearCapability();this.refresh();}
  close(){
    this.opened=false;this.invalidate();this.clearObserved();this.clearCapability();this.clearActionResult();this.clearReport();
    this.get("runtimePlanId").value="";this.get("runtimeDigest").value="";this.status("");this.get("runtimePanel").hidden=true;
    this.get("runtimeOpen").setAttribute("aria-expanded","false");this.refresh();
  }
  matches(o=this.observed){const i=this.input();return !!(i&&o&&i.plan_id===o.identity.plan_id&&i.intent_sha256===o.identity.intent_sha256);}
  can(action){
    if(!this.ready()||!!this.controller||!this.cap?.execution_enabled||!this.matches())return false;
    const s=this.observed.state;
    if(action==="activate")return s.activated_at===null;
    if(action==="run-one")return s.activated_at!==null&&s.steps.some(x=>x.status==="queued")&&!s.steps.some(x=>x.status==="running");
    return false;
  }
  refresh(){
    const busy=!!this.controller,ready=this.ready(),g=this.get;
    for(const id of ["runtimePlanId","runtimeDigest"])g(id).disabled=busy&&["activate","run-one"].includes(this.action);
    g("runtimeCapabilities").disabled=!ready||busy;
    for(const id of ["runtimeStatus","runtimeReport"])g(id).disabled=!ready||busy||!this.cap?.available||!this.input();
    g("runtimeActivate").disabled=!this.can("activate");g("runtimeRunOne").disabled=!this.can("run-one");
    g("runtimeConfirm").disabled=!this.pending||!this.can(this.pending.action);
  }
  renderCapability(data){
    this.cap=capability(data);
    this.get("runtimeMode").textContent=!data.available?
      (data.mode==="disabled"?"Отключено на сервере.":data.mode==="invalid"?"Недействительная конфигурация сервера.":"Отдельная копия v5 недоступна.")+
       " Активация и запуск недоступны.":
      "Копия v5 доступна · "+(data.mode==="observe"?"только наблюдение":"подтверждённое исполнение, максимум один шаг")+
      " · локальная копия памяти: "+(data.memory_count_available?"доступна":"не доступна")+".";
  }
  renderState(data,i){
    this.clearObserved();this.observed={state:data,identity:i};
    this.get("runtimeActivation").textContent=data.activated_at?"Время активации UTC: "+data.activated_at:"План ещё не активирован.";
    const list=this.get("runtimeState");
    for(const row of data.steps){
      const article=this.element("article");article.className="folder-item";const label=this.element("b");label.textContent=row.step_id+" · "+names[row.status];const meta=this.element("p");meta.className="runtime-identity";
      meta.textContent="Задача: "+row.task_id+(row.started_at?"\nНачало UTC: "+row.started_at:"")+(row.finished_at?"\nЗавершение UTC: "+row.finished_at:"");article.append(label,meta);list.append(article);
    }
    if(data.steps.some(s=>s.status==="running"))this.status("Есть незавершённый захват. Этот интерфейс не подтверждает остановку, не восстанавливает и не повторяет его.");
    else this.status("Получено состояние отдельной копии. Готовность шага к исполнению определяет сервер.");
  }
  renderReport(data){
    this.clearReport();
    const counts=this.get("runtimeReportCounts");counts.textContent="Успешные попытки: "+data.counts.tool_succeeded+" · ошибки попыток: "+data.counts.tool_failed+
      " · разрешённые прерывания: "+data.counts.interruption_resolved+".";
    const list=this.get("runtimeReportEvents");
    for(const row of data.events){
      const article=this.element("article");article.className="folder-item";const title=this.element("b");title.textContent=row.step_id+" · "+reportNames[row.outcome];
      const detail=this.element("p");detail.className="runtime-identity";
      detail.textContent="Событие: "+row.event_id+"\nНачало UTC: "+row.started_at+
        (row.outcome==="interruption_resolved"?"\nРазрешение UTC: "+row.finished_at+"\nЗавершение инструмента не подтверждено.":"\nЗавершение попытки UTC: "+row.finished_at);
      article.append(title,detail);list.append(article);
    }
    if(!data.events.length){const empty=this.element("p");empty.className="muted";empty.textContent=data.activated_at===null?"План не активирован; терминальных событий нет.":"Терминальных событий нет. Незавершённые и ожидающие шаги в этом отчёте не показываются.";list.append(empty);}
    this.get("runtimeReportPanel").hidden=false;
    this.status("Получен отчёт отдельной копии. Это наблюдение, не доставка уведомлений.");
  }
  prepare(action){
    if(!this.can(action))return;this.clearPending();
    this.pending={action,gen:this.gen,observed:this.observed,identity:this.input()};
    this.get("runtimeConfirmText").textContent=(action==="activate"?"Активировать этот план в отдельной копии v5? Активация не запускает шаги.":"Запросить выполнение не более одного готового локального шага в отдельной копии v5? Сервер может выполнить 0 шагов.")+
      "\nID: "+this.pending.identity.plan_id+"\nSHA-256: "+this.pending.identity.intent_sha256+
      "\nЭто не обычная очередь и не запуск фоновой службы.";
    this.get("runtimeConfirmPanel").hidden=false;this.refresh();
  }
  async confirm(){
    const p=this.pending;if(!p||p.gen!==this.gen||p.observed!==this.observed||!this.can(p.action))return;
    if(this.input()?.plan_id!==p.identity.plan_id||this.input()?.intent_sha256!==p.identity.intent_sha256){this.changed();return;}
    await this.request(p.action,p);
  }
  async request(action,p=null){
    if(!this.ready()||this.controller)return;
    const i=action==="capabilities"?null:this.input();
    if(["status","report"].includes(action)&&(!i||!this.cap?.available))return;
    const mutating=["activate","run-one"].includes(action);
    if(mutating&&(!p||p!==this.pending||!this.can(action)))return;
    if(!["capabilities","status","report","activate","run-one"].includes(action))return;
    const previous=this.observed?.state;
    this.invalidate();this.clearObserved();this.clearActionResult();this.clearReport();if(action==="capabilities")this.clearCapability();
    const c=new AbortController(),gen=this.gen;this.controller=c;this.action=action;
    const valid=()=>this.ready()&&this.controller===c&&this.gen===gen&&!c.signal.aborted&&(!i||
      (this.input()?.plan_id===i.plan_id&&this.input()?.intent_sha256===i.intent_sha256));
    this.refresh();this.status(mutating?"Выполняю подтверждённый запрос…":"Получаю проверяемые сведения…");
    this.timeout=this.setTimer(()=>{if(this.controller!==c)return;if(!valid()){this.close();return;}
      this.invalidate();this.clearObserved();if(mutating)this.clearCapability();this.status(mutating?"Результат не подтверждён. Сначала вручную проверь возможности и состояние; запрос мог выполниться.":"Истекло время проверки. Автоматического повтора нет.");this.refresh();},20000);
    try{
      const opt={signal:c.signal,redirect:"error"};
      if(i){const body={...i};if(mutating)body[action==="activate"?"confirm_activation":"confirm_run_one"]=true;
        Object.assign(opt,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});}
      const result=await this.api(BASE+action,opt,MAX_RESPONSE);if(!valid())return;
      if(action==="capabilities"){this.renderCapability(result);this.status("Возможности проверены. Запрос состояния — отдельно.");}
      else if(action==="status")this.renderState(state(result,i.plan_id),i);
      else if(action==="report")this.renderReport(terminalReport(result,i.plan_id));
      else if(action==="activate"){const r=activation(result,i.plan_id);this.get("runtimeActionResult").textContent=(r.status==="activated"?"Активация подтверждена.":"План уже был активирован.")+" UTC: "+r.activated_at+". Шаги не запускались этим запросом.";this.status("Вручную запроси новое состояние перед следующим действием.");}
      else {const r=execution(result,i.plan_id,previous);this.get("runtimeActionResult").textContent=r.executed===0?"Сервер не выполнил ни одного шага.":"Подтверждён один шаг: "+r.events[0].task_id+" · "+names[r.events[0].status]+".";this.status("Вручную запроси новое состояние перед следующим действием.");}
      this.invalidate();this.refresh();
    }catch(error){if(valid()){
      this.invalidate();this.clearObserved();if(mutating||error?.status===503||error?.status===403)this.clearCapability();
      this.status(mutating?"Результат не подтверждён. Запрос мог выполниться. Сначала вручную проверь возможности и состояние; автоматического повтора нет.":"Проверка не подтверждена. Введи проверенные ID и хеш, при необходимости проверь возможности вручную.");this.refresh();
    }}finally{if(this.controller===c&&!valid())this.close();}
  }
}
const api={capability,identity,state,activation,execution,terminalReport,validTime,RuntimePanel};if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.K01PlanRuntimeUI=api;})(globalThis);
