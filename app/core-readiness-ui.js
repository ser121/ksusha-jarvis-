/* Explicit owner-only local configuration and attempt-counter observation.
   No provider calls, balance estimate, settings mutation or automatic request. */
(function(root){"use strict";
const MAX_RESPONSE=8192;
const MODES={openai_compatible:"OpenAI-совместимый",yandex_payg:"Yandex PAYG",yandex_subscription:"Yandex · подписка",unknown:"Неизвестный"};
const TRANSPORT={literal_loopback:"Локальный loopback",remote:"Удалённый",unverified:"Не подтверждён конфигурацией"};
const CONSENTS={
  generic_remote_data:"Совместимый API · передача данных",
  generic_possible_charges:"Совместимый API · возможные расходы",
  generic_saved_memory:"Совместимый API · передача памяти",
  yandex_payg:"Yandex · PAYG",
  yandex_saved_memory:"Yandex · передача памяти"
};
const exact=(x,keys)=>x&&typeof x==="object"&&!Array.isArray(x)&&Object.keys(x).length===keys.length&&keys.every(k=>Object.hasOwn(x,k));
const bool=x=>typeof x==="boolean";
const integer=(x,min,max)=>Number.isSafeInteger(x)&&x>=min&&x<=max;
const invalid=()=>{throw Error("Invalid CORE readiness response");};
function utcDay(x){
  if(typeof x!=="string"||!/^\d{4}-\d{2}-\d{2}$/.test(x)||x.startsWith("0000-"))return false;
  const n=Date.parse(x+"T00:00:00.000Z");return Number.isFinite(n)&&new Date(n).toISOString().slice(0,10)===x;
}
function validate(data){
  if(!exact(data,["provider_configured","provider_mode","transport","consent_flags","process_attempt_limit","durable_attempt_limit","provider_billing_verified","currency_cap_verified","provider_connectivity_verified"])||
    !bool(data.provider_configured)||!Object.hasOwn(MODES,data.provider_mode)||!Object.hasOwn(TRANSPORT,data.transport)||
    (!data.provider_configured&&data.transport!=="unverified")||
    (data.provider_configured&&(data.provider_mode==="unknown"||data.transport==="unverified"))||
    (data.transport==="literal_loopback"&&data.provider_mode!=="openai_compatible")||
    !exact(data.consent_flags,Object.keys(CONSENTS))||!Object.values(data.consent_flags).every(bool)||
    data.provider_billing_verified!==false||data.currency_cap_verified!==false||data.provider_connectivity_verified!==false)invalid();
  const process=data.process_attempt_limit;
  if(!exact(process,["available","max_attempts","attempts_remaining","window_seconds","max_concurrency","in_flight"])||!bool(process.available))invalid();
  if(process.available){
    if(!integer(process.max_attempts,1,120)||!integer(process.attempts_remaining,0,process.max_attempts)||!integer(process.window_seconds,60,86400)||
      !integer(process.max_concurrency,1,4)||!integer(process.in_flight,0,process.max_concurrency))invalid();
  }else if(["max_attempts","attempts_remaining","window_seconds","max_concurrency","in_flight"].some(k=>process[k]!==null))invalid();
  const durable=data.durable_attempt_limit;
  if(!exact(durable,["selected","available","daily_limit","attempts_remaining","utc_day"])||!bool(durable.selected)||durable.available!==durable.selected)invalid();
  if(durable.available){if(!integer(durable.daily_limit,1,120)||!integer(durable.attempts_remaining,0,durable.daily_limit)||!utcDay(durable.utc_day))invalid();}
  else if(["daily_limit","attempts_remaining","utc_day"].some(k=>durable[k]!==null))invalid();
  return data;
}
const PERSONA_LABELS={tone:{natural:"естественный",warm:"доброжелательный",formal:"деловой"},detail:{balanced:"сбалансированно",brief:"кратко",detailed:"подробно"},grammar:{neutral:"нейтральный",feminine:"женский род"},expression:{plain:"без дополнения",light_humor:"лёгкий юмор",direct:"прямой",playful:"игровой"}};
function validatePersona(data){
  const fields=Object.keys(PERSONA_LABELS);
  if(!exact(data,["status","schema_version",...fields]))invalid();
  if(data.status==="invalid"){
    if(data.schema_version!==null||fields.some(k=>data[k]!==null))invalid();
  }else if(data.status==="default"){
    if(data.schema_version!==0||data.tone!=="natural"||data.detail!=="balanced"||data.grammar!=="neutral"||data.expression!=="plain")invalid();
  }else if(data.status==="configured"){
    if(![1,2].includes(data.schema_version)||fields.some(k=>typeof data[k]!=="string"||!Object.hasOwn(PERSONA_LABELS[k],data[k]))||(data.schema_version===1&&data.expression!=="plain"))invalid();
  }else invalid();
  return data;
}
class PersonaPanel{
  constructor({get,api,active,setTimer,clearTimer}){
    Object.assign(this,{get,api,active,setTimer,clearTimer});this.controller=null;this.timeout=null;
    get("personaCheck").addEventListener("click",()=>void this.check());this.refresh();
  }
  refresh(){this.get("personaCheck").disabled=!this.active()||!!this.controller;}
  clearResult(){this.get("personaResult").textContent="";this.get("personaResult").hidden=true;}
  invalidate(){this.controller?.abort();this.controller=null;if(this.timeout!==null)this.clearTimer(this.timeout);this.timeout=null;}
  close(){this.invalidate();this.clearResult();this.get("personaStatus").textContent="Не проверено. Запрос только вручную.";this.refresh();}
  async check(){
    if(!this.active()||this.controller)return;
    this.invalidate();this.clearResult();const c=new AbortController();this.controller=c;
    const valid=()=>this.active()&&this.controller===c&&!c.signal.aborted;
    this.refresh();this.get("personaStatus").textContent="Проверяю локальные настройки…";
    this.timeout=this.setTimer(()=>{if(this.controller!==c)return;if(!valid()){this.close();return;}this.invalidate();this.clearResult();this.get("personaStatus").textContent="Время проверки истекло. Автоматического повтора нет.";this.refresh();},20000);
    try{
      const p=validatePersona(await this.api("/core/persona",{signal:c.signal,redirect:"error"},1024));
      if(!valid())return;
      if(p.status==="invalid")this.get("personaStatus").textContent="Серверный профиль некорректен. Значения скрыты; проверка и изменение только оператором.";
      else{
        this.get("personaResult").textContent=(p.status==="default"?"Базовый профиль":"Профиль версии "+p.schema_version)+". Тон: "+PERSONA_LABELS.tone[p.tone]+" · Детали: "+PERSONA_LABELS.detail[p.detail]+" · Грамматика: "+PERSONA_LABELS.grammar[p.grammar]+" · Выразительность: "+PERSONA_LABELS.expression[p.expression]+".";
        this.get("personaResult").hidden=false;this.get("personaStatus").textContent="Получены только локальные настройки. Провайдер не вызывался; поведение модели не проверено.";
      }
      this.invalidate();this.refresh();
    }catch(_){if(valid()){this.invalidate();this.clearResult();this.get("personaStatus").textContent="Не удалось подтвердить настройки стиля. Автоматического повтора нет.";this.refresh();}}
    finally{if(this.controller===c&&!valid())this.close();}
  }
}
class CoreReadinessPanel{
  constructor({get,element,api,active,setTimer=root.setTimeout.bind(root),clearTimer=root.clearTimeout.bind(root)}){
    Object.assign(this,{get,element,api,active,setTimer,clearTimer});this.controller=null;this.timeout=null;this.generation=0;
    get("coreReadinessCheck").addEventListener("click",()=>void this.check());
    this.persona=new PersonaPanel({get,api,active,setTimer,clearTimer});
    this.refresh();
  }
  refresh(){this.get("coreReadinessCheck").disabled=!this.active()||!!this.controller;this.persona.refresh();}
  clearResult(){this.get("coreReadinessResult").hidden=true;this.get("coreReadinessProvider").textContent="";this.get("coreReadinessFlags").replaceChildren();this.get("coreReadinessProcess").textContent="";this.get("coreReadinessDurable").textContent="";}
  invalidate(){this.generation++;this.controller?.abort();this.controller=null;if(this.timeout!==null)this.clearTimer(this.timeout);this.timeout=null;}
  close(){this.invalidate();this.clearResult();this.get("coreReadinessStatus").textContent="Не проверено. Запрос только вручную.";this.persona.close();this.refresh();}
  render(data){
    const provider=this.get("coreReadinessProvider");provider.textContent=(data.provider_configured?"Локальная конфигурация модели подтверждена сервером.":"Локальная конфигурация модели не подтверждена.")+
      " Режим: "+MODES[data.provider_mode]+". Транспорт: "+TRANSPORT[data.transport]+".";
    const flags=this.get("coreReadinessFlags");
    for(const [key,label] of Object.entries(CONSENTS)){
      const row=this.element("p"),name=this.element("span"),value=this.element("b");name.textContent=label;value.textContent=data.consent_flags[key]?"Да":"Нет";row.append(name,value);flags.append(row);
    }
    const p=data.process_attempt_limit,d=data.durable_attempt_limit;
    this.get("coreReadinessProcess").textContent=p.available?
      "Осталось "+p.attempts_remaining+" из "+p.max_attempts+" попыток за окно "+p.window_seconds+" с. Активных слотов: "+p.in_flight+" из "+p.max_concurrency+"."+(p.attempts_remaining===0?" Лимит попыток исчерпан.":""):
      "Счётчик процесса недоступен.";
    this.get("coreReadinessDurable").textContent=d.available?
      "Осталось "+d.attempts_remaining+" из "+d.daily_limit+" попыток за день UTC "+d.utc_day+"."+(d.attempts_remaining===0?" Дневной лимит попыток исчерпан.":""):
      "Постоянный счётчик не выбран сервером.";
    this.get("coreReadinessResult").hidden=false;
    this.get("coreReadinessStatus").textContent="Получен локальный снимок конфигурации и счётчиков. Провайдер не вызывался.";
  }
  async check(){
    if(!this.active()||this.controller)return;
    this.invalidate();this.clearResult();const c=new AbortController(),gen=this.generation;this.controller=c;
    const valid=()=>this.active()&&this.controller===c&&this.generation===gen&&!c.signal.aborted;
    this.refresh();this.get("coreReadinessStatus").textContent="Проверяю локальную конфигурацию…";
    this.timeout=this.setTimer(()=>{if(this.controller!==c)return;if(!valid()){this.close();return;}
      this.invalidate();this.clearResult();this.get("coreReadinessStatus").textContent="Истекло время локальной проверки. Автоматического повтора нет.";this.refresh();},20000);
    try{
      const data=await this.api("/core/readiness",{signal:c.signal,redirect:"error"},MAX_RESPONSE);
      if(!valid())return;this.render(validate(data));this.invalidate();this.refresh();
    }catch(error){if(valid()){
      this.invalidate();this.clearResult();this.get("coreReadinessStatus").textContent=error?.status===503?
        "Локальные сведения CORE недоступны на сервере. Это не результат проверки провайдера.":
        "Не удалось подтвердить локальные сведения CORE. Автоматического повтора нет.";
      this.refresh();
    }}finally{if(this.controller===c&&!valid())this.close();}
  }
}
const api={validate,utcDay,CoreReadinessPanel,validatePersona,PersonaPanel};if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.K01CoreReadinessUI=api;})(globalThis);
