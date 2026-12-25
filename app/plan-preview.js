/* Owner-only ephemeral draft preview. This module has no execution or enqueue operation. */
(function(root){"use strict";
const MAX_STEPS=8,MAX_BODY=24*1024,MAX_RESPONSE=32*1024,MAX_ARTIFACT=MAX_BODY+512,TOOLS=["clock.now","memory.search_count"];
const STEPS=Array.from({length:MAX_STEPS},(_,i)=>"step"+(i+1));
const LABELS={"clock.now":"Текущее время","memory.search_count":"Количество совпадений памяти"};
const exact=(x,keys)=>x&&typeof x==="object"&&!Array.isArray(x)&&Object.keys(x).length===keys.length&&keys.every(k=>Object.hasOwn(x,k));
const uuid=x=>typeof x==="string"&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(x);
const fail=message=>{throw Error(message);};
function localTime(value){
  const m=typeof value==="string"&&/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(value);
  if(!m)fail("Выбери дату и время каждого шага.");
  const [y,mo,d,h,min]=m.slice(1).map(Number);
  const same=t=>t.getFullYear()===y&&t.getMonth()===mo-1&&t.getDate()===d&&t.getHours()===h&&t.getMinutes()===min;
  const stamp=new Date(y,mo-1,d,h,min,0,0);
  if(y<1000||!Number.isFinite(stamp.getTime())||!same(stamp))fail("Недействительное местное время.");
  // Reject ambiguous fall-back local time rather than arbitrarily selecting one offset.
  for(const delta of [-86400000,86400000]){
    const offset=new Date(stamp.getTime()+delta).getTimezoneOffset()-stamp.getTimezoneOffset();
    if(offset&&same(new Date(stamp.getTime()+offset*60000)))fail("Неоднозначное местное время при переводе часов. Выбери другое.");
  }
  const iso=stamp.toISOString();
  if(!/^\d{4}-/.test(iso))fail("Время UTC вне допустимого диапазона.");
  return iso.replace(".000Z",".000000+00:00");
}
function queryText(value){
  if(typeof value!=="string")fail("Введи запрос памяти.");
  const q=value.replace(/^[\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+|[\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+$/gu,"");
  if(!q||[...q].length>160||new TextEncoder().encode(q).length>640||/[\u0000-\u001f\u007f\uD800-\uDFFF]/u.test(q))fail("Запрос: от 1 до 160 символов, без управляющих символов.");
  return q;
}
function build(planId,rows){
  if(!uuid(planId)||!Array.isArray(rows)||rows.length<1||rows.length>MAX_STEPS)fail("Недействительный черновик.");
  const ids=new Set(rows.map(r=>r.id));
  if(ids.size!==rows.length||[...ids].some(id=>!STEPS.includes(id)))fail("Недействительные ID шагов.");
  const steps=rows.map(r=>{
    if(!TOOLS.includes(r.tool)||![0,1,2].includes(r.priority)||!Array.isArray(r.parents)||r.parents.length>=MAX_STEPS||
      new Set(r.parents).size!==r.parents.length||r.parents.some(id=>id===r.id||!ids.has(id)))fail("Проверь инструменты, приоритеты и зависимости.");
    return {id:r.id,tool:r.tool,arguments:r.tool==="clock.now"?{}:{query:queryText(r.query)},due_at:localTime(r.due),priority:r.priority,predecessor_ids:[...r.parents].sort()};
  }).sort((a,b)=>a.id<b.id?-1:a.id>b.id?1:0);
  const draft={format_version:1,plan_id:planId,steps};
  topology(draft);
  if(new TextEncoder().encode(JSON.stringify(draft)).length>MAX_BODY)fail("Черновик слишком большой.");
  return draft;
}
function topology(draft){
  const remaining=new Map(draft.steps.map(s=>[s.id,s])),earliest={},order=[];
  while(remaining.size){
    const id=[...remaining.keys()].sort().find(name=>remaining.get(name).predecessor_ids.every(p=>Object.hasOwn(earliest,p)));
    if(!id)fail("Циклические зависимости: убери замкнутую цепочку.");
    const s=remaining.get(id);remaining.delete(id);order.push(id);
    earliest[id]=[s.due_at,...s.predecessor_ids.map(p=>earliest[p])].sort().at(-1);
  }
  return {order,earliest};
}
function asciiCanonical(value){
  const ordered=x=>Array.isArray(x)?x.map(ordered):x&&typeof x==="object"?Object.fromEntries(Object.keys(x).sort().map(k=>[k,ordered(x[k])])):x;
  return JSON.stringify(ordered(value)).replace(/[\u007f-\uffff]/g,c=>"\\u"+c.charCodeAt(0).toString(16).padStart(4,"0"));
}
async function validated(data,draft,subtle){
  const bad=()=>fail("Некорректный ответ проверки черновика.");
  if(!exact(data,["status","enqueued","plan_enqueue_supported","intent_sha256","draft","topological_order","earliest_eligible_at"])||
    data.status!=="validated_draft"||data.enqueued!==false||data.plan_enqueue_supported!==false||
    typeof data.intent_sha256!=="string"||! /^[0-9a-f]{64}$/.test(data.intent_sha256)||!subtle)bad();
  if(!exact(data.draft,["format_version","plan_id","steps"])||!Array.isArray(data.draft.steps)||data.draft.steps.length!==draft.steps.length)bad();
  // Compare exact canonical normalized owner input, including every field and ordered array.
  if(asciiCanonical(data.draft)!==asciiCanonical(draft))bad();
  const expected=topology(draft);
  if(!Array.isArray(data.topological_order)||JSON.stringify(data.topological_order)!==JSON.stringify(expected.order)||
    !exact(data.earliest_eligible_at,expected.order)||expected.order.some(id=>data.earliest_eligible_at[id]!==expected.earliest[id]))bad();
  const digest=Array.from(new Uint8Array(await subtle.digest("SHA-256",new TextEncoder().encode(asciiCanonical(draft)))),n=>n.toString(16).padStart(2,"0")).join("");
  if(digest!==data.intent_sha256)bad();
  // Exact canonical transport, generated only from the verified owner draft.
  const artifact=asciiCanonical({artifact_version:1,kind:"k01-plan-draft",intent_sha256:digest,draft})+"\n";
  if(new TextEncoder().encode(artifact).length>MAX_ARTIFACT)bad();
  return {draft,order:expected.order,earliest:expected.earliest,digest,artifact};
}
function downloadLocal(text,filename,target,element){
  if(typeof root.Blob!=="function"||typeof root.URL?.createObjectURL!=="function"||
     typeof root.URL?.revokeObjectURL!=="function")fail("Скачивание файла недоступно.");
  const url=root.URL.createObjectURL(new root.Blob([text],{type:"application/json;charset=utf-8"}));
  let link;
  try{link=element("a");link.href=url;link.download=filename;link.hidden=true;target.append(link);link.click();}
  finally{try{link?.remove();}finally{root.setTimeout(()=>root.URL.revokeObjectURL(url),1000);}}
}
class PlanPreview{
  constructor({get,element,api,active,crypto,setTimer=root.setTimeout.bind(root),clearTimer=root.clearTimeout.bind(root),downloadArtifact=null}){
    Object.assign(this,{get,element,api,active,crypto,setTimer,clearTimer});this.downloadArtifact=downloadArtifact||((text,name,target)=>downloadLocal(text,name,target,element));this.opened=false;this.generation=0;this.controller=null;this.timeout=null;this.planId=null;this.rows=[];
    const bind=(id,fn)=>get(id).addEventListener("click",fn);
    bind("planPreviewOpen",()=>this.open());bind("planPreviewClose",()=>this.close());
    bind("planPreviewAdd",()=>{if(!this.opened||!this.active()||this.rows.length>=MAX_STEPS)return;this.invalidate();this.add();this.render();});
    bind("planPreviewSubmit",()=>void this.submit());
  }
  status(text){this.get("planPreviewStatus").textContent=text;}
  invalidate(message="Черновик изменён; для результата нужна новая проверка."){
    this.generation++;this.controller?.abort();this.controller=null;if(this.timeout!==null)this.clearTimer(this.timeout);this.timeout=null;
    this.get("planPreviewResult").replaceChildren();this.get("planPreviewResult").hidden=true;
    this.get("planPreviewSubmit").disabled=!this.opened||!this.active();
    this.status(message);
  }
  close(){
    this.opened=false;this.invalidate("");this.rows=[];this.planId=null;
    this.get("planPreviewRows").replaceChildren();this.get("planPreviewId").textContent="";
    this.get("planPreviewPanel").hidden=true;this.get("planPreviewOpen").setAttribute("aria-expanded","false");
  }
  open(){
    if(!this.active()||this.opened)return;
    if(typeof this.crypto?.randomUUID!=="function"||!this.crypto?.subtle){this.get("planPreviewNotice").textContent="Безопасное локальное создание и проверка ID недоступны в этом браузере.";return;}
    let id;try{id=this.crypto.randomUUID();}catch(_){}if(!uuid(id)){this.get("planPreviewNotice").textContent="Не удалось создать ID черновика.";return;}
    this.opened=true;this.planId=id;this.rows=[];this.add();this.get("planPreviewPanel").hidden=false;
    this.get("planPreviewOpen").setAttribute("aria-expanded","true");this.get("planPreviewNotice").textContent="";
    this.get("planPreviewId").textContent=id;this.invalidate("Заполни шаги. Запуск и добавление в очередь не предусмотрены.");this.render();
  }
  add(){const id=STEPS.find(s=>!this.rows.some(r=>r.id===s));if(id)this.rows.push({id,tool:"clock.now",priority:0,due:"",query:"",parents:[]});}
  render(){
    const target=this.get("planPreviewRows");target.replaceChildren();this.get("planPreviewAdd").disabled=this.rows.length>=MAX_STEPS;
    const field=(parent,label,el,id)=>{const l=this.element("label");l.textContent=label;l.htmlFor=id;el.id=id;parent.append(l,el);return el;};
    const options=(select,values)=>{for(const [value,name] of values){const el=this.element("option");el.value=value;el.textContent=name;select.append(el);}return select;};
    for(const row of this.rows){
      const section=this.element("fieldset");section.className="plan-step";const legend=this.element("legend");legend.textContent="Шаг "+row.id;section.append(legend);
      const tool=field(section,"Инструмент",options(this.element("select"),TOOLS.map(t=>[t,LABELS[t]])),row.id+"-tool");tool.value=row.tool;
      tool.addEventListener("change",()=>{if(!this.opened||!this.active())return;row.tool=tool.value;row.query="";this.invalidate();this.render();});
      if(row.tool==="memory.search_count"){
        const q=field(section,"Запрос (до 160 символов)",this.element("input"),row.id+"-query");q.type="text";q.autocomplete="off";q.maxLength=320;q.value=row.query;
        q.addEventListener("input",()=>{row.query=q.value;this.invalidate();});
      }
      const priority=field(section,"Приоритет",options(this.element("select"),[["0","Обычный"],["1","Повышенный"],["2","Высокий"]]),row.id+"-priority");
      priority.value=String(row.priority);priority.addEventListener("change",()=>{row.priority=Number(priority.value);this.invalidate();});
      const due=field(section,"Не раньше (местное время устройства)",this.element("input"),row.id+"-due");due.type="datetime-local";due.value=row.due;due.step="60";
      const utc=this.element("small");utc.className="muted";
      const updateUTC=()=>{try{row.utc=localTime(row.due);utc.textContent="UTC: "+row.utc;}catch(_){row.utc=null;utc.textContent=row.due?"UTC: недействительное или неоднозначное время.":"UTC: выбери время.";}};updateUTC();section.append(utc);
      const updateDue=()=>{if(!this.opened||!this.active())return;row.due=due.value;this.invalidate();updateUTC();};due.addEventListener("input",updateDue);due.addEventListener("change",updateDue);
      const deps=this.element("div");deps.className="plan-deps";const depTitle=this.element("p");depTitle.textContent="Предшествующие шаги";deps.append(depTitle);
      for(const other of this.rows.filter(r=>r!==row)){
        const box=this.element("input");box.type="checkbox";box.checked=row.parents.includes(other.id);box.id=row.id+"-after-"+other.id;
        const label=this.element("label");label.htmlFor=box.id;label.append(box,this.element("span"));label.children[1].textContent=other.id;
        box.addEventListener("change",()=>{row.parents=box.checked?[...row.parents,other.id]:row.parents.filter(id=>id!==other.id);this.invalidate();});
        deps.append(label);
      }
      section.append(deps);const remove=this.element("button");remove.type="button";remove.textContent="Удалить "+row.id;remove.disabled=this.rows.length<=1;
      remove.addEventListener("click",()=>{if(!this.opened||!this.active()||this.rows.length<=1)return;this.rows=this.rows.filter(r=>r!==row);for(const r of this.rows)r.parents=r.parents.filter(id=>id!==row.id);this.invalidate();this.render();});
      section.append(remove);target.append(section);
    }
  }
  async submit(){
    if(!this.opened||!this.active()||this.controller)return;
    this.invalidate("");let draft;try{draft=build(this.planId,this.rows);if(this.rows.some(r=>r.utc!==localTime(r.due))){this.render();this.status("Изменилось преобразование местного времени. Проверь UTC и нажми проверку ещё раз.");return;}}catch(e){this.status(e.message);return;}
    const c=new AbortController(),gen=this.generation;this.controller=c;
    const valid=()=>this.active()&&this.opened&&this.generation===gen&&this.controller===c&&!c.signal.aborted;
    this.get("planPreviewSubmit").disabled=true;this.status("Проверяю черновик на сервере…");
    this.timeout=this.setTimer(()=>{if(valid())this.invalidate("Проверка вышла за предел 20 секунд. Автоматического повтора не будет.");},20000);
    try{
      const data=await this.api("/agent/plans/preview",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(draft),signal:c.signal,redirect:"error"},MAX_RESPONSE);
      if(!valid())return;
      const out=await validated(data,draft,this.crypto.subtle);if(!valid())return;
      this.controller=null;if(this.timeout!==null)this.clearTimer(this.timeout);this.timeout=null;this.get("planPreviewSubmit").disabled=false;
      const result=this.get("planPreviewResult"),heading=this.element("h3");heading.textContent="Проверенный черновик · не поставлен в очередь";
      const order=this.element("p");order.textContent="Топологический порядок: "+out.order.join(" → ");
      const digest=this.element("p");digest.className="plan-hash";digest.textContent="SHA-256: "+out.digest;
      const steps=this.element("div");
      for(const step of out.draft.steps){
        const row=this.element("article");row.className="folder-item";const t=this.element("b");t.textContent=step.id+" · "+LABELS[step.tool];
        const facts=this.element("p");facts.className="plan-hash";facts.textContent="Приоритет "+step.priority+" · после: "+(step.predecessor_ids.join(", ")||"нет")+"\nUTC: "+step.due_at+"\nСамая ранняя возможность: "+out.earliest[step.id];
        row.append(t,facts);if(step.tool==="memory.search_count"){const arg=this.element("p");arg.textContent="Запрос: "+step.arguments.query;row.append(arg);}steps.append(row);
      }
      const exportButton=this.element("button");exportButton.type="button";exportButton.textContent="Скачать проверенный черновик";
      const exportWarning=this.element("p");exportWarning.className="muted";
      exportWarning.textContent="Файл — открытый JSON без шифрования, содержит введённый запрос памяти, если он есть. Храни его локально. При офлайн-проверке сравни SHA-256 с показанным здесь.";
      exportButton.addEventListener("click",()=>{
        if(!this.active()||!this.opened||this.generation!==gen||this.controller||result.hidden||this.planId!==out.draft.plan_id)return;
        try{this.downloadArtifact(out.artifact,"k01-plan-"+out.draft.plan_id+".json",result);
          this.status("Запрошено скачивание проверенного черновика. Ничего не поставлено в очередь.");}
        catch(_){this.status("Не удалось скачать файл. Черновик не отправлен и не запущен.");}
      });
      result.replaceChildren(heading,order,digest,steps,exportWarning,exportButton);result.hidden=false;this.status("Сервер подтвердил черновик. Ничего не запущено.");
    }catch(_){if(valid()){this.controller=null;if(this.timeout!==null)this.clearTimer(this.timeout);this.timeout=null;this.get("planPreviewSubmit").disabled=false;this.status("Проверка не подтверждена. Никакой автоматической повторной отправки.");}}
  }
}
const api={localTime,queryText,build,topology,asciiCanonical,validated,PlanPreview};if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.K01PlanPreview=api;})(globalThis);
