/* Explicit owner-created pending memory suggestion. Never direct memory creation. */
(function(root){"use strict";
const TYPES=Object.freeze({fact:"Сведения и люди · факт",project:"Проекты",task:"Задачи и планы",decision:"Решения",preference:"Предпочтения",conversation_note:"Разговоры · заметка",event:"События"});
const MAX_TITLE=160,MAX_CONTENT=4000,MAX_CONTENT_BYTES=16384,MAX_REQUEST_BYTES=65536,MAX_RESPONSE_BYTES=1024,TIMEOUT_MS=20000;
const SPACE=/^[\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]$/u;
const TRIM=/^[\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+|[\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+$/gu;
const MARKER_KEY="k01-manual-memory-pending";
const UNCERTAIN="Сервер не подтвердил результат. Предложение могло быть создано. Новая отправка заблокирована; открой отдельную проверку и не дублируй прежнюю запись.";
const STORAGE_ERROR="Не удалось проверить локальную отметку безопасности. Отправка не выполнена.";
function text(value,limit,multiline){
  if(typeof value!=="string"||value.length>limit*2)throw Error("invalid_draft");let size=0,nonWhitespace=false;
  for(const char of value){const cp=char.codePointAt(0);
    if((cp<32&&!(multiline&&(cp===9||cp===10)))||(cp>=127&&cp<=159)||(cp>=0xd800&&cp<=0xdfff)||cp===0x2028||cp===0x2029||++size>limit)throw Error("invalid_draft");
    if(!SPACE.test(char))nonWhitespace=true;
  }
  if(!nonWhitespace)throw Error("invalid_draft");return value;
}
function utf8Size(value){let length=0;for(const char of value){const cp=char.codePointAt(0);length+=cp<0x80?1:cp<0x800?2:cp<0x10000?3:4;}return length;}
function build(type,title,content){
  if(typeof type!=="string"||!Object.hasOwn(TYPES,type))throw Error("invalid_draft");
  const draft={item_type:type,title:text(title,MAX_TITLE,false).replace(TRIM,""),content:text(content,MAX_CONTENT,true),source_type:"user_manual"};
  const raw=JSON.stringify(draft);
  if(utf8Size(JSON.stringify(draft.content))>MAX_CONTENT_BYTES||utf8Size(raw)>MAX_REQUEST_BYTES)throw Error("invalid_draft");
  return Object.freeze({...draft,raw});
}
function confirmed(data){return !!(data&&typeof data==="object"&&!Array.isArray(data)&&Object.keys(data).length===2&&data.status==="pending_approval"&&typeof data.id==="string"&&/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(data.id));}
class ManualMemoryDraft{
  constructor({get,api,active,openReview,reviewReady,storage,setTimer=(fn,ms)=>setTimeout(fn,ms),clearTimer=id=>clearTimeout(id)}){
    Object.assign(this,{get,api,active,openReview,reviewReady,storage,setTimer,clearTimer});this.opened=false;this.reviewed=null;this.run=null;this.timer=null;this.uncertain=false;this.storageUnavailable=false;this.reviewRequested=false;
    get("manualMemoryOpen").addEventListener("click",()=>this.open());
    get("manualMemoryClose").addEventListener("click",()=>{const was=this.opened;this.close();if(was&&this.active())get("manualMemoryOpen").focus?.();});
    get("manualMemoryType").addEventListener("change",()=>this.changed());
    for(const id of ["manualMemoryTitleInput","manualMemoryContentInput"])get(id).addEventListener("input",()=>this.changed());
    get("manualMemoryPreview").addEventListener("click",()=>this.preview());
    get("manualMemoryConfirm").addEventListener("click",()=>void this.submit());
    get("manualMemoryClear").addEventListener("click",()=>{if(this.opened&&this.active()&&!this.run&&!this.uncertain){this.clear();get("manualMemoryTitleInput").focus?.();}});
    get("manualMemoryReviewLink").addEventListener("click",()=>{if(this.opened&&this.active()&&!this.run){this.reviewRequested=false;this.reviewRequested=this.openReview()===true;this.refresh();}});
    get("manualMemoryUnlock").addEventListener("click",()=>this.unlock());
    this.refresh();
  }
  status(text){this.get("manualMemoryStatus").textContent=text;}
  readMarker(){try{const pending=this.storage().getItem(MARKER_KEY)!==null;this.storageUnavailable=false;if(pending)this.uncertain=true;}catch(_){this.storageUnavailable=true;}}
  markPending(){
    this.readMarker();if(this.uncertain||this.storageUnavailable)return false;
    try{const store=this.storage();store.setItem(MARKER_KEY,"1");if(store.getItem(MARKER_KEY)!=="1")throw Error("marker_unverified");return true;}
    catch(_){try{if(this.storage().getItem(MARKER_KEY)!==null)this.uncertain=true;}catch(_){}this.storageUnavailable=true;return false;}
  }
  clearMarker(){try{const store=this.storage();store.removeItem(MARKER_KEY);if(store.getItem(MARKER_KEY)!==null)throw Error("marker_unverified");this.uncertain=false;this.storageUnavailable=false;return true;}catch(_){this.uncertain=true;this.storageUnavailable=true;return false;}}
  storageChanged(event){if(event.key!==MARKER_KEY||event.newValue===null)return;this.uncertain=true;this.reviewRequested=false;this.invalidate();this.clear();}
  unlock(){if(!this.opened||!this.active()||!this.uncertain||this.run||!this.reviewRequested||!this.reviewReady())return;
    if(this.clearMarker()){this.reviewRequested=false;this.clear();this.status("Новый черновик разрешён. Не отправляй прежнюю запись повторно.");}else{this.status("Не удалось снять отметку безопасности. Повторная отправка заблокирована.");this.refresh();}
  }
  refresh(){const locked=!this.opened||!this.active()||!!this.run||this.uncertain||this.storageUnavailable;
    for(const id of ["manualMemoryType","manualMemoryTitleInput","manualMemoryContentInput","manualMemoryPreview","manualMemoryClear"])this.get(id).disabled=locked;
    this.get("manualMemoryConfirm").disabled=locked||!this.reviewed;this.get("manualMemoryReviewLink").disabled=!this.opened||!this.active()||!!this.run;
    this.get("manualMemoryUnlock").hidden=!this.uncertain;this.get("manualMemoryUnlock").disabled=!this.opened||!this.active()||!this.uncertain||!!this.run||!this.reviewRequested||!this.reviewReady();
  }
  clearResult(){this.reviewed=null;for(const id of ["manualMemoryPreviewType","manualMemoryPreviewTitle","manualMemoryPreviewContent"])this.get(id).textContent="";this.get("manualMemoryResult").hidden=true;this.refresh();}
  clear(){this.get("manualMemoryType").value="";this.get("manualMemoryTitleInput").value="";this.get("manualMemoryContentInput").value="";this.clearResult();this.status(this.uncertain?UNCERTAIN:this.storageUnavailable?STORAGE_ERROR:"");}
  open(){if(!this.active()||this.opened)return;this.opened=true;this.reviewRequested=false;this.readMarker();this.clear();this.get("manualMemoryPanel").hidden=false;this.get("manualMemoryOpen").setAttribute("aria-expanded","true");this.get("manualMemoryHeading").focus?.({preventScroll:true});}
  invalidate(){const run=this.run;this.run=null;if(this.timer!==null){this.clearTimer(this.timer);this.timer=null;}run?.controller.abort();}
  close(){if(this.run){this.uncertain=true;this.invalidate();}this.opened=false;this.reviewRequested=false;this.clear();this.get("manualMemoryPanel").hidden=true;this.get("manualMemoryOpen").setAttribute("aria-expanded","false");}
  changed(){if(!this.opened||!this.active()){this.close();return;}if(this.run||this.uncertain||this.storageUnavailable)return;
    this.clearResult();this.status("");for(const [id,max] of [["manualMemoryTitleInput",MAX_TITLE],["manualMemoryContentInput",MAX_CONTENT]]){const field=this.get(id);if(field.value.length>max*2){field.value="";this.status("Слишком длинное поле очищено. Введи заново.");}}
  }
  current(){return build(this.get("manualMemoryType").value,this.get("manualMemoryTitleInput").value,this.get("manualMemoryContentInput").value);}
  preview(){if(!this.opened||!this.active()||this.run||this.uncertain||this.storageUnavailable)return;this.clearResult();let value;try{value=this.current();}catch(_){this.status("Проверь категорию, название до 160 и содержимое до 4000 символов Unicode, без недопустимых управляющих символов.");return;}
    this.reviewed=value;this.get("manualMemoryPreviewType").textContent=TYPES[value.item_type];this.get("manualMemoryPreviewTitle").textContent=value.title;this.get("manualMemoryPreviewContent").textContent=value.content;this.get("manualMemoryResult").hidden=false;this.status("Проверь точный черновик. Пока ничего не отправлено.");this.refresh();
  }
  uncertainResult(run){if(this.run!==run)return;this.uncertain=true;this.reviewRequested=false;this.invalidate();this.clear();this.status(UNCERTAIN);this.refresh();}
  async submit(){
    if(!this.opened||!this.active()||this.run||this.uncertain||this.storageUnavailable||!this.reviewed||this.get("manualMemoryResult").hidden)return;
    let value;try{value=this.current();}catch(_){this.clearResult();this.status("Черновик изменился. Проверь заново.");return;}
    if(value.raw!==this.reviewed.raw){this.clearResult();this.status("Черновик изменился. Проверь заново.");return;}
    this.reviewRequested=false;
    if(!this.markPending()){this.clear();this.status(this.uncertain?UNCERTAIN:STORAGE_ERROR);return;}
    const run={controller:new AbortController()};this.run=run;this.refresh();this.status("Отправляю только предложение, не запись памяти…");
    try{
      this.timer=this.setTimer(()=>this.uncertainResult(run),TIMEOUT_MS);
      const data=await this.api("/v2/memory/suggestions",{method:"POST",headers:{"Content-Type":"application/json"},body:value.raw,signal:run.controller.signal,redirect:"error"},MAX_RESPONSE_BYTES);
      if(this.run!==run)return;if(!this.opened||!this.active()||!confirmed(data)){this.uncertainResult(run);return;}
      this.invalidate();const unlocked=this.clearMarker();this.clear();this.status(unlocked?"Предложение принято сервером. В память ещё не добавлено. Открой отдельную проверку и одобри его вручную.":"Предложение принято сервером, но отметку безопасности не удалось снять. Открой отдельную проверку; новая отправка заблокирована.");this.refresh();
    }catch(_){this.uncertainResult(run);}
  }
}
const api={TYPES,MAX_TITLE,MAX_CONTENT,MAX_CONTENT_BYTES,MAX_REQUEST_BYTES,MAX_RESPONSE_BYTES,TIMEOUT_MS,MARKER_KEY,build,confirmed,ManualMemoryDraft};if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.K01ManualMemoryDraft=api;
})(globalThis);
