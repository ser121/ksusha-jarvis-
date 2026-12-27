/* Explicit, read-only observation of terminal task events inside K-01. */
(function(root){
  "use strict";
  const LIMIT=20,MAX_WIRE=16*1024;
  const FILTERS=["all","succeeded","failed","cancelled"];
  const TOOLS={"clock.now":"Текущее время","memory.search_count":"Поиск: число записей","reminder.local":"Локальное напоминание"};
  const LABELS={succeeded:"Успешно завершена",failed:"Завершена с ошибкой",cancelled:"Отменена"};
  const own=(x,k)=>Object.hasOwn(x,k);
  const exact=(x,keys)=>x&&typeof x==="object"&&!Array.isArray(x)&&Object.keys(x).length===keys.length&&keys.every(k=>own(x,k));
  const uuid=x=>typeof x==="string"&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(x);
  const stamp=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}\+00:00$/.test(x)&&
    !x.startsWith("0000")&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,23)===x.slice(0,23);
  const fail=()=>{throw new Error("Некорректное наблюдение событий.");};
  function cursor(scope,value){
    if(value===null)return null;
    if(typeof value!=="string"||value.length>128)fail();
    const parts=value.split("|");
    if(parts.length!==3||parts[0]!==scope||!stamp(parts[1])||!uuid(parts[2]))fail();
    return {finished_at:parts[1],task_id:parts[2]};
  }
  const older=(x,y)=>x.finished_at<y.finished_at||(x.finished_at===y.finished_at&&x.task_id<y.task_id);
  function validatePage(x,scope,after){
    if(!FILTERS.includes(scope))fail();
    let previous=cursor(scope,after);const afterId=previous?.task_id;
    if(!exact(x,["available","migration_required","schema_version","filter","after","next_after","items","observed_at"])||
       ![0,2,3].includes(x.schema_version)||typeof x.available!=="boolean"||typeof x.migration_required!=="boolean"||
       x.available!==(x.schema_version===3)||x.migration_required!==!x.available||x.filter!==scope||x.after!==after||
       !stamp(x.observed_at)||!Array.isArray(x.items)||x.items.length>LIMIT)fail();
    cursor(scope,x.next_after);
    if(!x.available){
      if(x.items.length||x.next_after!==null)fail();
      return x;
    }
    const ids=new Set(),keys=new Set();
    for(const row of x.items){
      if(!exact(row,["event_key","task_id","tool","status","finished_at"])||!uuid(row.task_id)||
         typeof row.tool!=="string"||!own(TOOLS,row.tool)||typeof row.status!=="string"||!own(LABELS,row.status)||(scope!=="all"&&row.status!==scope)||
         row.event_key!==row.task_id+":"+row.status||!stamp(row.finished_at)||
         row.task_id===afterId||ids.has(row.task_id)||keys.has(row.event_key)||(previous&&!older(row,previous)))fail();
      // Terminal ordering uses exact UTC microseconds and immutable UUID, not
      // device-local dates or precision-losing Date arithmetic.
      ids.add(row.task_id);keys.add(row.event_key);previous=row;
    }
    if(x.next_after!==null&&(x.items.length!==LIMIT||
       x.next_after!==scope+"|"+previous.finished_at+"|"+previous.task_id))fail();
    return x;
  }
  const localTime=x=>new Date(x).toLocaleString("ru-RU");
  class NotificationFeed{
    constructor({get,element,api,active,canRequest=()=>true,onBusy=()=>{}}){
      Object.assign(this,{get,element,api,active,canRequest,onBusy});
      this.opened=false;this.controller=null;this.generation=0;this.scope="all";this.page=null;
      const bind=(id,event,fn)=>get(id).addEventListener(event,fn);
      bind("notificationOpen","click",()=>void this.open());
      bind("notificationClose","click",()=>this.close());
      bind("notificationRefresh","click",()=>{if(this.ready())void this.load(null);});
      bind("notificationFilter","change",()=>{
        const scope=this.get("notificationFilter").value;
        if(this.ready()&&FILTERS.includes(scope)){this.scope=scope;void this.load(null);}
      });
      bind("notificationFirst","click",()=>{if(this.ready()&&this.page?.available&&this.page.after!==null)void this.load(null);});
      bind("notificationNext","click",()=>{if(this.ready()&&this.page?.available&&this.page.next_after)void this.load(this.page.next_after);});
    }
    get busy(){return this.controller!==null;}
    ready(){return this.opened&&this.active()&&this.canRequest()&&!this.busy;}
    valid(c,gen){return this.opened&&this.active()&&this.controller===c&&this.generation===gen&&!c.signal.aborted;}
    syncAvailability(){
      const g=this.get,ready=this.ready();
      g("notificationOpen").disabled=!this.active()||!this.canRequest()||this.busy;
      g("notificationRefresh").disabled=!ready;
      g("notificationFilter").disabled=!ready;
      g("notificationFirst").disabled=!ready||!this.page?.available||this.page.after===null;
      g("notificationNext").disabled=!ready||!this.page?.available||!this.page.next_after;
    }
    clearSnapshot(){
      this.page=null;this.get("notificationItems").replaceChildren();
      this.get("notificationObserved").textContent="";
      this.get("notificationPagination").hidden=true;
    }
    close(){
      this.controller?.abort();this.controller=null;this.generation++;this.opened=false;this.scope="all";
      const g=this.get;this.clearSnapshot();
      g("notificationFilter").value="all";g("notificationStatus").textContent="";
      g("notificationPanel").hidden=true;g("notificationOpen").hidden=false;
      g("notificationOpen").setAttribute?.("aria-expanded","false");
      this.syncAvailability();this.onBusy();
    }
    async open(){
      if(this.opened||!this.active()||!this.canRequest())return;
      this.opened=true;this.scope="all";this.get("notificationFilter").value="all";
      this.get("notificationPanel").hidden=false;this.get("notificationOpen").hidden=true;
      this.get("notificationOpen").setAttribute?.("aria-expanded","true");
      this.get("notificationPanel").scrollIntoView?.({block:"start"});await this.load(null);
    }
    render(page){
      const g=this.get;
      g("notificationObserved").textContent="Наблюдение: "+localTime(page.observed_at);
      if(!page.available){
        g("notificationStatus").textContent="Нужна отдельно согласованная копия v3; текущая v"+page.schema_version+".";
        return;
      }
      g("notificationStatus").textContent=page.items.length?"На странице: "+page.items.length:"Нет таких событий на этой странице.";
      // Replace, do not append: refreshes cannot accumulate duplicate DOM rows,
      // and the backend's exact cursor orders the next independent page.
      const list=g("notificationItems");list.replaceChildren();
      for(const row of page.items){
        const el=this.element("article"),title=this.element("b"),state=this.element("small"),time=this.element("small"),identity=this.element("small");
        el.className="task-row terminal-event";el.dataset.eventKey=row.event_key;el.dataset.outcome=row.status;
        title.textContent=TOOLS[row.tool];state.textContent=LABELS[row.status];
        time.textContent="Завершение: "+localTime(row.finished_at);identity.textContent="ID: "+row.task_id;
        // Locale time is convenient but loses UTC microseconds. Expose the
        // exact already-validated observation for manual, separate review.
        const details=this.element("details"),summary=this.element("summary"),facts=this.element("pre");
        summary.textContent="Точные данные для сверки (не отметка о прочтении)";
        facts.className="review-content terminal-review-facts";facts.setAttribute("tabindex","0");
        facts.setAttribute("aria-label","Точные данные события и страницы");
        facts.textContent=JSON.stringify({event_key:row.event_key,finished_at:row.finished_at,
          filter:page.filter,after:page.after},null,2);
        details.append(summary,facts);
        el.append(title,state,time,identity,details);list.append(el);
      }
      g("notificationPagination").hidden=false;
    }
    async load(after){
      if(!this.ready())return;
      const c=new AbortController(),gen=++this.generation,scope=this.scope;this.controller=c;
      this.clearSnapshot();this.get("notificationStatus").textContent="Загрузка событий…";
      this.syncAvailability();this.onBusy();
      try{
        const endpoint="/agent/notifications/page?filter="+encodeURIComponent(scope)+(after===null?"":"&after="+encodeURIComponent(after));
        const data=await this.api(endpoint,{signal:c.signal,redirect:"error"},MAX_WIRE);
        if(!this.valid(c,gen))return;
        this.page=validatePage(data,scope,after);this.render(this.page);
      }catch(_){
        if(this.valid(c,gen)){
          this.clearSnapshot();this.get("notificationStatus").textContent="События недоступны. Подтверждённых данных нет.";
        }
      }finally{
        if(this.controller===c){this.controller=null;this.syncAvailability();this.onBusy();}
      }
    }
  }
  const api={FILTERS,MAX_WIRE,validatePage,NotificationFeed};
  if(typeof module!=="undefined"&&module.exports)module.exports=api;
  else root.K01AgentNotifications=api;
})(globalThis);
