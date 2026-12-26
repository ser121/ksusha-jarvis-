/* Explicit, owner-scoped record relations. No inferred relations or automatic writes. */
(function(root){
  "use strict";
  const ui=typeof module!=="undefined"&&module.exports?require("./ui-state.js"):root.K01UI;
  const LIMIT=20,MAX_OFFSET=100000,BYTES=96*1024;
  const TYPES={fact:"Сведения",event:"Событие",preference:"Предпочтение",decision:"Решение",task:"Задача",project:"Проект",conversation_note:"Разговор"};
  const exact=(x,keys)=>x&&typeof x==="object"&&!Array.isArray(x)&&Object.keys(x).length===keys.length&&keys.every(k=>Object.hasOwn(x,k));
  const int=x=>Number.isSafeInteger(x)&&x>=0;
  const str=(s,max)=>typeof s==="string"&&[...s].length<=max&&!/[\uD800-\uDFFF]/u.test(s);
  const rec=x=>str(x,128)&&![".",".."].includes(x)&&/^[-!#$&'()*+,.:;=@_~a-zA-Z0-9]+$/.test(x);
  const uuid=x=>typeof x==="string"&&/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/.test(x);
  const fields=["id","item_a","item_b","status","revision","created_at","updated_at"];
  function row(x,preview=false){
    return exact(x,preview?[...fields,"related_id","related_type","related_title"]:fields)&&
      uuid(x.id)&&rec(x.item_a)&&rec(x.item_b)&&x.item_a<x.item_b&&
      ["active","archived"].includes(x.status)&&int(x.revision)&&
      x.revision%2===(x.status==="active"?0:1)&&str(x.created_at,64)&&!!x.created_at&&str(x.updated_at,64)&&!!x.updated_at;
  }
  function validatePage(x,id,status,offset){
    const fail=()=>{throw new Error("Некорректная страница связей.");};
    if(!rec(id)||!["active","archived"].includes(status)||!int(offset)||offset>MAX_OFFSET||
      !exact(x,["total","offset","limit","items","omitted","scanned","next_offset","pagination_limited","item_id","status"])||
      x.item_id!==id||x.status!==status||x.offset!==offset||x.limit!==LIMIT||!int(x.total)||x.total>2000||
      x.scanned!==Math.min(LIMIT,Math.max(0,x.total-offset))||!int(x.omitted)||!Array.isArray(x.items)||x.items.length+x.omitted!==x.scanned)fail();
    const next=offset+x.scanned,more=x.scanned>0&&next<x.total;
    if(x.next_offset!==(more&&next<=MAX_OFFSET?next:null)||x.pagination_limited!==(more&&next>MAX_OFFSET))fail();
    const ids=new Set(),ends=new Set();
    for(const r of x.items){
      if(!row(r,true)||r.status!==status||!(r.item_a===id||r.item_b===id)||r.related_id!==(r.item_a===id?r.item_b:r.item_a)||
        !Object.hasOwn(TYPES,r.related_type)||!str(r.related_title,160)||ids.has(r.id)||ends.has(r.related_id))fail();
      ids.add(r.id);ends.add(r.related_id);
    }
    return x;
  }
  function validateResult(p,x){
    if(!row(x)||x.item_a!==p.a||x.item_b!==p.b||x.status!==p.status||x.revision!==p.revision||
      (p.id!==null&&p.id!==x.id))throw new Error("Неподтверждённое изменение связи.");
    return x;
  }
  class LinksPanel{
    constructor({get,element,api,active,openEdit,onMutating=()=>{}}){
      Object.assign(this,{get,element,api,active,openEdit,onMutating});this.generation=0;this.controller=null;this.selection=null;
      const bind=(id,fn)=>get(id).addEventListener("click",fn);
      bind("linksClose",()=>this.close());bind("linksRefresh",()=>this.reload());
      bind("linksActive",()=>this.switchStatus("active"));bind("linksArchived",()=>this.switchStatus("archived"));
      bind("linksPrev",()=>this.turn(-1,false));bind("linksNext",()=>this.turn(1,false));
      bind("linksChoose",()=>{if(this.ready())void this.loadPicker(0);});
      bind("linksPickerClose",()=>{if(this.ready())this.clearPicker();});
      bind("linksPickerPrev",()=>this.turn(-1,true));bind("linksPickerNext",()=>this.turn(1,true));
      bind("linksCancel",()=>this.clearDraft());bind("linksConfirm",()=>void this.confirm());
    }
    current(){return !!this.selection&&this.active(this.selection);}
    ready(){return this.current()&&this.enabled&&!this.controller&&!this.blocked&&!!this.page;}
    valid(c,g){return this.current()&&this.controller===c&&this.generation===g&&!c.signal.aborted;}
    status(t){this.get("linksStatus").textContent=t;}
    clearDraft(){this.pending=null;this.get("linksConfirmPanel").hidden=true;this.get("linksConfirmText").textContent="";this.get("linksConfirm").disabled=true;}
    clearPicker(){this.picker=null;this.get("linksPicker").hidden=true;this.get("linksPickerList").replaceChildren();this.get("linksPickerStatus").textContent="";this.clearDraft();}
    close(){
      this.controller?.abort();this.controller=null;this.generation++;this.selection=null;this.enabled=false;this.blocked=false;this.page=null;
      this.clearPicker();this.get("linksList").replaceChildren();this.get("linksPanel").hidden=true;this.get("linksControls").hidden=true;
      this.get("linksSource").textContent="";this.status("");
    }
    async open(selection){
      if(!this.active(selection)||!rec(selection.id)||!selection.record)return;
      this.close();this.selection=selection;this.kind="active";this.get("linksPanel").hidden=false;
      this.get("linksSource").textContent=selection.record.title;this.status("Проверяю доступность связей…");this.get("linksPanel").scrollIntoView?.({block:"start"});
      const c=new AbortController(),g=++this.generation;this.controller=c;
      try{
        const data=await this.api("/v2/memory/links/capabilities",{signal:c.signal,redirect:"error"},4096);
        if(!this.valid(c,g))return;
        if(!exact(data,["enabled","migration_required"])||typeof data.enabled!=="boolean"||data.migration_required!==!data.enabled)throw new Error("Invalid capability");
        this.controller=null;
        if(!data.enabled){this.status("Связи не включены для этой базы. Нужна отдельно согласованная staging-миграция v3. Записи доступны как раньше.");return;}
        this.enabled=true;this.get("linksControls").hidden=false;await this.load(0);
      }catch(_){if(this.valid(c,g)){this.controller=null;this.status("Не удалось проверить связи. Закрой раздел и открой заново.");}}
    }
    reload(){if(this.current()&&this.enabled&&!this.controller)void this.load(this.page?.offset??0);}
    switchStatus(kind){if(this.current()&&this.enabled&&!this.controller&&kind!==this.kind){this.kind=kind;void this.load(0);}}
    async load(offset,notice=""){
      if(!this.current()||!this.enabled||this.controller)return;
      this.clearPicker();this.page=null;this.blocked=false;const c=new AbortController(),g=++this.generation;this.controller=c;
      this.render();this.status("Загрузка связей…");
      const id=this.selection.id,kind=this.kind;
      try{
        const data=await this.api("/v2/memory/links?item_id="+encodeURIComponent(id)+"&status="+kind+"&offset="+offset+"&limit="+LIMIT,{signal:c.signal,redirect:"error"},BYTES);
        if(!this.valid(c,g))return;
        this.page=validatePage(data,id,kind,offset);this.controller=null;this.render();
        this.status(notice+(notice?" · ":"")+"Связей: "+data.total+(data.omitted?" · часть недоступна на странице.":"."));
      }catch(_){if(this.valid(c,g)){this.controller=null;this.blocked=true;this.render();this.status("Не удалось загрузить связи. Обнови вручную.");}}
    }
    async loadPicker(offset){
      if(!this.ready())return;
      this.clearPicker();this.get("linksPicker").hidden=false;
      const c=new AbortController(),g=++this.generation;this.controller=c;this.render();
      this.get("linksPickerStatus").textContent="Загружаю страницу активных записей…";
      try{
        const data=await this.api("/v2/memory/page?folder=all&offset="+offset+"&limit="+LIMIT,{signal:c.signal,redirect:"error"},BYTES);
        if(!this.valid(c,g))return;
        this.picker=ui.validateMemoryPage(data,"all",offset);this.controller=null;this.render();
        this.get("linksPickerStatus").textContent="Активных записей: "+data.total_active+" · страница "+(data.scanned?data.offset+1:0)+"–"+(data.offset+data.scanned)+(data.omitted?" · часть недоступна на странице.":".")+(data.pagination_limited?" Предел страниц достигнут.":"");
      }catch(_){if(this.valid(c,g)){this.controller=null;this.render();this.get("linksPickerStatus").textContent="Страница недоступна. Закрой выбор и попробуй снова.";}}
    }
    turn(dir,picker){
      if(!this.ready())return;const p=picker?this.picker:this.page;if(!p)return;
      const offset=dir<0?(p.offset?Math.max(0,p.offset-LIMIT):null):p.next_offset;
      if(offset!==null)void(picker?this.loadPicker(offset):this.load(offset));
    }
    render(){
      const get=this.get,ready=this.ready(),g=this.generation;
      const button=(label,fn)=>{const b=this.element("button");b.type="button";b.textContent=label;b.disabled=!ready;b.addEventListener("click",()=>{if(this.ready()&&this.generation===g)fn();});return b;};
      const article=(title,kind)=>{const a=this.element("article"),b=this.element("b"),small=this.element("small");a.className="folder-item";b.textContent=title||"Запись";small.textContent=kind;a.append(b,small);return a;};
      get("linksActive").disabled=!!this.controller||this.kind==="active";get("linksArchived").disabled=!!this.controller||this.kind==="archived";
      get("linksRefresh").disabled=!!this.controller;get("linksChoose").disabled=!ready;
      get("linksList").replaceChildren();get("linksPickerList").replaceChildren();
      get("linksPrev").disabled=!ready||!this.page?.offset;get("linksNext").disabled=!ready||this.page?.next_offset==null;
      get("linksPickerPrev").disabled=!ready||!this.picker?.offset;get("linksPickerNext").disabled=!ready||this.picker?.next_offset==null;
      get("linksPickerClose").disabled=!ready;
      for(const r of this.page?.items??[]){
        const a=article(r.related_title,TYPES[r.related_type]+" · версия связи "+r.revision);
        const controls=this.element("div");controls.className="control-row";
        controls.append(button("Открыть запись",()=>this.openEdit(r.related_id)),
          button(r.status==="active"?"Архивировать связь":"Восстановить связь",()=>this.prepareStatus(r)));
        a.append(controls);get("linksList").append(a);
      }
      for(const r of this.picker?.items??[]){
        if(r.id===this.selection.id)continue;
        const a=article(r.title,TYPES[r.item_type]);
        const detail=this.element("small");detail.textContent=r.content+(r.preview_truncated?" … (предпросмотр сокращён)":"");
        const controls=this.element("div");controls.className="control-row";controls.append(button("Выбрать связь",()=>this.prepareCreate(r)));a.append(detail,controls);get("linksPickerList").append(a);
      }
      if(this.page&&!this.page.items.length){const p=this.element("p");p.className="muted";p.textContent=this.page.total?"На этой странице связи не показаны.":"Связей этого статуса пока нет.";get("linksList").append(p);}
      if(this.picker&&!this.picker.items.some(r=>r.id!==this.selection.id)){const p=this.element("p");p.className="muted";p.textContent="На этой странице нет других доступных записей.";get("linksPickerList").append(p);}
    }
    prepareCreate(r){
      if(!this.ready()||!this.picker?.items.includes(r)||r.id===this.selection.id)return;
      const [a,b]=[this.selection.id,r.id].sort();
      this.prepare({a,b,id:null,status:"active",revision:0,body:{item_a:a,item_b:b,confirm:true}},"Связать «"+this.selection.record.title+"» ↔ «"+r.title+"»?");
    }
    prepareStatus(r){
      if(!this.ready()||!this.page.items.includes(r))return;
      const status=r.status==="active"?"archived":"active";
      this.clearPicker();
      this.prepare({a:r.item_a,b:r.item_b,id:r.id,status,revision:r.revision+1,body:{expected_revision:r.revision,confirm:true}},
        (status==="archived"?"Архивировать":"Восстановить")+" связь «"+this.selection.record.title+"» ↔ «"+r.related_title+"», версия "+r.revision+"?");
    }
    prepare(p,t){
      this.clearDraft();this.pending=Object.freeze({...p,body:Object.freeze(p.body)});
      this.get("linksConfirmText").textContent=t;this.get("linksConfirmPanel").hidden=false;this.get("linksConfirm").disabled=false;
      this.get("linksConfirmPanel").scrollIntoView?.({block:"nearest"});
    }
    async confirm(){
      if(!this.ready()||!this.pending)return;
      const p=this.pending;this.clearPicker();const c=new AbortController(),g=++this.generation;this.controller=c;this.render();
      this.onMutating();this.status("Отправляю подтверждённое изменение…");
      const url="/v2/memory/links"+(p.id===null?"":"/"+p.id+"/"+(p.status==="active"?"restore":"archive"));
      try{
        const data=await this.api(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(p.body),redirect:"error",signal:c.signal},4096);
        if(!this.valid(c,g))return;
        validateResult(p,data);this.controller=null;
        this.kind=p.status;await this.load(0,"Изменение подтверждено сервером");
      }catch(_){
        if(!this.valid(c,g))return;
        this.controller=null;this.blocked=true;this.page=null;this.render();
        this.status("Изменение не подтверждено. Запрос мог быть обработан. Не повторяю автоматически; обнови связи вручную.");
      }
    }
  }
  const api={validatePage,validateResult,LinksPanel};
  if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.K01MemoryLinks=api;
})(globalThis);
