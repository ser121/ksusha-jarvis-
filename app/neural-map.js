/* Local bounded visual map of previously authorized records. Not a neural model. */
(function(root){
  "use strict";
  const AREAS=Object.freeze([
    {key:"people",label:"Люди",types:["fact"]},
    {key:"projects",label:"Проекты",types:["project"]},
    {key:"tasks",label:"Задачи",types:["task"]},
    {key:"ideas",label:"Решения",types:["decision"]},
    {key:"knowledge",label:"Привычки",types:["preference"]},
    {key:"notes",label:"События",types:["conversation_note","event"]},
  ].map(area=>Object.freeze({...area,types:Object.freeze(area.types)})));
  const LIMIT=1500, MATCH_LIMIT=20;
  const category=type=>AREAS.find(area=>area.types.includes(type))?.key||null;
  const validId=id=>typeof id==="string"&&id.length>0&&id.length<=128&&!/[\uD800-\uDFFF]/u.test(id)&&![".",".."].includes(id);
  function tally(records,limit){
    const counts=Object.fromEntries(AREAS.map(a=>[a.key,0])),seen=new Set();
    const length=Array.isArray(records)?records.length:0;
    let included=0,omitted=0;
    for(let i=0;i<Math.min(length,limit);i++){
      const row=records[i],key=category(row?.item_type);
      if(!row||row.status!=="active"||!key||!validId(row.id)||seen.has(row.id)){omitted++;continue;}
      seen.add(row.id);counts[key]++;included++;
    }
    return {counts,included,skipped:omitted,truncated:length>limit,received:length};
  }
  function model({status,records,aggregate,searchMode,searchItems,selected,savedId}){
    const ready=status==="loaded"&&Array.isArray(records);
    let count=ready?tally(records,LIMIT):null;
    let source="page_records";
    if(ready&&aggregate&&Number.isSafeInteger(aggregate.total_active)&&aggregate.total_active>=0&&aggregate.counts&&
       AREAS.flatMap(a=>a.types).every(t=>Number.isSafeInteger(aggregate.counts[t])&&aggregate.counts[t]>=0)){
      const counts=Object.fromEntries(AREAS.map(a=>[a.key,a.types.reduce((sum,t)=>sum+aggregate.counts[t],0)]));
      if(Object.values(counts).reduce((a,b)=>a+b,0)===aggregate.total_active&&aggregate.total_active>=count.included){
        count={...count,counts,included:aggregate.total_active,skipped:aggregate.omitted||0,truncated:aggregate.total_active>count.received};
        source="server_counts";
      }
    }
    const matches=searchMode==="ranked"&&Array.isArray(searchItems)?tally(searchItems,MATCH_LIMIT):null;
    // Resolve only the exact confirmed ID from current returned records. Do not retain ID in UI model.
    let saved=null;
    if(ready&&validId(savedId)){
      const rows=records.slice(0,LIMIT).filter(r=>r?.status==="active"&&r.id===savedId);
      if(rows.length===1)saved=category(rows[0].item_type);
    }
    return {status:ready?"loaded":status==="error"?"error":status==="loading"?"loading":"unloaded",
      counted:count?.included??null,received:count?.received??null,source,
      skipped:count?.skipped??0,truncated:count?.truncated??false,
      matched:matches?.included??null,matchReceived:matches?.received??null,
      nodes:AREAS.map(a=>({key:a.key,label:a.label,count:count?count.counts[a.key]:null,
        matches:matches?matches.counts[a.key]:null,selected:selected===a.key,saved:saved===a.key}))};
  }
  function projection(yaw,pitch,zoom){
    const y=Number.isFinite(yaw)?yaw:0,p=Number.isFinite(pitch)?Math.max(-45,Math.min(45,pitch)):0,
      z=Number.isFinite(zoom)?Math.max(.85,Math.min(1.12,zoom)):1;
    // Elliptical projection of a rotating logical category ring. It is not a brain mesh.
    return AREAS.map((a,i)=>{
      const theta=(i*60-90+y)*Math.PI/180;
      return {key:a.key,x:50+32*z*Math.cos(theta),y:50+31*z*(1-Math.abs(p)/180)*Math.sin(theta)};
    });
  }
  const api={AREAS,LIMIT,MATCH_LIMIT,model,projection};
  if(typeof module!=="undefined"&&module.exports)module.exports=api;
  else root.K01NeuralMap=api;
})(globalThis);
