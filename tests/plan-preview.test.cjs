const test=require("node:test");
const assert=require("node:assert/strict");
const {webcrypto,createHash}=require("node:crypto");
const p=require("../app/plan-preview.js");
const ID="05afed1b-83e4-4ba2-a034-53085415b17a";
process.env.TZ="Europe/Moscow";
const rows=()=>[{id:"step2",tool:"memory.search_count",query:"  демо 😀 ",due:"2027-01-15T10:00",priority:2,parents:["step1"]},{id:"step1",tool:"clock.now",due:"2027-01-15T10:10",priority:0,parents:[]}];
function response(draft){const t=p.topology(draft);return {status:"validated_draft",enqueued:false,plan_enqueue_supported:false,intent_sha256:createHash("sha256").update(p.asciiCanonical(draft)).digest("hex"),draft,topological_order:t.order,earliest_eligible_at:t.earliest};}
test("explicit device local time, canonical query and transitive eligibility; no implicit date",()=>{
 const draft=p.build(ID,rows());assert.equal(draft.steps[0].due_at,"2027-01-15T07:10:00.000000+00:00");
 assert.equal(draft.steps[1].arguments.query,"демо 😀");assert.deepEqual(p.topology(draft),{order:["step1","step2"],earliest:{step1:"2027-01-15T07:10:00.000000+00:00",step2:"2027-01-15T07:10:00.000000+00:00"}});
 assert.throws(()=>p.localTime("2027-02-31T12:00"));assert.throws(()=>p.localTime(""));assert.throws(()=>p.localTime("2027-02-01T10:00Z"));
 const oldTZ=process.env.TZ;process.env.TZ="America/New_York";try{assert.throws(()=>p.localTime("2027-11-07T01:30"),/Неоднозначное/);assert.throws(()=>p.localTime("2027-03-14T02:30"),/Недействительное/);}finally{process.env.TZ=oldTZ;}
 const cyclic=rows();cyclic[1].parents=["step2"];assert.throws(()=>p.build(ID,cyclic),/Циклические/);
 assert.throws(()=>p.queryText("x\ny"));assert.throws(()=>p.queryText("a".repeat(161)));
});
test("8 bounded steps; rejects arbitrary tool, missing/duplicate predecessors and invalid priority",()=>{
 let r=Array.from({length:8},(_,i)=>({id:"step"+(i+1),tool:"memory.search_count",query:"😀".repeat(160),priority:2,due:"2027-01-15T10:00",parents:Array.from({length:i},(_,j)=>"step"+(j+1))}));
 assert.equal(p.build(ID,r).steps.length,8);assert.throws(()=>p.build(ID,[...r,r[0]]));
 for(const mut of [x=>x[0].tool="shell.exec",x=>x[0].priority="2",x=>x[0].parents=["step9"],x=>x[0].parents=["step2","step2"]]){
  const list=rows();mut(list);assert.throws(()=>p.build(ID,list));
 }
});
test("exact canonical response and recomputed digest; rejects altered status, arguments, graph and hash",async()=>{
 const draft=p.build(ID,rows());const good=response(draft);assert.equal(good.intent_sha256,"d323d06f8ae9bf483614a8eda4cc07a1111e37a494d579691ff4c3d56be2dfe3");assert.deepEqual((await p.validated(good,draft,webcrypto.subtle)).order,["step1","step2"]);
 for(const mutate of [x=>x.enqueued=true,x=>x.plan_enqueue_supported=true,x=>x.draft.steps[1].arguments.query="wrong",x=>x.topological_order.reverse(),x=>x.earliest_eligible_at.step2=x.earliest_eligible_at.step2.replace("07:10","07:00"),x=>x.intent_sha256="0".repeat(64),x=>x.extra="unexpected"]){
  const copy=structuredClone(good);mutate(copy);await assert.rejects(p.validated(copy,draft,webcrypto.subtle));
 }
});
class E{constructor(){this.handlers={};this.children=[];this.value="";this.disabled=false;this.hidden=true;this.textContent="";}addEventListener(k,f){this.handlers[k]=f;}append(...x){this.children.push(...x);}replaceChildren(...x){this.children=x;}setAttribute(k,v){this[k]=v;}}
test("explicit POST once; edits abort stale response; close removes all private fields and input",async()=>{
 const els=new Map(),calls=[];let release,active=true;
 const get=id=>{if(!els.has(id))els.set(id,new E());return els.get(id);};
 const panel=new p.PlanPreview({get,element:()=>new E(),api:(path,opts,limit)=>{calls.push({path,opts,limit});return new Promise(r=>release=r)},active:()=>active,crypto:webcrypto});
 panel.open();assert.equal(calls.length,0);panel.rows[0].due="2027-01-15T10:00";panel.rows[0].utc=p.localTime(panel.rows[0].due);const pending=panel.submit();assert.equal(calls.length,1);
 assert.equal(calls[0].path,"/agent/plans/preview");assert.equal(calls[0].opts.method,"POST");assert.equal(calls[0].limit,32*1024);
 panel.invalidate();assert.equal(calls[0].opts.signal.aborted,true);release(response(JSON.parse(calls[0].opts.body)));await pending;
 assert.equal(get("planPreviewResult").hidden,true);
 panel.rows=rows().map(r=>({...r,utc:p.localTime(r.due)}));const second=panel.submit();release(response(JSON.parse(calls[1].opts.body)));await second;
 assert.equal(get("planPreviewResult").hidden,false);assert.equal(calls.length,2);
 active=false;panel.close();assert.equal(panel.rows.length,0);assert.equal(panel.planId,null);assert.equal(get("planPreviewRows").children.length,0);assert.equal(get("planPreviewResult").children.length,0);
});
test("local UTC change blocks sending until shown again; wall timeout aborts with no retry",async()=>{
 const els=new Map(),calls=[];let tick,release,cleared=0;
 const get=id=>{if(!els.has(id))els.set(id,new E());return els.get(id);};
 const panel=new p.PlanPreview({get,element:()=>new E(),api:(path,opts)=>{calls.push(opts);return new Promise(r=>release=r)},active:()=>true,crypto:webcrypto,setTimer:f=>{tick=f;return 5},clearTimer:n=>{assert.equal(n,5);cleared++}});
 panel.open();panel.rows[0].due="2027-01-15T10:00";
 await panel.submit();assert.equal(calls.length,0);assert.match(get("planPreviewStatus").textContent,/Изменилось/);
 const pending=panel.submit();assert.equal(calls.length,1);tick();assert.equal(calls[0].signal.aborted,true);assert.match(get("planPreviewStatus").textContent,/20 секунд/);
 release(response(JSON.parse(calls[0].body)));await pending;assert.equal(get("planPreviewResult").hidden,true);assert.equal(cleared,1);
});
test("verified artifact exact ASCII Cyrillic/emoji bytes match offline Python fixture and max draft",async()=>{
 const draft=p.build(ID,rows()),out=await p.validated(response(draft),draft,webcrypto.subtle);
 assert.equal(createHash("sha256").update(out.artifact).digest("hex"),"181f4e9898469fd035d9fb29e847472454de0977ebf1a99bc43594dd66917cdb");
 assert.equal(out.artifact,p.asciiCanonical({artifact_version:1,kind:"k01-plan-draft",intent_sha256:out.digest,draft})+"\n");
 assert.match(out.artifact,/\\u0434\\u0435\\u043c\\u043e \\ud83d\\ude00/);
 const large=p.build(ID,Array.from({length:8},(_,i)=>({id:"step"+(i+1),tool:"memory.search_count",query:"😀".repeat(160),priority:2,due:"2027-01-15T10:00",parents:Array.from({length:i},(_,j)=>"step"+(j+1))})));
 const verified=await p.validated(response(large),large,webcrypto.subtle);
 assert.ok(new TextEncoder().encode(verified.artifact).length<=24*1024+512);
});
test("local download only after verified preview, stale/edit/close blocked, no extra HTTP",async()=>{
 const els=new Map(),calls=[],downloads=[];let release,active=true;
 const get=id=>{if(!els.has(id))els.set(id,new E());return els.get(id);};
 const panel=new p.PlanPreview({get,element:()=>new E(),api:(path,opts)=>{calls.push(opts);return new Promise(r=>release=r)},active:()=>active,crypto:webcrypto,
  downloadArtifact:(text,name)=>downloads.push({text,name})});
 panel.open();assert.equal(downloads.length,0);
 panel.rows=rows().map(r=>({...r,utc:p.localTime(r.due)}));
 let pending=panel.submit();assert.equal(downloads.length,0);
 const draft=JSON.parse(calls[0].body);release(response(draft));await pending;
 const result=get("planPreviewResult");assert.equal(result.hidden,false);assert.equal(downloads.length,0);
 const warning=result.children.at(-2),button=result.children.at(-1);
 assert.match(warning.textContent,/без шифрования/);assert.match(warning.textContent,/SHA-256/);
 assert.equal(button.textContent,"Скачать проверенный черновик");
 button.handlers.click();
 assert.equal(downloads.length,1);assert.equal(downloads[0].name,"k01-plan-"+draft.plan_id+".json");
 assert.equal(downloads[0].text,p.asciiCanonical({artifact_version:1,kind:"k01-plan-draft",intent_sha256:response(draft).intent_sha256,draft})+"\n");
 assert.equal(calls.length,1);
 panel.invalidate();button.handlers.click();assert.equal(downloads.length,1);
 pending=panel.submit();release(response(JSON.parse(calls[1].body)));await pending;
 const second=result.children.at(-1);active=false;panel.close();second.handlers.click();
 assert.equal(downloads.length,1);assert.equal(calls.length,2);assert.equal(result.children.length,0);
});
