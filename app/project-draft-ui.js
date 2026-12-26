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
// Mirror the fixed business-v1 assets in projects/workspace.py; parity tests compare every archive byte.
const BUSINESS_CSS="*{box-sizing:border-box}\n:root{color-scheme:light;font:16px/1.6 system-ui,sans-serif;color:#142b36;background:#f5f7f4}\nbody{margin:0;overflow-wrap:anywhere}\nheader,section,footer{max-width:64rem;margin:auto;padding:clamp(20px,5vw,56px)}\nheader{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:12px}\n.brand{font-weight:800;max-width:100%;margin:0}\nnav{display:flex;flex-wrap:wrap;gap:8px 18px}\na{color:#145c63;text-underline-offset:.2em}\na:focus-visible{outline:3px solid #ca6200;outline-offset:3px}\n.hero{background:#123d46;color:#fff;border-radius:20px;max-width:64rem}\n.hero p{max-width:48rem;color:#deeff1}\nh1,h2,h3{line-height:1.15;margin:0 0 .65em}\nh1{font-size:clamp(2rem,7vw,4rem)}\nh2{font-size:clamp(1.7rem,5vw,2.4rem)}\np{margin:.5em 0}\n.eyebrow{font-size:.875rem;letter-spacing:.1em;font-weight:700}\n.hero a{display:inline-block;color:#123d46;background:#f9efcc;padding:10px 20px;border-radius:8px;font-weight:650;margin-top:12px}\n.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,16rem),1fr));gap:16px}\narticle{min-width:0;background:#fff;border:1px solid #ccd9d7;border-radius:14px;padding:24px}\n.contact{background:#e2eeeb;border-radius:14px}\nfooter{color:#345760;font-size:.875rem}\n@media(max-width:68rem){.hero,.contact{margin-inline:12px}}\n";
const BUSINESS_README="# Reviewed local business-page draft\n\nOpen index.html locally; all assets are bundled and no external network is needed.\nThe contact section is an informational placeholder, not a connection, form or checkout.\nNo production publication, customer data, payment integration or automatic agent access.\nReview all claims and replace placeholder material before any separately approved publication.\n";
const BUSINESS_HTML="<!doctype html>\n<html lang=\"ru\">\n<head>\n<meta charset=\"utf-8\">\n<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'self'; base-uri 'none'; form-action 'none'\">\n<meta name=\"referrer\" content=\"no-referrer\">\n<meta name=\"description\" content=\"K01DESCRIPTIONPLACEHOLDER\">\n<title>K01TITLEPLACEHOLDER</title>\n<link rel=\"stylesheet\" href=\"styles.css\">\n</head>\n<body>\n<header><p class=\"brand\">K01TITLEPLACEHOLDER</p><nav aria-label=\"Разделы сайта\"><a href=\"#services\">Услуги</a><a href=\"#about\">О проекте</a><a href=\"#contact\">Контакты</a></nav></header>\n<main>\n<section class=\"hero\"><p class=\"eyebrow\">ЛОКАЛЬНЫЙ МАКЕТ</p><h1>K01TITLEPLACEHOLDER</h1><p>K01DESCRIPTIONPLACEHOLDER</p><a href=\"#services\">Посмотреть услуги</a></section>\n<section id=\"services\"><h2>Услуги</h2><div class=\"cards\">__K01_CARDS__</div></section>\n<section id=\"about\"><h2>О проекте</h2><p>K01ABOUTPLACEHOLDER</p></section>\n<section id=\"contact\" class=\"contact\"><h2>Контакты</h2><p>K01CONTACTPLACEHOLDER</p><p><strong>Контактный канал не подключён.</strong></p></section>\n</main><footer>Черновик для согласования. Не опубликован.</footer></body>\n</html>\n";

