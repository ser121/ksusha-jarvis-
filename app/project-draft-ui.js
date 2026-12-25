/* Explicit local static project draft; no runtime tool execution, storage or network. */
(function(root){"use strict";
const MAX_TITLE=120,MAX_DESCRIPTION=800,MAX_REQUEST_BYTES=16384,REVOKE_MS=30000;
const PY_SPACE=/^[\u0020\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000]$/u;
function text(value,limit){
  if(typeof value!=="string"||value.length>limit*2)throw Error("invalid_draft");
  let length=0,nonWhitespace=false;
  for(const char of value){const cp=char.codePointAt(0);
    if(cp<32||(cp>=127&&cp<=159)||(cp>=0xd800&&cp<=0xdfff)||cp===0x2028||cp===0x2029||++length>limit)throw Error("invalid_draft");
    if(!PY_SPACE.test(char))nonWhitespace=true;
  }
  if(!nonWhitespace)throw Error("invalid_draft");return value;
}
function utf8Size(value){let length=0;for(const char of value){const cp=char.codePointAt(0);length+=cp<0x80?1:cp<0x800?2:cp<0x10000?3:4;}return length;}
function build(title,description){
  const draft={title:text(title,MAX_TITLE),description:text(description,MAX_DESCRIPTION)},raw=JSON.stringify(draft)+"\n",bytes=utf8Size(raw);
  if(bytes>MAX_REQUEST_BYTES)throw Error("invalid_draft");return Object.freeze({...draft,raw,bytes});
}
class ProjectDraftPanel{
  constructor({get,element,active,urls=root.URL,BlobCtor=root.Blob,setTimer=(fn,ms)=>setTimeout(fn,ms),clearTimer=id=>clearTimeout(id)}){
    Object.assign(this,{get,element,active,urls,BlobCtor,setTimer,clearTimer});this.opened=false;this.reviewed=null;this.url=null;this.timer=null;
    get("projectDraftOpen").addEventListener("click",()=>this.open());
    get("projectDraftClose").addEventListener("click",()=>{const was=this.opened;this.close();if(was&&this.active())get("projectDraftOpen").focus?.();});
    for(const id of ["projectDraftTitleInput","projectDraftDescriptionInput"])get(id).addEventListener("input",()=>this.changed());
    get("projectDraftReview").addEventListener("click",()=>this.review());
    get("projectDraftDownload").addEventListener("click",()=>this.download());
    get("projectDraftClear").addEventListener("click",()=>{if(this.opened&&this.active()){this.clear();get("projectDraftTitleInput").focus?.();}});
  }
  status(text){this.get("projectDraftStatus").textContent=text;}
  release(){if(this.timer!==null){this.clearTimer(this.timer);this.timer=null;}if(this.url!==null){try{this.urls.revokeObjectURL(this.url);}catch(_){}this.url=null;}}
  clearResult(){this.release();this.reviewed=null;this.get("projectDraftPreviewTitle").textContent="";this.get("projectDraftPreviewDescription").textContent="";this.get("projectDraftJson").value="";this.get("projectDraftResult").hidden=true;this.get("projectDraftDownload").disabled=true;}
  clear(){this.get("projectDraftTitleInput").value="";this.get("projectDraftDescriptionInput").value="";this.clearResult();this.status("");}
  open(){if(!this.active()||this.opened)return;this.clear();this.opened=true;this.get("projectDraftPanel").hidden=false;this.get("projectDraftOpen").setAttribute("aria-expanded","true");this.get("projectDraftHeading").focus?.({preventScroll:true});}
  close(){this.opened=false;this.clear();this.get("projectDraftPanel").hidden=true;this.get("projectDraftOpen").setAttribute("aria-expanded","false");}
  changed(){
    if(!this.opened||!this.active()){this.close();return;}
    this.clearResult();this.status("");
    for(const [id,max] of [["projectDraftTitleInput",MAX_TITLE],["projectDraftDescriptionInput",MAX_DESCRIPTION]]){
      const field=this.get(id);if(field.value.length>max*2){field.value="";this.status("Слишком длинное поле очищено. Введи заново.");}
    }
  }
  current(){return build(this.get("projectDraftTitleInput").value,this.get("projectDraftDescriptionInput").value);}
  review(){
    if(!this.opened||!this.active()){this.close();return;}
    this.clearResult();let value;try{value=this.current();}catch(_){this.status("Проверь поля: название 1–120, описание 1–800 символов Unicode, без переносов и управляющих символов.");return;}
    this.reviewed=value;this.get("projectDraftPreviewTitle").textContent=value.title;this.get("projectDraftPreviewDescription").textContent=value.description;this.get("projectDraftJson").value=value.raw;
    this.get("projectDraftResult").hidden=false;this.get("projectDraftDownload").disabled=false;this.status("Проверен локальный черновик · "+value.bytes+" байт JSON. Проект не создан.");
  }
  download(){
    if(!this.opened||!this.active()||!this.reviewed||this.get("projectDraftResult").hidden)return;
    let value;try{value=this.current();}catch(_){this.clearResult();this.status("Черновик изменился. Проверь заново.");return;}
    if(value.raw!==this.reviewed.raw){this.clearResult();this.status("Черновик изменился. Проверь заново.");return;}
    this.release();let link=null;
    try{
      if(typeof this.BlobCtor!=="function"||typeof this.urls?.createObjectURL!=="function"||typeof this.urls?.revokeObjectURL!=="function")throw Error("download_unavailable");
      link=this.element("a");if(!("download" in link)||typeof link.click!=="function")throw Error("download_unavailable");
      const blob=new this.BlobCtor([value.raw],{type:"application/json;charset=utf-8"});if(blob.size!==value.bytes)throw Error("invalid_size");
      this.url=this.urls.createObjectURL(blob);if(typeof this.url!=="string"||!this.url.startsWith("blob:"))throw Error("invalid_url");
      const url=this.url;link.href=url;link.download="k01-project-draft.json";link.hidden=true;this.get("projectDraftResult").append(link);link.click();
      if(!this.opened||!this.active()||this.url!==url)return;
      this.timer=this.setTimer(()=>{if(this.url===url)this.release();},REVOKE_MS);this.status("Запрошено скачивание JSON. Проверь файл; если не скачался, скопируй JSON вручную ниже. Проект не создан.");
    }catch(_){this.release();this.status("Скачивание недоступно. Скопируй проверенный JSON вручную ниже. Проект не создан.");}
    finally{try{link?.remove?.();}catch(_){}}
  }
}
const api={MAX_TITLE,MAX_DESCRIPTION,MAX_REQUEST_BYTES,REVOKE_MS,build,ProjectDraftPanel};if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.K01ProjectDraftUI=api;
})(globalThis);
