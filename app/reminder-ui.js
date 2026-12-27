/* Explicit, local in-app reminders. No notification permission, push, or external delivery. */
(function(root){
  "use strict";
  const LIMIT=20,MAX_CHARS=240,MAX_COMMAND_CHARS=320,MAX_BYTES=96*1024,HORIZON=366*86400000;
  const STATUSES={queued:"Запланировано",running:"Выполняется",succeeded:"Готово в приложении",failed:"Ошибка",cancelled:"Отменено"};
  const UNCERTAIN_NOTICE="Предыдущий результат не подтверждён: сервер мог выполнить действие, запрос повторно не отправлен. Проверь доступный список; отсутствие записи не доказывает, что действие не выполнено (список может быть неполным).";
  const UNCERTAIN_CONFIRM="Предыдущий результат не подтверждён. Это отдельное действие; не повторяй прежнее без сверки. ";
  const int=x=>Number.isSafeInteger(x)&&x>=0;
  const validId=x=>typeof x==="string"&&x.length<=128&&/^[-a-zA-Z0-9._~]+$/.test(x)&&![".",".."].includes(x);
  const exact=(x,keys)=>x&&typeof x==="object"&&!Array.isArray(x)&&Object.keys(x).length===keys.length&&keys.every(k=>Object.hasOwn(x,k));
  const millis=s=>typeof s==="string"&&s.length<=64&&/(?:Z|[+-]\d\d:\d\d)$/.test(s)?Date.parse(s):NaN;
  function text(value){
    const t=typeof value==="string"?value.trim():"";
    if(!t||[...t].length>MAX_CHARS||/[\u0000-\u001f\u007f\uD800-\uDFFF]/u.test(t))throw new Error("Введи текст напоминания до 240 символов.");
    return t;
  }
  const pad=n=>String(n).padStart(2,"0");
  function localInput(d){return String(d.getFullYear()).padStart(4,"0")+"-"+pad(d.getMonth()+1)+"-"+pad(d.getDate())+"T"+pad(d.getHours())+":"+pad(d.getMinutes());}
  function parseLocal(value,now=Date.now()){
    const m=typeof value==="string"&&/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(value);
    if(!m||!Number.isFinite(now))throw new Error("Выбери дату и время.");
    const [,yy,mm,dd,hh,min]=m.map(Number),d=new Date(yy,mm-1,dd,hh,min,0,0);
    const same=t=>t.getFullYear()===yy&&t.getMonth()===mm-1&&t.getDate()===dd&&t.getHours()===hh&&t.getMinutes()===min;
    if(!same(d)||!Number.isFinite(d.getTime()))
      throw new Error("Выбери действительное будущее время в пределах 366 дней.");
    // Refuse the duplicated local minute in an offset fallback, including
    // half-hour transitions. Never silently choose the earlier/later offset.
    for(const delta of [-86400000,86400000]){
      const offset=new Date(d.getTime()+delta).getTimezoneOffset()-d.getTimezoneOffset();
      if(offset&&same(new Date(d.getTime()+offset*60000)))throw new Error("Неоднозначное местное время. Выбери другое.");
    }
    if(d.getTime()<=now||d.getTime()-now>HORIZON)throw new Error("Выбери действительное будущее время в пределах 366 дней.");
    return d.toISOString();
  }
  function commandSize(value){
    return typeof value==="string"&&value.length<=2*MAX_COMMAND_CHARS&&[...value].length<=MAX_COMMAND_CHARS&&
      !/[\u0000-\u001f\u007f-\u009f\u2028\u2029\uD800-\uDFFF]/u.test(value);
  }
  function parseCommand(value,now=Date.now()){
    if(!commandSize(value)||!Number.isFinite(now))throw new Error("Команда слишком длинная или содержит недопустимые символы.");
    const relative=/^напомни через ([1-9][0-9]{0,3}) (минуту|минуты|минут|час|часа|часов): (.+)$/i.exec(value),
      tomorrow=/^напомни завтра в ([0-9]{2}):([0-9]{2}): (.+)$/i.exec(value);
    if(relative){
      const amount=Number(relative[1]),minutes=relative[2].toLowerCase().startsWith("час")?amount*60:amount;
      if(minutes<1||minutes>1440)throw new Error("Укажи интервал от 1 минуты до 24 часов.");
      // datetime-local stores minutes. Round up, never schedule earlier than
      // the requested elapsed duration even when seconds are nonzero.
      const target=new Date(Math.ceil((now+minutes*60000)/60000)*60000),local=localInput(target),due=parseLocal(local,now);
      if(due!==target.toISOString())throw new Error("Неоднозначное местное время. Выбери другое.");
      return {value:text(relative[3]),local,due,kind:"relative"};
    }
    if(tomorrow){
      const today=new Date(now),calendar=new Date(Date.UTC(today.getFullYear(),today.getMonth(),today.getDate()+1)),
        local=calendar.toISOString().slice(0,10)+"T"+tomorrow[1]+":"+tomorrow[2];
      return {value:text(tomorrow[3]),local,due:parseLocal(local,now),kind:"tomorrow"};
    }
    throw new Error("Используй одну из двух указанных форм команд.");
  }
  function validateList(data){
    const fail=()=>{throw new Error("Некорректный ответ напоминаний.");};
    if(!exact(data,["items","total","due_queued","upcoming","omitted","truncated","server_now","delivery"])||
       !Array.isArray(data.items)||data.items.length>LIMIT||!int(data.total)||!int(data.due_queued)||!int(data.upcoming)||
       data.due_queued+data.upcoming>data.total||!int(data.omitted)||data.omitted+data.items.length!==Math.min(LIMIT,data.total)||
       typeof data.truncated!=="boolean"||data.truncated!==(data.total>LIMIT)||!Number.isFinite(millis(data.server_now))||
       data.delivery!=="in_app_only")fail();
    const seen=new Set(),server=millis(data.server_now);
    for(const row of data.items){
      if(!exact(row,["id","text","due_at","status","is_due"])||!validId(row.id)||seen.has(row.id)||!Object.hasOwn(STATUSES,row.status)||
         !Number.isFinite(millis(row.due_at))||typeof row.is_due!=="boolean"||
         (millis(row.due_at)<server&&!row.is_due)||(millis(row.due_at)>server&&row.is_due)||text(row.text)!==row.text)fail();
      seen.add(row.id);
    }
    return data;
  }
  function localLabel(iso){return new Date(iso).toLocaleString("ru-RU",{year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit"});}
  class ReminderPanel{
    constructor({get,element,api,active,now=()=>Date.now(),timer=setTimeout,cancelTimer=clearTimeout,onChanged=()=>{}}){
      this.get=get;this.element=element;this.api=api;this.active=active;this.now=now;this.timer=timer;this.cancelTimer=cancelTimer;this.onChanged=onChanged;
      this.opened=false;this.generation=0;this.controller=null;this.clockTimer=null;this.pending=null;this.snapshot=null;this.busy=false;this.commandDraft=null;this.uncertain=false;
      get("reminderPrepare").addEventListener("click",()=>this.prepare());
      get("reminderCancelConfirm").addEventListener("click",()=>this.clearPending());
      get("reminderConfirm").addEventListener("click",()=>void this.confirm());
      get("reminderRefresh").addEventListener("click",()=>this.refresh());
      get("reminderCommandParse").addEventListener("click",()=>this.parseDraft());
      get("reminderCommand").addEventListener("input",()=>this.commandEdited());
      for(const id of ["reminderText","reminderDue"])get(id).addEventListener("input",()=>{this.clearPending();this.clearCommand(false);});

    }
    ready(){return this.opened&&this.active()&&!this.busy&&!this.controller&&!!this.snapshot;}
    valid(c,gen){return this.opened&&this.active()&&this.controller===c&&this.generation===gen&&!c.signal.aborted;}
    setStatus(msg){this.get("reminderStatus").textContent=(this.opened&&this.uncertain?UNCERTAIN_NOTICE+" ":"")+msg;}
    stopClock(){if(this.clockTimer!==null)this.cancelTimer(this.clockTimer);this.clockTimer=null;}
    clearPending(){this.pending=null;this.get("reminderConfirmPanel").hidden=true;this.get("reminderConfirmText").textContent="";this.get("reminderConfirm").disabled=true;}
    clearCommand(clearDraft){
      if(clearDraft&&this.commandDraft){this.get("reminderText").value="";this.get("reminderDue").value="";}
      this.commandDraft=null;this.get("reminderCommand").value="";this.get("reminderCommandStatus").textContent="";
    }
    commandEdited(){
      this.clearPending();
      if(this.commandDraft){this.get("reminderText").value="";this.get("reminderDue").value="";this.commandDraft=null;}
      const field=this.get("reminderCommand"),status=this.get("reminderCommandStatus");
      status.textContent="";
      if(!this.opened||!this.active()){this.clearCommand(true);return;}
      if(!commandSize(field.value)){field.value="";status.textContent="Команда превышает лимит или содержит недопустимые символы. Поле очищено.";}
    }
    parseDraft(){
      if(!this.ready())return;
      this.clearPending();
      if(this.commandDraft){this.get("reminderText").value="";this.get("reminderDue").value="";this.commandDraft=null;}
      const status=this.get("reminderCommandStatus");
      try{
        const draft=parseCommand(this.get("reminderCommand").value,this.now());this.commandDraft=draft;
        this.get("reminderText").value=draft.value;this.get("reminderDue").value=draft.local;
        status.textContent="Черновик: "+localLabel(draft.due)+" (местное время устройства). UTC: "+draft.due+
          ". "+(draft.kind==="relative"?"Интервал округлён вверх до минуты. ":"")+"Не сохранено. Нажми «Проверить время», затем подтверди.";
      }catch(e){status.textContent=e.message;}
    }
    close({resetSession=false}={}){
      // A local abort is not cancellation of a transmitted mutation.
      // Only a non-sensitive in-memory uncertainty flag survives hiding.
      if(this.busy)this.uncertain=true;
      if(resetSession===true)this.uncertain=false;
      this.controller?.abort();this.controller=null;this.stopClock();this.generation++;this.opened=false;this.busy=false;this.snapshot=null;this.clearPending();
      this.clearCommand(false);this.get("reminderText").value="";this.get("reminderDue").value="";this.get("reminderList").replaceChildren();this.setStatus("");
    }
    open(){if(!this.active()||this.opened)return;this.close();this.opened=true;void this.load();}
    refresh(){if(this.opened&&this.active()&&!this.controller&&!this.busy)void this.load();}
    async load(){
      if(!this.opened||!this.active()||this.busy)return;
      this.controller?.abort();this.stopClock();this.clearPending();this.snapshot=null;
      const c=new AbortController(),gen=++this.generation;this.controller=c;
      this.render();this.setStatus("Загрузка напоминаний…");
      try{
        const data=await this.api("/agent/reminders",{signal:c.signal,redirect:"error"},MAX_BYTES);
        if(!this.valid(c,gen))return;
        this.snapshot=validateList(data);this.controller=null;this.render();
        this.setStatus("Ожидают времени: "+data.upcoming+" · уже наступили: "+data.due_queued+(data.truncated?" · показаны до 20.":".")+(data.omitted?" Некоторые записи недоступны.":""));
        const server=millis(data.server_now);
        const future=data.items.filter(x=>x.status==="queued"&&!x.is_due).map(x=>millis(x.due_at)-server);
        if(future.length){
          const wait=Math.max(1000,Math.min(86400000,Math.min(...future)+500));
          this.clockTimer=this.timer(()=>{this.clockTimer=null;if(this.opened&&this.active()&&!this.controller&&!this.busy)void this.load();},wait);
        }
      }catch(_){if(this.valid(c,gen)){this.controller=null;this.snapshot=null;this.render();this.setStatus("Напоминания недоступны. Обнови список.");}}
    }
    render(){
      const g=this.get,ready=this.ready(),gen=this.generation;
      g("reminderCommand").disabled=!ready;g("reminderCommandParse").disabled=!ready;g("reminderText").disabled=!ready;g("reminderDue").disabled=!ready;g("reminderPrepare").disabled=!ready;g("reminderRefresh").disabled=!!this.controller||this.busy;
      const list=g("reminderList");list.replaceChildren();
      if(this.snapshot&&this.snapshot.items.length===0){const p=this.element("p");p.className="muted";p.textContent="Напоминаний пока нет.";list.append(p);}
      for(const row of this.snapshot?.items||[]){
        const el=this.element("article");el.className="task-row";
        const title=this.element("b");title.textContent=row.text;
        const time=this.element("small");time.textContent=localLabel(row.due_at);
        const state=this.element("small");state.textContent=row.status==="queued"&&row.is_due?"Время наступило · ожидает локальный runner":STATUSES[row.status];
        el.append(title,time,state);
        if(row.status==="queued"){
          const cancel=this.element("button");cancel.type="button";cancel.textContent="Отменить";cancel.disabled=!ready;
          cancel.addEventListener("click",()=>{if(this.ready()&&this.generation===gen)this.prepareCancel(row);});el.append(cancel);
        }
        list.append(el);
      }
    }
    prepare(){
      if(!this.ready())return;this.clearPending();
      try{
        const local=this.get("reminderDue").value,value=text(this.get("reminderText").value),due=parseLocal(local,this.now());
        if(this.commandDraft&&(local!==this.commandDraft.local||value!==this.commandDraft.value||due!==this.commandDraft.due))
          throw new Error("Черновик изменился. Разбери команду заново.");
        this.pending={kind:"create",generation:this.generation,value,due,local};
        this.get("reminderConfirmText").textContent=(this.uncertain?UNCERTAIN_CONFIRM:"")+"Напомнить «"+value+"» "+localLabel(due)+" (местное время устройства). UTC: "+due+". Только внутри K-01.";
        this.get("reminderConfirmPanel").hidden=false;this.get("reminderConfirm").disabled=false;
      }catch(e){this.setStatus(e.message);}
    }
    prepareCancel(row){
      if(!this.ready()||!validId(row.id)||row.status!=="queued")return;
      this.clearPending();this.pending={kind:"cancel",id:row.id,generation:this.generation};
      this.get("reminderConfirmText").textContent=(this.uncertain?UNCERTAIN_CONFIRM:"")+"Отменить напоминание «"+row.text+"»? Запись останется в журнале.";
      this.get("reminderConfirmPanel").hidden=false;this.get("reminderConfirm").disabled=false;
    }
    async confirm(){
      if(!this.ready()||!this.pending||this.pending.generation!==this.generation)return;
      const p=this.pending;this.clearPending();
      if(p.kind==="create"){
        try{
          if(text(this.get("reminderText").value)!==p.value||this.get("reminderDue").value!==p.local||parseLocal(p.local,this.now())!==p.due)
            throw new Error("Changed draft");
        }catch(_){this.setStatus("Время или черновик изменились. Проверь заново.");return;}
      }
      this.stopClock();this.busy=true;
      const c=new AbortController(),gen=this.generation;this.controller=c;this.render();this.setStatus("Сохраняю подтверждённое действие…");
      try{
        const response=p.kind==="create"?await this.api("/agent/reminders",{method:"POST",headers:{"Content-Type":"application/json"},
          body:JSON.stringify({text:p.value,due_at:p.due,confirm:true}),signal:c.signal,redirect:"error"},4096):
          await this.api("/agent/tasks/"+encodeURIComponent(p.id),{method:"DELETE",signal:c.signal,redirect:"error"},4096);
        if(!this.valid(c,gen))return;
        if(!response||!validId(response.id)||(p.kind==="create"?(response.tool!=="reminder.local"||response.status!=="queued"||
           response.arguments?.text!==p.value||millis(response.due_at)!==millis(p.due)):(response.id!==p.id||response.status!=="cancelled")))throw new Error("Invalid confirmation");
        this.controller=null;this.busy=false;this.clearCommand(false);this.get("reminderText").value="";this.get("reminderDue").value="";this.onChanged();
        await this.load();
      }catch(error){
        if(!this.valid(c,gen))return;this.controller=null;this.busy=false;this.snapshot=null;
        if(error.status!==422){
          this.uncertain=true;this.clearCommand(false);this.get("reminderText").value="";this.get("reminderDue").value="";
        }
        this.render();
        this.setStatus(error.status===422?"Напоминание не принято. Проверь время и обнови список.":"Результат не подтверждён. Обнови список, прежде чем готовить новое действие.");
      }
    }
  }
  const api={parseLocal,parseCommand,text,validateList,ReminderPanel};
  if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.K01ReminderUI=api;
})(globalThis);