const BUSINESS_PROJECT_ID="k01-business-site",MAX_ASSET_BYTES=16384,MAX_ZIP_BYTES=5*MAX_ASSET_BYTES+4096;
const ASSET_NAMES=["README.md","draft.json","index.html","styles.css"],ZIP_NAMES=["README.md","draft.json","index.html","manifest.json","styles.css"];
// Exact ASCII canonical JSON used by the source-only CLI. All keys are fixed ASCII;
// encode UTF-16 code units explicitly to match Python ensure_ascii=True (including emoji).
function canonical(value){
  const sorted=v=>Array.isArray(v)?v.map(sorted):v&&typeof v==="object"?Object.fromEntries(Object.keys(v).sort().map(k=>[k,sorted(v[k])])):v;
  return JSON.stringify(sorted(value)).replace(/[\u007f-\uffff]/g,c=>"\\u"+c.charCodeAt(0).toString(16).padStart(4,"0"))+"\n";
}
const escapeHtml=value=>value.replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#x27;"}[c]));
function businessContents(value){
  // Re-run the typed review builder; do not accept arbitrary assets or markup.
  if(!value||value.kind!=="business-v1"||Object.keys(value).sort().join("|")!=="about|bytes|contact|description|kind|raw|services|title")throw Error("invalid_draft");
  const checked=buildBusiness(value.title,value.description,value.services,value.about,value.contact);
  if(checked.raw!==value.raw||checked.bytes!==value.bytes)throw Error("invalid_draft");
  const draft=JSON.parse(checked.raw),encode=s=>new TextEncoder().encode(s);
  const cards=draft.services.map(item=>"<article><h3>"+escapeHtml(item.name)+"</h3><p>"+escapeHtml(item.description)+"</p></article>").join("");
  const values={K01TITLEPLACEHOLDER:escapeHtml(draft.title),K01DESCRIPTIONPLACEHOLDER:escapeHtml(draft.description),
    K01ABOUTPLACEHOLDER:escapeHtml(draft.about),K01CONTACTPLACEHOLDER:escapeHtml(draft.contact),__K01_CARDS__:cards};
  const page=BUSINESS_HTML.replace(/K01TITLEPLACEHOLDER|K01DESCRIPTIONPLACEHOLDER|K01ABOUTPLACEHOLDER|K01CONTACTPLACEHOLDER|__K01_CARDS__/g,key=>values[key]);
  return {"README.md":encode(BUSINESS_README),"draft.json":encode(canonical(draft)),"index.html":encode(page),"styles.css":encode(BUSINESS_CSS)};
}
async function sha256(bytes,subtle){
  if(typeof subtle?.digest!=="function")throw Error("zip_unavailable");
  const hash=new Uint8Array(await subtle.digest("SHA-256",bytes));
  if(hash.length!==32)throw Error("zip_unavailable");
  return Array.from(hash,v=>v.toString(16).padStart(2,"0")).join("");
}
function crc32(bytes){let crc=0xffffffff;
  for(const byte of bytes){crc^=byte;for(let i=0;i<8;i++)crc=(crc>>>1)^((crc&1)?0xedb88320:0);}
  return (crc^0xffffffff)>>>0;
}
function fixedZip(contents){
  // Flat five-member stored ZIP, fixed DOS epoch, regular private 0600,
  // no descriptors, compression, user paths, archive imports or ZIP64.
  if(Object.keys(contents).sort().join("|")!==ZIP_NAMES.join("|"))throw Error("invalid_assets");
  const encoder=new TextEncoder(),entries=ZIP_NAMES.map(name=>{
    const bytes=contents[name];if(!(bytes instanceof Uint8Array)||bytes.length>MAX_ASSET_BYTES)throw Error("invalid_assets");
    return {name:encoder.encode(name),bytes,crc:crc32(bytes)};
  });
  const localSize=entries.reduce((sum,e)=>sum+30+e.name.length+e.bytes.length,0);
  const centralSize=entries.reduce((sum,e)=>sum+46+e.name.length,0);
  const total=localSize+centralSize+22;if(total>MAX_ZIP_BYTES)throw Error("zip_bound");
  const zip=new Uint8Array(total),view=new DataView(zip.buffer);
  let p=0;const u16=n=>{view.setUint16(p,n,true);p+=2;},u32=n=>{view.setUint32(p,n,true);p+=4;},write=b=>{zip.set(b,p);p+=b.length;};
  for(const e of entries){e.offset=p;u32(0x04034b50);u16(20);u16(0);u16(0);u16(0);u16(33);u32(e.crc);
    u32(e.bytes.length);u32(e.bytes.length);u16(e.name.length);u16(0);write(e.name);write(e.bytes);}
  if(p!==localSize)throw Error("invalid_zip");
  for(const e of entries){u32(0x02014b50);u16(0x0314);u16(20);u16(0);u16(0);u16(0);u16(33);u32(e.crc);
    u32(e.bytes.length);u32(e.bytes.length);u16(e.name.length);u16(0);u16(0);u16(0);u16(0);u32(0x81800000);u32(e.offset);write(e.name);}
  if(p!==localSize+centralSize)throw Error("invalid_zip");
  u32(0x06054b50);u16(0);u16(0);u16(entries.length);u16(entries.length);u32(centralSize);u32(localSize);u16(0);
  if(p!==total)throw Error("invalid_zip");return zip;
}
async function prepareBusinessZip(value,subtle=root.crypto?.subtle){
  const contents=businessContents(value),assets=[];
  for(const name of ASSET_NAMES){const bytes=contents[name];if(bytes.length>MAX_ASSET_BYTES)throw Error("invalid_assets");
    assets.push({name,size_bytes:bytes.length,sha256:await sha256(bytes,subtle)});}
  contents["manifest.json"]=new TextEncoder().encode(canonical({format_version:1,kind:"k01-local-business-site",project_id:BUSINESS_PROJECT_ID,assets}));
  const manifestSha256=await sha256(contents["manifest.json"],subtle),bytes=fixedZip(contents);
  return {bytes,manifestSha256,sha256:await sha256(bytes,subtle)};
}

