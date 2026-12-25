/* Explicit local static project draft; no runtime tool execution, storage or network. */
(function(root){"use strict";
const MAX_TITLE=120,MAX_DESCRIPTION=800,MAX_REQUEST_BYTES=16384,REVOKE_MS=30000;
const BUSINESS_TITLE=100,BUSINESS_DESCRIPTION=180,BUSINESS_ABOUT=180,BUSINESS_CONTACT=100,SERVICE_NAME=80,SERVICE_DESCRIPTION=160;
const SERVICE_IDS=[1,2,3];
const businessFields=[["projectDraftAboutInput",BUSINESS_ABOUT],["projectDraftContactInput",BUSINESS_CONTACT],...SERVICE_IDS.flatMap(n=>[["projectDraftService"+n+"NameInput",SERVICE_NAME],["projectDraftService"+n+"DescriptionInput",SERVICE_DESCRIPTION]])];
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
function serialize(draft){
  const raw=JSON.stringify(draft)+"\n",bytes=utf8Size(raw);
  if(bytes>MAX_REQUEST_BYTES)throw Error("invalid_draft");return Object.freeze({...draft,raw,bytes});
}
function build(title,description){return serialize({title:text(title,MAX_TITLE),description:text(description,MAX_DESCRIPTION)});}
function buildBusiness(title,description,services,about,contact){
  if(!Array.isArray(services)||services.length<1||services.length>3)throw Error("invalid_draft");
  const checked=Array.from(services,item=>{
    if(!item||typeof item!=="object"||Array.isArray(item)||Object.keys(item).length!==2||!Object.prototype.hasOwnProperty.call(item,"name")||!Object.prototype.hasOwnProperty.call(item,"description"))throw Error("invalid_draft");
    return Object.freeze({name:text(item.name,SERVICE_NAME),description:text(item.description,SERVICE_DESCRIPTION)});
  });
  return serialize({kind:"business-v1",title:text(title,BUSINESS_TITLE),description:text(description,BUSINESS_DESCRIPTION),
    services:Object.freeze(checked),about:text(about,BUSINESS_ABOUT),contact:text(contact,BUSINESS_CONTACT)});
}
class ProjectDraftPanel{
  constructor({get,element,active,urls=root.URL,BlobCtor=root.Blob,setTimer=(fn,ms)=>setTimeout(fn,ms),clearTimer=id=>clearTimeout(id)}){
    Object.assign(this,{get,element,active,urls,BlobCtor,setTimer,clearTimer});this.opened=false;this.reviewed=null;this.url=null;this.timer=null;
    get("projectDraftOpen").addEventListener("click",()=>this.open());
    get("projectDraftClose").addEventListener("click",()=>{const was=this.opened;this.close();if(was&&this.active())get("projectDraftOpen").focus?.();});
    for(const id of ["projectDraftTitleInput","projectDraftDescriptionInput",...businessFields.map(field=>field[0])])get(id).addEventListener("input",()=>this.changed());
    get("projectDraftMode").addEventListener("change",()=>{if(!this.opened||!this.active()){this.close();return;}this.clear();this.status("Шаблон изменён. Введи новый черновик.");});
    get("projectDraftServiceCount").addEventListener("change",()=>{if(!this.opened||!this.active()){this.close();return;}this.syncFields();this.changed();});
    get("projectDraftReview").addEventListener("click",()=>this.review());
    get("projectDraftDownload").addEventListener("click",()=>this.download());
    get("projectDraftClear").addEventListener("click",()=>{if(this.opened&&this.active()){this.clear();get("projectDraftTitleInput").focus?.();}});
  }
  status(text){this.get("projectDraftStatus").textContent=text;}
  release(){if(this.timer!==null){this.clearTimer(this.timer);this.timer=null;}if(this.url!==null){try{this.urls.revokeObjectURL(this.url);}catch(_){}this.url=null;}}
  mode(){return this.get("projectDraftMode").value;}
  count(){const value=this.get("projectDraftServiceCount").value;return /^[123]$/.test(value)?Number(value):0;}
  syncFields(){
    const business=this.mode()==="business",count=this.count();this.get("projectDraftBusinessFields").hidden=!business;
    this.get("projectDraftTitleLabel").textContent="Название (1–"+(business?BUSINESS_TITLE:MAX_TITLE)+" символов Unicode)";
    this.get("projectDraftDescriptionLabel").textContent="Описание (1–"+(business?BUSINESS_DESCRIPTION:MAX_DESCRIPTION)+" символов Unicode)";
    this.get("projectDraftTitleInput").maxLength=2*(business?BUSINESS_TITLE:MAX_TITLE);
    this.get("projectDraftDescriptionInput").maxLength=2*(business?BUSINESS_DESCRIPTION:MAX_DESCRIPTION);
    for(const n of SERVICE_IDS){
      const visible=business&&n<=count;this.get("projectDraftService"+n+"Fields").hidden=!visible;
      if(!visible){this.get("projectDraftService"+n+"NameInput").value="";this.get("projectDraftService"+n+"DescriptionInput").value="";}
    }
  }
  clearResult(){
    this.release();this.reviewed=null;for(const id of ["projectDraftPreviewTitle","projectDraftPreviewDescription","projectDraftPreviewAbout","projectDraftPreviewContact",...SERVICE_IDS.flatMap(n=>["projectDraftService"+n+"PreviewName","projectDraftService"+n+"PreviewDescription"])])this.get(id).textContent="";
    this.get("projectDraftBusinessPreview").hidden=true;for(const n of SERVICE_IDS)this.get("projectDraftService"+n+"Preview").hidden=true;
    this.get("projectDraftJson").value="";this.get("projectDraftResult").hidden=true;this.get("projectDraftDownload").disabled=true;
  }
  clear(){
    for(const id of ["projectDraftTitleInput","projectDraftDescriptionInput",...businessFields.map(field=>field[0])])this.get(id).value="";
    this.get("projectDraftServiceCount").value="1";this.syncFields();this.clearResult();this.status("");
  }
  open(){if(!this.active()||this.opened)return;this.get("projectDraftMode").value="starter";this.clear();this.opened=true;this.get("projectDraftPanel").hidden=false;this.get("projectDraftOpen").setAttribute("aria-expanded","true");this.get("projectDraftHeading").focus?.({preventScroll:true});}
  close(){this.opened=false;this.get("projectDraftMode").value="starter";this.clear();this.get("projectDraftPanel").hidden=true;this.get("projectDraftOpen").setAttribute("aria-expanded","false");}
  changed(){
    if(!this.opened||!this.active()){this.close();return;}
    this.clearResult();this.status("");
    const business=this.mode()==="business";
    for(const [id,max] of [["projectDraftTitleInput",business?BUSINESS_TITLE:MAX_TITLE],["projectDraftDescriptionInput",business?BUSINESS_DESCRIPTION:MAX_DESCRIPTION],...businessFields]){
      const field=this.get(id);if(field.value.length>max*2){field.value="";this.status("Слишком длинное поле очищено. Введи заново.");}
    }
  }
  current(){
    const getValue=id=>this.get(id).value,title=getValue("projectDraftTitleInput"),description=getValue("projectDraftDescriptionInput");
    if(this.mode()==="starter")return build(title,description);
    if(this.mode()!=="business"||!this.count())throw Error("invalid_draft");
    return buildBusiness(title,description,SERVICE_IDS.slice(0,this.count()).map(n=>({name:getValue("projectDraftService"+n+"NameInput"),description:getValue("projectDraftService"+n+"DescriptionInput")})),getValue("projectDraftAboutInput"),getValue("projectDraftContactInput"));
  }
  review(){
    if(!this.opened||!this.active()){this.close();return;}
    this.clearResult();let value;try{value=this.current();}catch(_){this.status("Проверь все выбранные поля и указанные пределы. Одинарные строки, без переносов и управляющих символов.");return;}
    this.reviewed=value;this.get("projectDraftPreviewTitle").textContent=value.title;this.get("projectDraftPreviewDescription").textContent=value.description;if(value.kind==="business-v1"){
      this.get("projectDraftBusinessPreview").hidden=false;
      this.get("projectDraftPreviewAbout").textContent=value.about;this.get("projectDraftPreviewContact").textContent=value.contact;
      value.services.forEach((service,i)=>{const n=i+1;this.get("projectDraftService"+n+"Preview").hidden=false;this.get("projectDraftService"+n+"PreviewName").textContent=service.name;this.get("projectDraftService"+n+"PreviewDescription").textContent=service.description;});
    }
    this.get("projectDraftJson").value=value.raw;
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
      const url=this.url;link.href=url;link.download=value.kind==="business-v1"?"k01-business-draft.json":"k01-project-draft.json";link.hidden=true;this.get("projectDraftResult").append(link);link.click();
      if(!this.opened||!this.active()||this.url!==url)return;
      this.timer=this.setTimer(()=>{if(this.url===url)this.release();},REVOKE_MS);this.status("Запрошено скачивание JSON. Проверь файл; если не скачался, скопируй JSON вручную ниже. Проект не создан.");
    }catch(_){this.release();this.status("Скачивание недоступно. Скопируй проверенный JSON вручную ниже. Проект не создан.");}
    finally{try{link?.remove?.();}catch(_){}}
  }
}
const api={MAX_TITLE,MAX_DESCRIPTION,MAX_REQUEST_BYTES,REVOKE_MS,build,buildBusiness,ProjectDraftPanel};if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.K01ProjectDraftUI=api;
})(globalThis);
