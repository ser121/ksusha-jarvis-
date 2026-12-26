(function(root) {
  "use strict";
  const FOLDERS = {
    people: {title: "Сведения и люди", types: ["fact"]},
    projects: {title: "Проекты", types: ["project"]},
    tasks: {title: "Задачи и планы", types: ["task"]},
    ideas: {title: "Решения", types: ["decision"]},
    knowledge: {title: "Предпочтения", types: ["preference"]},
    notes: {title: "Разговоры и события", types: ["conversation_note", "event"]},
  };
  function textValue(value) { return typeof value === "string" ? value : JSON.stringify(value) ?? ""; }
  function memoryItems(records, folder = null, query = "") {
    const terms = query.trim().toLocaleLowerCase("ru").split(/\s+/).filter(Boolean);
    return records.filter(item => {
      if (!item || item.status !== "active" || (folder && !FOLDERS[folder]?.types.includes(item.item_type))) return false;
      const text = [item.title, item.item_key, textValue(item.content)].join(" ").toLocaleLowerCase("ru");
      return terms.every(term => text.includes(term));
    });
  }
  function russianCount(count,one,few,many) {
    if(!Number.isSafeInteger(count)||count<0)return "—";
    const tail=count%100, last=count%10;
    return count+" "+(tail>=11&&tail<=14?many:last===1?one:last>=2&&last<=4?few:many);
  }
  const MEMORY_PAGE_LIMIT=20, MEMORY_PAGE_BYTES=96*1024, MEMORY_PAGE_MAX_OFFSET=100000;
  const MEMORY_TYPES=Object.values(FOLDERS).flatMap(folder=>folder.types);
  const safeInt=n=>Number.isSafeInteger(n)&&n>=0;
  const shortText=(s,max)=>typeof s==="string"&&[...s].length<=max;
  function validateMemoryPage(data,folder,offset,limit=MEMORY_PAGE_LIMIT){
    const exactKeys=(value,keys)=>value&&typeof value==="object"&&!Array.isArray(value)&&Object.keys(value).length===keys.length&&keys.every(k=>Object.hasOwn(value,k));
    const fail=()=>{throw new Error("Некорректная страница памяти.");};
    if(!exactKeys(data,["folder","offset","limit","total_active","counts","page_total","scanned","omitted","next_offset","pagination_limited","items"])||
      !safeInt(offset)||offset>MEMORY_PAGE_MAX_OFFSET||!safeInt(limit)||limit<1||limit>MEMORY_PAGE_LIMIT||
      data.folder!==folder||data.offset!==offset||data.limit!==limit||
      !(folder==="all"||Object.hasOwn(FOLDERS,folder))||!safeInt(data.total_active)||
      !data.counts||typeof data.counts!=="object"||Object.keys(data.counts).length!==MEMORY_TYPES.length||
      !MEMORY_TYPES.every(t=>Object.hasOwn(data.counts,t)&&safeInt(data.counts[t]))||
      !safeInt(data.page_total)||!safeInt(data.scanned)||data.scanned>limit||
      !safeInt(data.omitted)||!Array.isArray(data.items)||data.items.length+data.omitted!==data.scanned||
      typeof data.pagination_limited!=="boolean")fail();
    const total=MEMORY_TYPES.reduce((sum,t)=>sum+data.counts[t],0);
    const types=folder==="all"?MEMORY_TYPES:FOLDERS[folder].types,pageTotal=types.reduce((sum,t)=>sum+data.counts[t],0);
    if(!safeInt(total)||total!==data.total_active||pageTotal!==data.page_total||
      data.scanned!==Math.min(limit,Math.max(0,pageTotal-offset)))fail();
    const next=offset+data.scanned;
    const more=data.scanned>0&&next<pageTotal;
    if(data.next_offset!==(more&&next<=MEMORY_PAGE_MAX_OFFSET?next:null)||
      data.pagination_limited!==(more&&next>MEMORY_PAGE_MAX_OFFSET))fail();
    const seen=new Set(),shown=Object.fromEntries(types.map(t=>[t,0]));
    for(const item of data.items){
      if(!exactKeys(item,["id","item_type","status","title","item_key","content","valid_until","preview_truncated"])||!shortText(item.id,128)||!/^[-!#$&'()*+,.:;=@_~a-zA-Z0-9]+$/.test(item.id)||
        [".",".."].includes(item.id)||seen.has(item.id)||item.status!=="active"||
        !types.includes(item.item_type)||!shortText(item.title,160)||!shortText(item.content,320)||
        !(item.item_key===null||shortText(item.item_key,80))||
        !(item.valid_until===null||shortText(item.valid_until,64))||
        typeof item.preview_truncated!=="boolean")fail();
      seen.add(item.id);shown[item.item_type]++;if(shown[item.item_type]>data.counts[item.item_type])fail();
    }
    return data;
  }
  async function boundedJson(response,maxBytes,signal){
    const length=response.headers?.get?.("content-length");
    if(length!==null&&length!==undefined&&(!/^\d+$/.test(length)||Number(length)>maxBytes)){
      try{await response.body?.cancel?.();}catch(_){}
      throw new Error("Ответ памяти превышает допустимый объём.");
    }
    if(!response.body?.getReader)throw new Error("Ограниченная загрузка недоступна.");
    const reader=response.body.getReader(),chunks=[];let total=0,complete=false;
    const abort=()=>{try{void Promise.resolve(reader.cancel()).catch(()=>{});}catch(_){}};
    signal?.addEventListener?.("abort",abort,{once:true});
    try{
      while(!signal?.aborted){
        const {done,value}=await reader.read();
        if(done){complete=true;break;}
        if(!(value instanceof Uint8Array)||total+value.byteLength>maxBytes)throw new Error("Ответ памяти превышает допустимый объём.");
        total+=value.byteLength;chunks.push(value);
      }
      if(!complete||signal?.aborted)throw new Error("Загрузка отменена.");
      const bytes=new Uint8Array(total);let at=0;
      for(const part of chunks){bytes.set(part,at);at+=part.byteLength;}
      try{return JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes));}
      catch(_){throw new Error("Некорректный ответ памяти.");}
    }finally{
      signal?.removeEventListener?.("abort",abort);
      if(!complete){try{await reader.cancel();}catch(_){}}
      reader.releaseLock?.();
    }
  }
  function folderCount(page,folder){return FOLDERS[folder].types.reduce((sum,t)=>sum+page.counts[t],0);}
  function chatPayload(message, history, presentationMode="configured"){
    if(presentationMode!=="configured"&&presentationMode!=="neutral")throw new Error("Некорректный режим общения.");
    // Retain a contiguous suffix of whole previous turns, never silently
    // cut the current message. Leave headroom for server-owned context.
    const maxWire=24*1024, encoder=new TextEncoder();
    const valid=text=>typeof text==="string"&&text.length>0&&[...text].length<=10000&&
      !/[\uD800-\uDFFF]/u.test(text);
    if(!valid(message))throw new Error("Сообщение слишком большое или некорректное.");
    let selected=[],wire=JSON.stringify({message,history:selected,...(presentationMode==="neutral"?{presentation_mode:"neutral"}:{})});
    if(encoder.encode(wire).length>maxWire)throw new Error("Сообщение превышает допустимый объём.");
    for(let i=history.length-2;i>=0&&selected.length<20;i-=2){
      const user=history[i], assistant=history[i+1];
      if(user?.role!=="user"||assistant?.role!=="assistant"||!valid(user.content)||!valid(assistant.content))break;
      const next=[{role:"user",content:user.content},{role:"assistant",content:assistant.content},...selected];
      const candidate=JSON.stringify({message,history:next,...(presentationMode==="neutral"?{presentation_mode:"neutral"}:{})});
      if(encoder.encode(candidate).length>maxWire)break;
      selected=next;wire=candidate;
    }
    return wire;
  }
  const CHAT_RESPONSE_BYTES=96*1024;
  function chatFailureText(reason){
    const uncertain=" Запрос мог быть обработан, а попытка или квота — использована. Автоматического повтора нет.";
    switch(reason){
      case "local":return "Проверь формат и длину сообщения. Оно не отправлено. Автоматического повтора нет.";
      case 422:return "Сервер не принял формат или объём запроса. Проверь сообщение."+uncertain;
      case 429:return "Ядро занято или достигнут лимит попыток. Проверь состояние CORE и квоту."+uncertain;
      case 503:return "Ядро временно недоступно или не настроено. Проверь состояние CORE."+uncertain;
      case 502:return "Модель не вернула подтверждённый ответ."+uncertain;
      case 504:return "Время ожидания ответа модели истекло."+uncertain;
      case "interrupted":return "Ожидание прервано на устройстве. Серверное выполнение не подтверждено."+uncertain;
      case "response":return "Сервер не подтвердил корректный ответ."+uncertain;
      default:return "Не удалось получить подтверждённый ответ. Проверь связь."+uncertain;
    }
  }
  function validateChatAnswer(data){
    const answer=data?.answer;
    if(!data||typeof data!=="object"||Array.isArray(data)||data.status!=="success"||
       typeof answer!=="string"||!answer.trim()||[...answer].length>10000||
       /[\uD800-\uDFFF]/u.test(answer)||new TextEncoder().encode(answer).length>40*1024)return null;
    return answer;
  }
  class SessionGate {
    constructor() { this.epoch = 0; this.active = false; this.controller = null; }
    start() { this.end(); this.active = true; this.controller = new AbortController(); return this.epoch; }
    end() { this.active = false; this.epoch++; this.controller?.abort(); this.controller = null; }
    snapshot() { return {epoch: this.epoch, signal: this.controller?.signal}; }
    valid(epoch) { return this.active && this.epoch === epoch; }
  }
  const taskLabels = {queued: "В очереди", running: "Выполняется", succeeded: "Завершено", failed: "Ошибка", cancelled: "Отменено"};
  const moduleApi = {FOLDERS, textValue, memoryItems, russianCount, SessionGate, taskLabels, MEMORY_PAGE_LIMIT,MEMORY_PAGE_BYTES,MEMORY_PAGE_MAX_OFFSET,validateMemoryPage,boundedJson,folderCount,chatPayload,CHAT_RESPONSE_BYTES,chatFailureText,validateChatAnswer};
  if (typeof module !== "undefined" && module.exports) module.exports = moduleApi;
  else root.K01UI = moduleApi;
})(globalThis);
