/* Private explicit attachments, scoped to the current exact memory editor. */
(function(root){
  "use strict";
  const PATH="/v2/memory/attachments", LIMIT=20, FILE_BYTES=2097152, OWNER_BYTES=20971520, OWNER_COUNT=200;
  const TYPES={"application/pdf":[".pdf"],"image/jpeg":[".jpg",".jpeg"],"image/png":[".png"],"text/plain":[".txt"]};
  const fields=["id","item_id","filename","media_type","size","sha256","status","revision","created_at","updated_at"];
  const exact=(x,keys)=>x&&typeof x==="object"&&!Array.isArray(x)&&Object.keys(x).length===keys.length&&keys.every(k=>Object.hasOwn(x,k));
  const int=x=>Number.isSafeInteger(x)&&x>=0;
  const rec=x=>typeof x==="string"&&x.length<=128&&x!=="."&&x!==".."&&/^[-!#$&'()*+,.:;=@_~a-zA-Z0-9]+$/.test(x);
  const uuid=x=>typeof x==="string"&&/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/.test(x);
  const digest=x=>typeof x==="string"&&/^[a-f0-9]{64}$/.test(x);
  const timestamp=x=>typeof x==="string"&&x.length>0&&x.length<=64&&!/[\uD800-\uDFFF]/u.test(x);
  const fail=()=>{throw new Error("Unconfirmed attachment data");};
  function validName(name,type){
    return typeof name==="string"&&name.length>0&&name.length<=160&&name.normalize("NFC")===name&&name.trim()===name&&
      !name.startsWith(".")&&/^[\p{L}\p{N} ._()\-]+$/u.test(name)&&new TextEncoder().encode(name).length<=160&&
      Object.hasOwn(TYPES,type)&&TYPES[type].some(ext=>name.toLowerCase().endsWith(ext));
  }
  function validateCapability(x){
    if(!exact(x,["enabled","migration_required","max_file_bytes","max_owner_bytes","max_owner_attachments"])||
      typeof x.enabled!=="boolean"||x.migration_required!==!x.enabled||x.max_file_bytes!==FILE_BYTES||
      x.max_owner_bytes!==OWNER_BYTES||x.max_owner_attachments!==OWNER_COUNT)fail();
    return x;
  }
  function row(x){
    return exact(x,fields)&&uuid(x.id)&&rec(x.item_id)&&validName(x.filename,x.media_type)&&int(x.size)&&x.size>0&&
      x.size<=FILE_BYTES&&digest(x.sha256)&&["active","archived"].includes(x.status)&&int(x.revision)&&
      x.revision%2===(x.status==="active"?0:1)&&timestamp(x.created_at)&&timestamp(x.updated_at);
  }
  function validatePage(x,id,status,offset){
    if(!rec(id)||!["active","archived"].includes(status)||!int(offset)||offset>OWNER_COUNT||
      !exact(x,["total","offset","limit","items","omitted","scanned","next_offset","pagination_limited","item_id","status"])||
      x.item_id!==id||x.status!==status||x.offset!==offset||x.limit!==LIMIT||!int(x.total)||x.total>OWNER_COUNT||
      x.scanned!==Math.min(LIMIT,Math.max(0,x.total-offset))||x.omitted!==0||!Array.isArray(x.items)||x.items.length!==x.scanned||
      x.pagination_limited!==false||x.next_offset!==(x.scanned>0&&offset+x.scanned<x.total?offset+x.scanned:null))fail();
    const ids=new Set(), hashes=new Set();
    for(const r of x.items){
      if(!row(r)||r.item_id!==id||r.status!==status||ids.has(r.id)||hashes.has(r.sha256))fail();
      ids.add(r.id);hashes.add(r.sha256);
    }
    return x;
  }
  function validateResult(x,p){
    if(!row(x)||x.item_id!==p.item_id||x.filename!==p.filename||x.media_type!==p.media_type||x.size!==p.size||
       x.sha256!==p.sha256||x.status!==p.status||x.revision!==p.revision||
       (p.id!==null&&x.id!==p.id)||(p.created_at&&x.created_at!==p.created_at))fail();
    return x;
  }
  function fileMetadata(file){
    if(!file||typeof file.name!=="string"||!int(file.size)||file.size<1||file.size>FILE_BYTES||
       typeof file.arrayBuffer!=="function")fail();
    const filename=file.name.normalize("NFC");
    // Some mobile pickers provide an empty type. Infer only the four allowed
    // extensions in that case; server still checks actual envelope.
    const media_type=file.type||Object.keys(TYPES).find(type=>TYPES[type].some(ext=>filename.toLowerCase().endsWith(ext)));
    if(!validName(filename,media_type))fail();
    return {filename,media_type,size:file.size};
  }
  async function sha256(bytes,subtle){
    if(!subtle||typeof subtle.digest!=="function")fail();
    const result=new Uint8Array(await subtle.digest("SHA-256",bytes));
    if(result.length!==32)fail();
    return Array.from(result,n=>n.toString(16).padStart(2,"0")).join("");
  }
  function encodeBase64(bytes){
    let binary="";
    for(let i=0;i<bytes.length;i+=16384)binary+=String.fromCharCode(...bytes.subarray(i,i+16384));
    return root.btoa(binary);
  }
  const header=(r,n)=>r.headers?.get(n);
  async function readDownload(response,r,signal,subtle){
    let reader;
    try{
      if(!response?.ok||response.status!==200||header(response,"Content-Type")!=="application/octet-stream"||
         header(response,"X-Content-Type-Options")!=="nosniff"||header(response,"Cache-Control")!=="no-store"||
         header(response,"Content-Length")!==String(r.size)||header(response,"X-Content-SHA256")!==r.sha256||
         !(header(response,"Content-Disposition")||"").startsWith("attachment; filename=attachment; filename*=UTF-8''"))fail();
      const encoded=header(response,"Content-Disposition").split("filename*=")[1].slice(7);
      if(decodeURIComponent(encoded)!==r.filename||!response.body?.getReader)fail();
      if(signal.aborted)fail();
      reader=response.body.getReader();
      const bytes=new Uint8Array(r.size);let used=0;
      while(true){
        const {value,done}=await reader.read();
        if(signal.aborted)fail();
        if(done)break;
        if(!(value instanceof Uint8Array)||used+value.byteLength>r.size)fail();
        bytes.set(value,used);used+=value.byteLength;
      }
      if(used!==r.size||await sha256(bytes,subtle)!==r.sha256||signal.aborted)fail();
      return bytes;
    }finally{
      if(reader){try{await reader.cancel();}catch(_){}try{reader.releaseLock();}catch(_){}}
      else {try{await response?.body?.cancel();}catch(_){}}
    }
  }
  class AttachmentPanel{
    constructor({get,element,api,download,deliver,clearDownloads,active,subtle}){
      Object.assign(this,{get,element,api,download,deliver,clearDownloads,active,subtle});
      this.generation=0;this.controller=null;this.selection=null;
      const bind=(id,fn)=>get(id).addEventListener("click",fn);
      bind("attachmentsClose",()=>this.close());bind("attachmentsRefresh",()=>this.reload());
      bind("attachmentsActive",()=>this.switchStatus("active"));bind("attachmentsArchived",()=>this.switchStatus("archived"));
      bind("attachmentsPrev",()=>this.turn(-1));bind("attachmentsNext",()=>this.turn(1));
      bind("attachmentsCancel",()=>this.clearDraft());bind("attachmentsConfirm",()=>void this.confirm());
      get("attachmentsFile").addEventListener("change",()=>this.pick(get("attachmentsFile").files?.[0]));
    }
    current(){return !!this.selection&&this.active(this.selection);}
    ready(){return this.current()&&this.enabled&&!this.controller&&!this.blocked&&!!this.page;}
    valid(c,g){return this.current()&&this.controller===c&&this.generation===g&&!c.signal.aborted;}
    status(t){this.get("attachmentsStatus").textContent=t;}
    clearDraft(){this.pending=null;this.get("attachmentsFile").value="";this.get("attachmentsConfirmPanel").hidden=true;
      this.get("attachmentsConfirmText").textContent="";this.get("attachmentsConfirm").disabled=true;}
    close(){
      this.controller?.abort();this.controller=null;this.generation++;this.selection=null;this.enabled=false;this.blocked=false;this.page=null;
      this.clearDraft();this.clearDownloads?.();this.get("attachmentsList").replaceChildren();this.get("attachmentsPanel").hidden=true;
      this.get("attachmentsControls").hidden=true;this.get("attachmentsSource").textContent="";this.status("");
    }
    async open(selection){
      if(!this.active(selection)||!rec(selection.id)||!selection.record)return;
      this.close();this.selection=selection;this.kind="active";this.get("attachmentsPanel").hidden=false;
      this.get("attachmentsSource").textContent=selection.record.title;this.status("Проверяю доступность вложений…");this.get("attachmentsPanel").scrollIntoView?.({block:"start"});
      const c=new AbortController(),g=++this.generation;this.controller=c;
      try{
        const data=await this.api(PATH+"/capabilities",{signal:c.signal,redirect:"error"},4096);
        if(!this.valid(c,g))return;
        validateCapability(data);this.controller=null;
        if(!data.enabled){this.status("Вложения не включены для этой базы. Нужна отдельно согласованная staging-миграция v4.");return;}
        this.enabled=true;this.get("attachmentsControls").hidden=false;await this.load(0);
      }catch(_){if(this.valid(c,g)){this.controller=null;this.status("Не удалось проверить вложения. Закрой раздел и открой заново.");}}
    }
    reload(){if(this.current()&&this.enabled&&!this.controller)void this.load(this.page?.offset??0);}
    switchStatus(kind){if(this.current()&&this.enabled&&!this.controller&&kind!==this.kind){this.kind=kind;void this.load(0);}}
    async load(offset,notice=""){
      if(!this.current()||!this.enabled||this.controller)return;
      this.clearDraft();this.clearDownloads?.();this.page=null;this.blocked=false;const c=new AbortController(),g=++this.generation;this.controller=c;
      this.render();this.status("Загрузка вложений…");
      const id=this.selection.id,kind=this.kind;
      try{
        const data=await this.api(PATH+"?item_id="+encodeURIComponent(id)+"&status="+kind+"&offset="+offset+"&limit="+LIMIT,{signal:c.signal,redirect:"error"},96*1024);
        if(!this.valid(c,g))return;
        this.page=validatePage(data,id,kind,offset);this.controller=null;this.render();
        this.status((notice?notice+" · ":"")+"Вложений: "+data.total+".");
      }catch(_){if(this.valid(c,g)){this.controller=null;this.blocked=true;this.render();this.status("Не удалось загрузить вложения. Обнови вручную.");}}
    }
    turn(dir){
      if(!this.ready())return;const p=this.page,offset=dir<0?(p.offset?Math.max(0,p.offset-LIMIT):null):p.next_offset;
      if(offset!==null)void this.load(offset);
    }
    render(){
      const get=this.get,ready=this.ready(),g=this.generation;
      const button=(label,fn,allowed=true)=>{const b=this.element("button");b.type="button";b.textContent=label;b.disabled=!ready||!allowed;
        b.addEventListener("click",()=>{if(this.ready()&&this.generation===g&&allowed)fn();});return b;};
      get("attachmentsActive").disabled=!!this.controller||this.kind==="active";get("attachmentsArchived").disabled=!!this.controller||this.kind==="archived";
      get("attachmentsRefresh").disabled=!!this.controller;get("attachmentsFile").disabled=!ready||this.kind!=="active"||!this.subtle;
      get("attachmentsPick").hidden=this.kind!=="active";
      get("attachmentsPrev").disabled=!ready||!this.page?.offset;get("attachmentsNext").disabled=!ready||this.page?.next_offset==null;
      get("attachmentsList").replaceChildren();
      for(const r of this.page?.items??[]){
        const a=this.element("article"),b=this.element("b"),small=this.element("small"),controls=this.element("div");
        a.className="folder-item";b.textContent=r.filename;small.textContent=r.media_type+" · "+r.size.toLocaleString("ru-RU")+" Б · версия "+r.revision;
        controls.className="control-row";
        if(r.status==="active")controls.append(button("Скачать файл",()=>void this.getFile(r),!!this.subtle));
        controls.append(button(r.status==="active"?"Архивировать":"Восстановить",()=>this.prepareStatus(r),r.revision<Number.MAX_SAFE_INTEGER));
        a.append(b,small,controls);get("attachmentsList").append(a);
      }
      if(this.page&&!this.page.items.length){const p=this.element("p");p.className="muted";p.textContent="Вложений этого статуса пока нет.";get("attachmentsList").append(p);}
      if(this.page&&!this.subtle){const p=this.element("p");p.className="muted";p.textContent="Проверка SHA-256 недоступна. Загрузка и скачивание отключены.";get("attachmentsList").append(p);}
    }
    pick(file){
      this.clearDraft();
      if(!this.ready()||this.kind!=="active"||!this.subtle||!file)return;
      try{
        const meta=fileMetadata(file);
        this.prepare({file,meta},"Прикрепить «"+meta.filename+"» ("+meta.size.toLocaleString("ru-RU")+" Б) к записи «"+this.selection.record.title+"»? Файл будет отправлен только на сервер K-01.");
      }catch(_){this.status("Допустимы PDF, JPEG, PNG и UTF-8 TXT до 2 МиБ с безопасным именем.");}
    }
    prepareStatus(r){
      if(!this.ready()||!this.page.items.includes(r)||r.revision===Number.MAX_SAFE_INTEGER)return;
      const status=r.status==="active"?"archived":"active";
      this.prepare({row:r,status},(status==="archived"?"Архивировать":"Восстановить")+" «"+r.filename+"», версия "+r.revision+"?");
    }
    prepare(p,t){
      this.clearDraft();this.pending=p;this.get("attachmentsConfirmText").textContent=t;this.get("attachmentsConfirmPanel").hidden=false;
      this.get("attachmentsConfirm").disabled=false;this.get("attachmentsConfirmPanel").scrollIntoView?.({block:"nearest"});
    }
    async confirm(){
      if(!this.ready()||!this.pending)return;
      const p=this.pending;this.clearDraft();const c=new AbortController(),g=++this.generation;this.controller=c;this.render();
      let sent=false;this.status("Подготавливаю подтверждённое действие…");
      try{
        let body,expected,url=PATH;
        if(p.file){
          const current=fileMetadata(p.file);
          if(Object.keys(p.meta).some(k=>p.meta[k]!==current[k]))fail();
          const bytes=new Uint8Array(await p.file.arrayBuffer());
          if(!this.valid(c,g))return;
          if(bytes.length!==p.meta.size||bytes.length>FILE_BYTES)fail();
          const hash=await sha256(bytes,this.subtle);
          if(!this.valid(c,g))return;
          body={item_id:this.selection.id,...p.meta,sha256:hash,contents_base64:encodeBase64(bytes),confirm:true};
          expected={item_id:body.item_id,...p.meta,sha256:hash,status:"active",id:null,revision:0};
        }else{
          expected={...p.row,status:p.status,revision:p.row.revision+1};
          url+="/"+p.row.id+"/"+(p.status==="active"?"restore":"archive");body={expected_revision:p.row.revision,confirm:true};
        }
        if(!this.valid(c,g))return;
        this.status("Отправляю подтверждённое изменение…");sent=true;
        const data=await this.api(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),redirect:"error",signal:c.signal},4096);
        if(!this.valid(c,g))return;
        validateResult(data,expected);this.controller=null;this.kind=expected.status;
        await this.load(0,"Изменение подтверждено сервером");
      }catch(_){
        if(!this.valid(c,g))return;
        this.controller=null;
        if(sent){this.blocked=true;this.page=null;this.status("Изменение не подтверждено. Запрос мог быть обработан. Не повторяю автоматически; обнови вручную.");}
        else this.status("Файл не отправлен. Проверь доступность файла и безопасного соединения.");
        this.render();
      }
    }
    async getFile(r){
      if(!this.ready()||!this.page.items.includes(r)||r.status!=="active"||!this.subtle)return;
      this.clearDraft();this.clearDownloads?.();const c=new AbortController(),g=++this.generation;this.controller=c;this.render();this.status("Проверяю скачиваемые байты…");
      try{
        const response=await this.download(PATH+"/"+r.id+"/download",c.signal);
        if(!this.valid(c,g)){try{await response?.body?.cancel();}catch(_){}return;}
        const bytes=await readDownload(response,r,c.signal,this.subtle);
        if(!this.valid(c,g))return;
        this.deliver(bytes,r.filename);this.status("Контрольная сумма совпала. Файл передан браузеру для скачивания.");
      }catch(_){if(this.valid(c,g))this.status("Файл не скачан: ответ или контрольная сумма не подтверждены.");}
      finally{if(this.valid(c,g)){this.controller=null;this.render();}}
    }
  }
  const api={AttachmentPanel,validateCapability,validatePage,validateResult,fileMetadata,sha256,readDownload};
  if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.K01MemoryAttachments=api;
})(globalThis);
