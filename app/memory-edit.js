/* Exact raw-JSON editing contract. Never parse/reserialize content_json. */
(function(root) {
  "use strict";
  const CONTENT_MAX=16*1024, WRAPPER_MAX=64*1024;
  const bytes=text=>new TextEncoder().encode(text).byteLength;
  const unicode=text=>typeof text==="string" && !/[\uD800-\uDFFF]/u.test(text);
  const titleValid=text=>unicode(text) && !!text.trim() && [...text].length<=500;
  const contentValid=text=>unicode(text) && bytes(text)<=CONTENT_MAX && !!text.trim();
  const normalized=text=>text.replace(/\r\n?/g,"\n");
  function validateRecord(data,id,patch=false) {
    const keys=["id","title","content_json","revision","updated_at",...(patch?["changed"]:[])];
    if (!data || typeof data!=="object" || Array.isArray(data) ||
        Object.keys(data).length!==keys.length || keys.some(k=>!Object.prototype.hasOwnProperty.call(data,k)) ||
        data.id!==id || !titleValid(data.title) || !contentValid(data.content_json) ||
        !Number.isSafeInteger(data.revision) || data.revision<0 ||
        typeof data.updated_at!=="string" || !data.updated_at || data.updated_at.length>128 ||
        (patch && typeof data.changed!=="boolean")) throw new Error("Invalid edit record");
    return Object.freeze({...data});
  }
  function draft(record,title,content) {
    // Textareas normalize CRLF/CR. Preserve exact original raw value if the
    // displayed value is unchanged, including a title-only edit.
    const exactTitle=title===normalized(record.title)?record.title:title;
    const exactContent=content===normalized(record.content_json)?record.content_json:content;
    if (!titleValid(exactTitle) || !contentValid(exactContent)) throw new Error("Invalid edit fields");
    const payload={expected_revision:record.revision,title:exactTitle,content_json:exactContent};
    const body=JSON.stringify(payload);
    if(bytes(body)>WRAPPER_MAX)throw new Error("Edit request too large");
    return {payload:Object.freeze(payload),body};
  }
  function validateResult(data,record,payload) {
    const result=validateRecord(data,record.id,true);
    const changed=payload.title!==record.title || payload.content_json!==record.content_json;
    if (result.title!==payload.title || result.content_json!==payload.content_json ||
        result.changed!==changed || result.revision!==record.revision+(changed?1:0))
      throw new Error("Unconfirmed edit result");
    return result;
  }
  async function boundedJson(response,signal) {
    const abort=()=>{try{void response.body?.cancel().catch(()=>{});}catch(_){}};
    const mime=response.headers.get("content-type")?.split(";",1)[0].trim().toLowerCase();
    const length=response.headers.get("content-length");
    if (mime!=="application/json" || (length!==null && (!/^\d+$/.test(length)||Number(length)>WRAPPER_MAX)) ||
        !response.body || typeof response.body.getReader!=="function") {
      abort();throw new Error("Invalid edit response");
    }
    const reader=response.body.getReader(), chunks=[];
    let total=0, complete=false;
    try {
      while(true) {
        if(signal?.aborted)throw new Error("Cancelled");
        const {done,value}=await reader.read();
        if(signal?.aborted)throw new Error("Cancelled");
        if(done)break;
        if(!(value instanceof Uint8Array)||total+value.byteLength>WRAPPER_MAX)throw new Error("Edit response too large");
        total+=value.byteLength;chunks.push(value);
      }
      if(length!==null && total!==Number(length))throw new Error("Response length mismatch");
      const data=new Uint8Array(total);let offset=0;
      for(const chunk of chunks){data.set(chunk,offset);offset+=chunk.length;}
      const result=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(data));
      complete=true;return result;
    }finally{
      if(!complete){try{await reader.cancel();}catch(_){}}
      reader.releaseLock();
    }
  }
  const api={validateRecord,validateResult,draft,normalized,boundedJson};
  if(typeof module!=="undefined"&&module.exports)module.exports=api;
  else root.K01MemoryEdit=api;
})(globalThis);