class ProjectDraftPanel{
  constructor({get,element,active,urls=root.URL,BlobCtor=root.Blob,subtle=root.crypto?.subtle,setTimer=(fn,ms)=>setTimeout(fn,ms),clearTimer=id=>clearTimeout(id)}){
    Object.assign(this,{get,element,active,urls,BlobCtor,subtle,setTimer,clearTimer});this.opened=false;this.reviewed=null;this.url=null;this.timer=null;this.package=null;this.zipPending=null;
    get("projectDraftOpen").addEventListener("click",()=>this.open());
    get("projectDraftClose").addEventListener("click",()=>{const was=this.opened;this.close();if(was&&this.active())get("projectDraftOpen").focus?.();});
    for(const id of ["projectDraftTitleInput","projectDraftDescriptionInput",...businessFields.map(field=>field[0])])get(id).addEventListener("input",()=>this.changed());
    get("projectDraftMode").addEventListener("change",()=>{if(!this.opened||!this.active()){this.close();return;}this.clear();this.status("Шаблон изменён. Введи новый черновик.");});
    get("projectDraftServiceCount").addEventListener("change",()=>{if(!this.opened||!this.active()){this.close();return;}this.syncFields();this.changed();});
    get("projectDraftReview").addEventListener("click",()=>this.review());
    get("projectDraftDownload").addEventListener("click",()=>this.download());
    get("projectDraftZipPrepare").addEventListener("click",()=>void this.prepareZip());
    get("projectDraftZipDownload").addEventListener("click",()=>this.downloadZip());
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
  clearZip(){
    this.package=null;this.zipPending=null;this.get("projectDraftZipArea").hidden=true;
    this.get("projectDraftZipPrepare").disabled=true;this.get("projectDraftZipDownload").disabled=true;
    this.get("projectDraftZipDigest").textContent="";
  }
  clearResult(){
    this.release();this.clearZip();this.reviewed=null;for(const id of ["projectDraftPreviewTitle","projectDraftPreviewDescription","projectDraftPreviewAbout","projectDraftPreviewContact",...SERVICE_IDS.flatMap(n=>["projectDraftService"+n+"PreviewName","projectDraftService"+n+"PreviewDescription"])])this.get(id).textContent="";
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
      this.get("projectDraftBusinessPreview").hidden=false;this.get("projectDraftZipArea").hidden=false;this.get("projectDraftZipPrepare").disabled=false;
      this.get("projectDraftPreviewAbout").textContent=value.about;this.get("projectDraftPreviewContact").textContent=value.contact;
      value.services.forEach((service,i)=>{const n=i+1;this.get("projectDraftService"+n+"Preview").hidden=false;this.get("projectDraftService"+n+"PreviewName").textContent=service.name;this.get("projectDraftService"+n+"PreviewDescription").textContent=service.description;});
    }
    this.get("projectDraftJson").value=value.raw;
    this.get("projectDraftResult").hidden=false;this.get("projectDraftDownload").disabled=false;this.status("Проверен локальный черновик · "+value.bytes+" байт JSON. Проект не создан.");
  }
  freshBusiness(){
    if(!this.opened||!this.active()||this.reviewed?.kind!=="business-v1"||this.get("projectDraftResult").hidden)return null;
    let value;try{value=this.current();}catch(_){}
    if(!value||value.raw!==this.reviewed.raw){this.clearResult();this.status("Черновик изменился. Проверь заново.");return null;}
    return value;
  }
  async prepareZip(){
    if(this.zipPending)return;const value=this.freshBusiness();if(!value)return;
    const review=this.reviewed,task={};this.zipPending=task;this.package=null;this.release();
    this.get("projectDraftZipPrepare").disabled=true;this.get("projectDraftZipDownload").disabled=true;
    this.get("projectDraftZipDigest").textContent="";this.status("Проверяю локальный ZIP…");
    try{
      const data=await prepareBusinessZip(value,this.subtle);
      if(this.zipPending!==task||this.reviewed!==review||!this.freshBusiness())return;
      if(typeof this.BlobCtor!=="function")throw Error("zip_unavailable");
      const blob=new this.BlobCtor([data.bytes],{type:"application/zip"});if(blob.size!==data.bytes.length)throw Error("zip_unavailable");
      this.package={blob,review,filename:BUSINESS_PROJECT_ID+".zip"};
      this.get("projectDraftZipDigest").textContent="ZIP · "+blob.size+" байт · SHA-256: "+data.sha256+" · Манифест: "+data.manifestSha256;
      this.get("projectDraftZipDownload").disabled=false;this.status("ZIP подготовлен локально. Нажми «Скачать ZIP» для сохранения. Сайт не опубликован.");
    }catch(_){if(this.zipPending===task&&this.reviewed===review&&this.freshBusiness())this.status("Подготовить ZIP не удалось. Проверенный JSON доступен для внешнего локального CLI.");}
    finally{if(this.zipPending===task){this.zipPending=null;if(this.freshBusiness())this.get("projectDraftZipPrepare").disabled=false;}}
  }
  downloadZip(){
    const value=this.freshBusiness(),pack=this.package;if(!value||!pack||pack.review!==this.reviewed)return;
    this.release();let link=null;
    try{
      if(typeof this.urls?.createObjectURL!=="function"||typeof this.urls?.revokeObjectURL!=="function")throw Error("download_unavailable");
      link=this.element("a");if(!("download" in link)||typeof link.click!=="function")throw Error("download_unavailable");
      this.url=this.urls.createObjectURL(pack.blob);if(typeof this.url!=="string"||!this.url.startsWith("blob:"))throw Error("invalid_url");
      const url=this.url;link.href=url;link.download=pack.filename;link.hidden=true;this.get("projectDraftResult").append(link);link.click();
      if(!this.opened||!this.active()||this.url!==url)return;
      this.timer=this.setTimer(()=>{if(this.url===url)this.release();},REVOKE_MS);this.status("Запрошено скачивание ZIP. Проверь его в файлах устройства. Сайт не отправлен и не опубликован.");
    }catch(_){this.release();this.status("Скачивание ZIP недоступно. Сохрани проверенный JSON вручную для локального CLI.");}
    finally{try{link?.remove?.();}catch(_){}}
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
const api={MAX_TITLE,MAX_DESCRIPTION,MAX_REQUEST_BYTES,REVOKE_MS,build,buildBusiness,prepareBusinessZip,ProjectDraftPanel};if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.K01ProjectDraftUI=api;
})(globalThis);
