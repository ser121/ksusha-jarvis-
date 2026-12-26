/* Explicit, owner-only metadata controls for existing local queued tasks. */
(function(root){
  "use strict";
  const LIMIT=20,MAX_DEPS=8,MAX_REVISION=2147483647,MAX_WIRE=24*1024;
  const TOOLS={"clock.now":"Текущее время","memory.search_count":"Поиск: число записей"};
  const STATUSES={queued:"В очереди",running:"Выполняется",succeeded:"Успешно",failed:"Ошибка",cancelled:"Отменено"};
  const PRIORITIES=["Обычный","Повышенный","Высокий"];
  const GRAPH={ready:"Все зависимости выполнены",waiting:"Ожидает предшественников",blocked:"Заблокировано ошибкой или отменой"};
  const capKeys=["control_enabled","control_migration_required","dependency_enabled","dependency_migration_required"];
  const baseKeys=["id","tool","due_at","status","priority","paused","control_revision"];
  const own=(x,k)=>Object.hasOwn(x,k);
  const exact=(x,keys)=>x&&typeof x==="object"&&!Array.isArray(x)&&Object.keys(x).length===keys.length&&keys.every(k=>own(x,k));
  const uuid=x=>typeof x==="string"&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(x);
  const tool=x=>typeof x==="string"&&own(TOOLS,x);
  const status=x=>typeof x==="string"&&own(STATUSES,x);
  const rev=x=>Number.isSafeInteger(x)&&x>=0&&x<=MAX_REVISION;
  const priority=x=>Number.isInteger(x)&&x>=0&&x<=2;
  const due=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}\+00:00$/.test(x)&&
      Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,23)===x.slice(0,23);
  const fail=()=>{throw new Error("Некорректный ответ управления задачей.");};
  const sameSet=(a,b)=>a.length===b.length&&a.every(id=>b.includes(id));
  function graphState(rows){
    return rows.some(x=>x.status==="failed"||x.status==="cancelled")?"blocked":
      rows.some(x=>x.status!=="succeeded")?"waiting":"ready";
  }
  function validateCapabilities(x){
    if(!exact(x,capKeys)||!capKeys.every(k=>typeof x[k]==="boolean")||
      x.control_migration_required!==!x.control_enabled||x.dependency_migration_required!==!x.dependency_enabled||
      (x.dependency_enabled&&!x.control_enabled))fail();
    return x;
  }
  function validateMeta(x,id,expectedTool,graph){
    if(!uuid(id)||!tool(expectedTool)||!exact(x,graph?[...baseKeys,"dependencies","dependency_state"]:baseKeys)||
      x.id!==id||x.tool!==expectedTool||!due(x.due_at)||!status(x.status)||!priority(x.priority)||
      typeof x.paused!=="boolean"||(x.paused&&x.status!=="queued")||!rev(x.control_revision))fail();
    if(graph){
      if(!Array.isArray(x.dependencies)||x.dependencies.length>MAX_DEPS)fail();
      const seen=new Set();
      for(const row of x.dependencies){
        if(!exact(row,["id","status"])||!uuid(row.id)||row.id===id||!status(row.status)||seen.has(row.id))fail();
        seen.add(row.id);
      }
      if(x.dependency_state!==graphState(x.dependencies)||(["running","succeeded"].includes(x.status)&&x.dependency_state!=="ready"))fail();
    }
    return x;
  }
  function validatePage(x,meta,after){
    if(!meta||meta.status!=="queued"||!meta.paused||!uuid(meta.id)||!rev(meta.control_revision)||
      !(after===null||uuid(after))||!exact(x,["task_id","control_revision","after","items","next_after"])||
      x.task_id!==meta.id||x.control_revision!==meta.control_revision||x.after!==after||
      !Array.isArray(x.items)||x.items.length>LIMIT)fail();
    let last=after||"";
    for(const row of x.items){
      if(!exact(row,["id","tool","status","due_at"])||!uuid(row.id)||row.id===meta.id||row.id<=last||
        !tool(row.tool)||!status(row.status)||!due(row.due_at))fail();
      last=row.id;
    }
    if(x.next_after!==null&&(x.items.length!==LIMIT||x.next_after!==last||!uuid(x.next_after)))fail();
    return x;
  }
  function validateResult(before,request,result,graph){
    const x=validateMeta(result,before.id,before.tool,graph);
    if(before.status!=="queued"||before.control_revision>=MAX_REVISION||x.status!=="queued"||
      x.due_at!==before.due_at||x.control_revision!==before.control_revision+1)fail();
    if(request.kind==="control"){
      if(x.priority!==request.priority||x.paused!==request.paused||
        (graph&&!sameSet(x.dependencies.map(d=>d.id),before.dependencies.map(d=>d.id))))fail();
    }else if(request.kind==="dependencies"){
      if(!graph||!before.paused||!x.paused||x.priority!==before.priority||
        !sameSet(x.dependencies.map(d=>d.id),request.ids))fail();
    }else fail();
    return x;
  }
  const taskName=x=>TOOLS[x]||"Неизвестная задача";
  const localTime=x=>new Date(x).toLocaleString("ru-RU");
  class TaskControlPanel{
    constructor({get,element,api,active,onLock=()=>{},onClose=()=>{}}){
      Object.assign(this,{get,element,api,active,onLock,onClose});
      this.generation=0;this.selection=null;this.controller=null;this.meta=null;this.caps=null;
      this.page=null;this.chosen=new Map();this.pending=null;this.stale=false;
      const bind=(id,fn)=>get(id).addEventListener("click",fn);
      bind("taskControlClose",()=>{const was=this.opened;this.close();if(was)this.onClose();});
      bind("taskControlRefresh",()=>{if(this.current()&&!this.controller)void this.load();});
      bind("taskPriorityPrepare",()=>this.preparePriority());
      bind("taskPausePrepare",()=>this.preparePause());
      bind("taskCandidateFirst",()=>{if(this.canDeps())void this.loadPage(null);});
      bind("taskCandidateNext",()=>{if(this.canDeps()&&this.page?.next_after)void this.loadPage(this.page.next_after);});
      bind("taskDependenciesPrepare",()=>this.prepareDependencies());
      bind("taskDependencyReset",()=>{if(this.canDeps()&&this.draftDirty()){this.resetChoice();this.render();this.status("Черновик сброшен. Сохранённый набор не менялся.");}});
      bind("taskControlCancel",()=>{if(this.pending&&!this.controller){this.clearPending();this.render();}});
      bind("taskControlConfirm",()=>void this.confirm());
    }
    get opened(){return this.selection!==null;}
    current(){return this.opened&&this.active(this.selection);}
    valid(c,g){return this.current()&&this.controller===c&&this.generation===g&&!c.signal.aborted;}
    canEdit(){return this.current()&&!this.controller&&!this.pending&&!this.stale&&this.meta?.status==="queued"&&
      this.meta.control_revision<MAX_REVISION&&this.caps?.control_enabled===true;}
    canDeps(){return this.canEdit()&&this.caps?.dependency_enabled===true&&this.meta.paused;}
    draftDirty(){return !!this.meta&&this.caps?.dependency_enabled===true&&!sameSet([...this.chosen.keys()],this.meta.dependencies.map(d=>d.id));}
    canControl(){return this.canEdit()&&!this.draftDirty();}
    status(t){this.get("taskControlStatus").textContent=t;}
    clearPending(){this.pending=null;this.get("taskControlConfirmPanel").hidden=true;this.get("taskControlConfirmText").textContent="";this.get("taskControlConfirm").disabled=true;}
    clearDraft(){this.page=null;this.chosen.clear();this.clearPending();}
    close(){
      this.controller?.abort();this.controller=null;this.generation++;
      this.selection=null;this.meta=null;this.caps=null;this.stale=false;this.clearDraft();
      const g=this.get;
      g("taskControlPanel").hidden=true;g("taskControlFields").hidden=true;g("taskDependencyFields").hidden=true;
      g("taskControlTitle").textContent="";g("taskControlMeta").textContent="";
      g("taskPriority").value="0";g("taskDependencyState").textContent="";g("taskSelectedHeading").textContent="";
      g("taskCandidateList").replaceChildren();g("taskSelectedDeps").replaceChildren();g("taskCandidateStatus").textContent="";
      this.status("");this.onLock(false);
    }
    async open(selection){
      if(!selection||!uuid(selection.id)||!tool(selection.tool)||!this.active(selection))return;
      this.close();this.selection={id:selection.id,tool:selection.tool,epoch:selection.epoch};
      this.get("taskControlPanel").hidden=false;this.onLock(true);
      this.get("taskControlPanel").scrollIntoView?.({block:"start"});await this.load();
    }
    async load(){
      if(!this.current()||this.controller)return;
      this.meta=null;this.caps=null;this.stale=false;this.clearDraft();
      this.get("taskPriority").value="0";
      const c=new AbortController(),g=++this.generation;this.controller=c;
      this.render();this.status("Проверяю доступность управления…");
      try{
        const caps=validateCapabilities(await this.api("/agent/task-controls/capabilities",{signal:c.signal,redirect:"error"},4096));
        if(!this.valid(c,g))return;
        this.caps=caps;
        if(!caps.control_enabled){
          this.controller=null;this.render();
          this.status("Управление не включено для этой базы. Нужна отдельно согласованная staging-миграция v2.");return;
        }
        const {id,tool}=this.selection;
        const data=await this.api("/agent/tasks/"+id+"/control",{signal:c.signal,redirect:"error"},4096);
        if(!this.valid(c,g))return;
        this.meta=validateMeta(data,id,tool,caps.dependency_enabled);this.controller=null;
        this.resetChoice();this.render();this.status(this.meta.status==="queued"?"Выбери действие. Сохранение только после подтверждения.":"Задача уже не в очереди; изменение недоступно.");
      }catch(_){if(this.valid(c,g)){this.controller=null;this.invalidate("Управление недоступно. Обнови данные задачи.");}}
    }
    resetChoice(){
      this.clearDraft();
      for(const row of this.meta.dependencies||[])this.chosen.set(row.id,{id:row.id,status:row.status});
      this.get("taskPriority").value=String(this.meta.priority);
    }
    invalidate(message){
      this.stale=true;this.meta=null;this.clearDraft();this.render();this.status(message);
    }
    render(){
      const g=this.get,m=this.meta,c=this.caps,editable=this.canControl(),deps=this.canDeps(),dirty=this.draftDirty();
      g("taskControlTitle").textContent=this.selection?taskName(this.selection.tool)+" · "+this.selection.id:"";
      g("taskControlRefresh").disabled=!!this.controller;
      g("taskControlFields").hidden=!m;
      g("taskControlMeta").textContent=m?STATUSES[m.status]+" · "+(m.paused?"Пауза":"Не приостановлена")+" · "+PRIORITIES[m.priority]+" приоритет\n"+
        "Срок: "+localTime(m.due_at)+" · "+(Date.parse(m.due_at)<=Date.now()?"наступил":"не наступил")+" по часам устройства · версия "+m.control_revision:"";
      g("taskPriority").disabled=!editable;g("taskPriorityPrepare").disabled=!editable;
      g("taskPausePrepare").disabled=!editable;g("taskPausePrepare").textContent=m?.paused?"Возобновить":"Приостановить";
      g("taskDependencyFields").hidden=!(m&&c?.dependency_enabled);
      g("taskDependencyUnavailable").hidden=!(m&&c&&!c.dependency_enabled);
      g("taskDependencyState").textContent=m&&c?.dependency_enabled?"Сохранённый набор: "+(m.dependencies.length?GRAPH[m.dependency_state]:"предшественников нет")+". "+
        (m.status!=="queued"?"Задача уже не в очереди; набор изменить нельзя.":m.paused?"Изменение только с подтверждением.":"Для изменения набора сначала поставь задачу на паузу."):"";
      g("taskSelectedHeading").textContent=dirty?"Черновик (не сохранён): "+this.chosen.size+" из 8. Сначала подтверди или сбрось, затем другие изменения.":"Сохранённые предшественники: "+this.chosen.size+" из 8.";
      g("taskCandidateFirst").disabled=!deps;g("taskCandidateNext").disabled=!deps||!this.page?.next_after;
      g("taskDependenciesPrepare").disabled=!deps||!dirty;g("taskDependencyReset").disabled=!deps||!dirty;
      g("taskCandidateStatus").textContent=this.page?"Показано "+this.page.items.length+" · "+(this.page.next_after?"есть ещё":"конец списка"):"";
      const selected=g("taskSelectedDeps"),list=g("taskCandidateList");
      selected.replaceChildren();list.replaceChildren();
      for(const row of this.chosen.values()) {
        const el=this.element("article");el.className="task-row";
        const title=this.element("b");title.textContent=row.tool?taskName(row.tool):"Предшественник";
        const detail=this.element("small");detail.textContent=row.id+" · "+STATUSES[row.status];
        const remove=this.element("button");remove.type="button";remove.textContent="Убрать";remove.disabled=!deps;
        const gen=this.generation;remove.addEventListener("click",()=>{if(this.canDeps()&&this.generation===gen&&this.chosen.has(row.id)){this.chosen.delete(row.id);this.render();}});
        el.append(title,detail,remove);selected.append(el);
      }
      if(!this.chosen.size&&m&&c?.dependency_enabled){const empty=this.element("p");empty.className="muted";empty.textContent="Нет выбранных предшественников.";selected.append(empty);}
      const page=this.page,gen=this.generation;
      for(const row of page?.items||[]){
        const el=this.element("article");el.className="task-row";
        const title=this.element("b");title.textContent=taskName(row.tool);
        const detail=this.element("small");detail.textContent=row.id+" · "+STATUSES[row.status]+" · "+localTime(row.due_at);
        const choose=this.element("button");choose.type="button";
        choose.textContent=this.chosen.has(row.id)?"Выбрано":"Выбрать";
        choose.disabled=!deps||this.chosen.has(row.id)||this.chosen.size>=MAX_DEPS;
        choose.addEventListener("click",()=>{if(this.canDeps()&&this.generation===gen&&this.page===page&&!this.chosen.has(row.id)&&this.chosen.size<MAX_DEPS){this.chosen.set(row.id,{...row});this.render();}});
        el.append(title,detail,choose);list.append(el);
      }
    }
    async loadPage(after){
      if(!this.canDeps()||!(after===null||after===this.page?.next_after))return;
      const old=this.meta,c=new AbortController(),gen=++this.generation;this.controller=c;
      this.page=null;this.render();this.status("Загружаю страницу предшественников…");
      try{
        const data=await this.api("/agent/tasks/"+old.id+"/dependency-candidates"+(after?"?after="+after:""),{signal:c.signal,redirect:"error"},MAX_WIRE);
        if(!this.valid(c,gen))return;
        this.page=validatePage(data,old,after);this.controller=null;
        for(const row of this.page.items)if(this.chosen.has(row.id))this.chosen.set(row.id,{...row});
        this.render();this.status("Выбери до 8 предшественников. Циклы и конфликты проверит сервер при подтверждении.");
      }catch(_){if(this.valid(c,gen)){this.controller=null;this.invalidate("Не удалось подтвердить страницу. Обнови задачу перед изменениями.");}}
    }
    stage(p,text){
      this.pending={...p,generation:this.generation,before:this.meta};
      this.get("taskControlConfirmText").textContent=text;
      this.get("taskControlConfirmPanel").hidden=false;this.get("taskControlConfirm").disabled=false;
      this.render();this.get("taskControlConfirmPanel").scrollIntoView?.({block:"nearest"});
    }
    preparePriority(){
      if(!this.canControl())return;
      const value=this.get("taskPriority").value;
      if(!/^[012]$/.test(value)||Number(value)===this.meta.priority){this.status("Выбери другой приоритет.");return;}
      this.stage({kind:"control",priority:Number(value),paused:this.meta.paused},"Изменить приоритет задачи "+this.meta.id+" на «"+PRIORITIES[Number(value)]+"»? Состояние паузы не изменится.");
    }
    preparePause(){
      if(!this.canControl())return;
      const paused=!this.meta.paused;
      this.stage({kind:"control",priority:this.meta.priority,paused},
        (paused?"Приостановить":"Возобновить")+" задачу "+this.meta.id+"? "+(paused?"Не прерывает выполняющуюся задачу.":"Это не запускает worker; зависимости и срок сохраняются."));
    }
    prepareDependencies(){
      if(!this.canDeps())return;
      const ids=[...this.chosen.keys()].sort();
      if(ids.length>MAX_DEPS||ids.some(id=>!uuid(id)||id===this.meta.id)||sameSet(ids,this.meta.dependencies.map(x=>x.id)))return;
      this.stage({kind:"dependencies",ids},"Заменить полный набор предшественников задачи "+this.meta.id+" ("+ids.length+"):\n"+
        (ids.length?ids.join("\n"):"Без предшественников")+"\nЗадача останется на паузе. Возобновление отдельно.");
    }
    async confirm(){
      const p=this.pending;
      if(!this.current()||this.controller||this.stale||!p||p.generation!==this.generation||p.before!==this.meta||
        p.before.status!=="queued"||p.before.control_revision>=MAX_REVISION)return;
      if(p.kind==="dependencies"&&(!this.caps.dependency_enabled||!p.before.paused))return;
      this.clearPending();const c=new AbortController(),gen=++this.generation;this.controller=c;this.render();this.status("Сохраняю подтверждённое изменение…");
      try{
        const body=p.kind==="control"?{priority:p.priority,paused:p.paused,expected_revision:p.before.control_revision,confirm:true}:
          {predecessor_ids:p.ids,expected_revision:p.before.control_revision,confirm:true};
        const data=await this.api("/agent/tasks/"+p.before.id+"/"+(p.kind==="control"?"control":"dependencies"),
          {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),signal:c.signal,redirect:"error"},4096);
        if(!this.valid(c,gen))return;
        this.meta=validateResult(p.before,p,data,this.caps.dependency_enabled);this.controller=null;
        this.resetChoice();this.render();this.status("Изменение подтверждено сервером. Версия "+this.meta.control_revision+". Worker не запущен.");
      }catch(_){if(this.valid(c,gen)){this.controller=null;this.invalidate("Изменение не подтверждено. Оно могло примениться; обнови задачу и проверь состояние. Автоматического повтора нет.");}}
    }
  }
  const api={TaskControlPanel,validateCapabilities,validateMeta,validatePage,validateResult,uuid,tool,MAX_DEPS,MAX_WIRE,taskName};
  if(typeof module!=="undefined"&&module.exports)module.exports=api;
  else root.K01AgentControls=api;
})(globalThis);
