const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
const ui = require("../app/ui-state.js");
const recorder = require("../app/voice-recorder.js");
const pcm = require("../app/voice-pcm.js");
const turnPreview = require("../app/voice-turn-preview.js");
const output = require("../app/voice-output.js");
const localSpeech = require("../app/voice-local-speech.js");
const edit = require("../app/memory-edit.js");
const manualMemory=require("../app/memory-manual-draft.js");
const avatarStage = require("../app/avatar-stage.js");
const avatarGLB=require("../app/avatar-glb.js");
const avatarFixture=require("../app/avatar-fixture.js");
const avatarSkin=require("../app/avatar-skin.js"),avatarSkinFixture=require("../app/avatar-skin-fixture.js");
const avatarMorph=require("../app/avatar-morph.js"),avatarMorphFixture=require("../app/avatar-morph-fixture.js");
const neuralMap = require("../app/neural-map.js");
const neuralVolume = require("../app/neural-volume.js");
const folderBrowser=require("../app/folder-browser.js");
const folderGraph=require("../app/folder-graph.js");
const linksUI=require("../app/memory-links.js");
const attachmentsUI=require("../app/memory-attachments.js");
const reminderUI=require("../app/reminder-ui.js");
const agentControls=require("../app/agent-controls.js");
const agentStatus=require("../app/agent-status.js");
const agentNotifications=require("../app/agent-notifications.js");
const planPreview=require("../app/plan-preview.js");
const planRuntimeUI=require("../app/plan-runtime-ui.js");
const coreReadinessUI=require("../app/core-readiness-ui.js");
const platformAuthUI=require("../app/platform-auth-ui.js");
const textStatsUI=require("../app/text-stats.js");
const projectDraftUI=require("../app/project-draft-ui.js");
const source = name => fs.readFileSync(path.join(__dirname, "../app", name), "utf8");

test("memory folders filter only active real items, including Cyrillic", () => {
  const records = [
    {id:"1",status:"active",item_type:"project",title:"Ксюша",content:"Система K-01"},
    {id:"2",status:"active",item_type:"fact",title:"Факт",content:"Тест"},
    {id:"3",status:"archived",item_type:"project",title:"Ксюша",content:"Старое"},
  ];
  assert.deepEqual(ui.memoryItems(records, "projects", "КСЮША система").map(x=>x.id), ["1"]);
  assert.deepEqual(ui.memoryItems(records, null, "тест").map(x=>x.id), ["2"]);
  assert.equal(ui.memoryItems(records).length, 2);
});

test("logout aborts old requests and invalidates their generation", () => {
  const gate = new ui.SessionGate();
  const first = gate.start(), snap = gate.snapshot();
  assert.equal(gate.valid(first), true);
  gate.end();
  assert.equal(snap.signal.aborted, true);
  const second = gate.start();
  assert.equal(gate.valid(first), false);
  assert.equal(gate.valid(second), true);
});

test("service worker never handles private APIs and preserves other app caches", async () => {
  const handlers = {}, deleted = [];
  const self = {registration:{scope:"https://k01.example/app/"}, addEventListener:(name,fn)=>handlers[name]=fn,
    clients:{claim(){}}, skipWaiting(){}};
  const caches = {keys:async()=>["k01-shell-v2","k01-shell-v3","k01-shell-v4","k01-shell-v5","k01-shell-v6","k01-shell-v7","k01-shell-v8","k01-shell-v9","k01-shell-v10","k01-shell-v11","k01-shell-v12","k01-shell-v13","k01-shell-v14","k01-shell-v15","k01-shell-v16","k01-shell-v17","k01-shell-v18","k01-shell-v19","k01-shell-v20","k01-shell-v21","k01-shell-v22","k01-shell-v23","k01-shell-v24","k01-shell-v25","k01-shell-v26","k01-shell-v27","k01-shell-v28","k01-shell-v29","k01-shell-v30","k01-shell-v31","k01-shell-v32","k01-shell-v33","k01-shell-v34","k01-shell-v35","k01-shell-v36","k01-shell-v37","k01-shell-v38","k01-shell-v39","k01-shell-v40","k01-shell-v41","k01-shell-v42","k01-shell-v43","k01-shell-v44","k01-shell-v45","k01-shell-v46","k01-shell-v47","k01-shell-v48","k01-shell-v49","k01-shell-v50","k01-shell-v51","k01-shell-v52","k01-shell-v53","unrelated-cache"],
    delete:async key=>deleted.push(key), open:async()=>({match:async()=>"static",addAll:async()=>{}})};
  vm.runInNewContext(source("sw.js"), {self,caches,URL,fetch:()=>{throw new Error("unexpected network");}});
  for (const [method,url] of [["GET","https://k01.example/v2/memory"],["GET","https://k01.example/v2/memory/page?folder=all&offset=0&limit=20"],["GET","https://k01.example/v2/memory/folders?category=projects"],["GET","https://k01.example/v2/memory/folders/entries?category=projects"],["GET","https://k01.example/v2/memory/attachments?item_id=record"],["GET","https://k01.example/v2/memory/attachments/capabilities"],["GET","https://k01.example/v2/memory/attachments/fixture/download"],["POST","https://k01.example/v2/memory/attachments"],["POST","https://k01.example/v2/memory/attachments/fixture/archive"],["GET","https://k01.example/v2/memory/links?item_id=record"],["GET","https://k01.example/v2/memory/links/capabilities"],["POST","https://k01.example/v2/memory/links/fixture/archive"],["POST","https://k01.example/v2/memory/links"],["GET","https://k01.example/v2/memory/search/ranked?q=secret"],["POST","https://k01.example/v2/memory/search/ranked"],["GET","https://k01.example/auth/session"],["GET","https://k01.example/v2/memory/suggestions/review?limit=20"],["POST","https://k01.example/v2/memory/suggestions/id/decision"],
    ["GET","https://k01.example/v2/memory/items/1/edit"],["PATCH","https://k01.example/v2/memory/items/1/edit"],["POST","https://k01.example/voice/synthesize"],["POST","https://k01.example/voice/transcribe"],["GET","https://k01.example/voice/capabilities"],["GET","https://k01.example/core/persona"],["GET","https://k01.example/agent/tasks"],["GET","https://k01.example/agent/worker/status"],["GET","https://k01.example/agent/queue/page?filter=all"],["GET","https://k01.example/agent/notifications/page?filter=all"],["GET","https://k01.example/chat"],["POST","https://k01.example/chat"],["GET","https://k01.example/agent/task-controls/capabilities"],["GET","https://k01.example/agent/tasks/fixture/control"],["GET","https://k01.example/agent/tasks/fixture/dependency-candidates"],["POST","https://k01.example/agent/tasks/fixture/dependencies"],["POST","https://k01.example/agent/tasks/fixture/control"],["POST","https://k01.example/app/app.js"],
    ["GET","https://k01.example/app/app.js?private=1"],["GET","https://other.example/app/app.js"]]) {
    let intercepted = false;
    handlers.fetch({request:{method,url},respondWith:()=>{intercepted=true;}});
    assert.equal(intercepted,false);
  }
  let response;
  handlers.fetch({request:{method:"GET",url:"https://k01.example/app/app.js"},respondWith:p=>response=p});
  assert.equal(await response,"static");
  handlers.fetch({request:{method:"GET",url:"https://k01.example/app/platform-auth-ui.js"},respondWith:p=>response=p});
  assert.equal(await response,"static");
  handlers.fetch({request:{method:"GET",url:"https://k01.example/app/memory-manual-draft.js"},respondWith:p=>response=p});
  assert.equal(await response,"static");
  handlers.fetch({request:{method:"GET",url:"https://k01.example/app/project-draft-ui.js"},respondWith:p=>response=p});
  assert.equal(await response,"static");
  handlers.fetch({request:{method:"GET",url:"https://k01.example/app/text-stats.js"},respondWith:p=>response=p});
  assert.equal(await response,"static");
  let activated; handlers.activate({waitUntil:p=>activated=p}); await activated;
  assert.deepEqual(deleted,["k01-shell-v2","k01-shell-v3","k01-shell-v4","k01-shell-v5","k01-shell-v6","k01-shell-v7","k01-shell-v8","k01-shell-v9","k01-shell-v10","k01-shell-v11","k01-shell-v12","k01-shell-v13","k01-shell-v14","k01-shell-v15","k01-shell-v16","k01-shell-v17","k01-shell-v18","k01-shell-v19","k01-shell-v20","k01-shell-v21","k01-shell-v22","k01-shell-v23","k01-shell-v24","k01-shell-v25","k01-shell-v26","k01-shell-v27","k01-shell-v28","k01-shell-v29","k01-shell-v30","k01-shell-v31","k01-shell-v32","k01-shell-v33","k01-shell-v34","k01-shell-v35","k01-shell-v36","k01-shell-v37","k01-shell-v38","k01-shell-v39","k01-shell-v40","k01-shell-v41","k01-shell-v42","k01-shell-v43","k01-shell-v44","k01-shell-v45","k01-shell-v46","k01-shell-v47","k01-shell-v48","k01-shell-v49","k01-shell-v50","k01-shell-v51","k01-shell-v52"]);
});

class Element {
  constructor() {this.handlers={};this.children=[];this.dataset={};this.hidden=false;this.disabled=false;this.value="";this.textContent="";this.style={};this.classList={toggle(){}};}
  addEventListener(type,fn){this.handlers[type]=fn;}
  querySelector(sel){return this.sub?.[sel] || (this.sub={...this.sub,[sel]:new Element()})[sel];}
  append(...children){this.children.push(...children);}
  replaceChildren(...children){this.children=children;}
  scrollIntoView(){}
  focus(options){this.focused=options||true;}
  setAttribute(){}
  removeAttribute(name){delete this[name];}
  pause(){}
}
function browserFixture({memoryError=false,extraMemory=[],stt=false,decoder=null,tts=false,answer="Старый приватный ответ",agentOverride=null,speechSynthesis=null,Utterance=null,storage=new Map(),tabStorage=new Map(),storageUnavailable=false,storageWriteDenied=false,logoutOffline=false,loginStatus="authenticated",sessionStatus=200,sessionPayload="authenticated",sessionAfterPost=null,location={protocol:"https:",hostname:"fixture.example"},platformCredential=null}={}){
  const elements = new Map([...source("index.html").matchAll(/id="([^"]+)"/g)].map(m=>["#"+m[1],new Element()]));
  for (const extra of [".status-right",".chat-status span","#chatForm button"]) elements.set(extra,new Element());
  const folders = Object.keys(ui.FOLDERS).map(folder=>{const el=new Element();el.dataset.folder=folder;return el;});
  const nav = ["home","chat","memory","work","more"].map(view=>{const el=new Element();el.dataset.view=view;return el;});
  const brand=elements.get("#brandHome");brand.dataset.view="home";
  const windowEvents={}, documentEvents={}, requests=[], searches=[], reviews=[], decisions=[], manualCreates=[], transcriptions=[], syntheses=[], edits=[], links=[], revoked=[], timers=new Map();
  let timerId=0;
  const fakeSetTimeout=fn=>{timers.set(++timerId,fn);return timerId;};
  const fakeClearTimeout=id=>timers.delete(id);
  const document={querySelector:s=>{if(!elements.has(s))throw new Error("missing "+s);return elements.get(s);},
    querySelectorAll:s=>s===".branch"?folders:s===".branch small"?folders.map(e=>e.querySelector("small")):s==="[data-view]"?[brand,...nav]:nav,
    createElement:()=>new Element(),addEventListener:(n,fn)=>documentEvents[n]=fn};
  let pendingChat, queued=false, posted=false;
  const response=(data,status=200)=>({ok:status<300,status,json:async()=>data});
  const fetch=async (url,options={})=>{
    requests.push({url,options});
    if (url==="/auth/session") {
      if(options.method==="DELETE"&&logoutOffline)throw new Error("offline");
      if(options.method==="POST"){posted=true;return new Response(JSON.stringify({status:loginStatus}),{status:200});}
      if(options.method==="DELETE")return response({status:"signed_out"});
      const status=posted&&sessionAfterPost!==null?sessionAfterPost:sessionStatus;
      if(status==="offline")throw new Error("fixture private network detail");
      return new Response(JSON.stringify({status:sessionPayload}),{status});
    }
    if (url==="/health") return response({status:"healthy",ai_configured:false});
    if (url==="/voice/capabilities") return response({transcription:stt,synthesis:tts,locale:"ru-RU",
      transcription_external:stt,transcription_audio_type:"audio/wav",transcription_sample_rate:16000,
      transcription_max_audio_bytes:960044,synthesis_external:tts,synthesis_audio_type:"audio/mpeg",max_synthesis_chars:500});
    if (url==="/voice/synthesize") return new Promise((resolve,reject)=>{
      syntheses.push({url,options,resolve,reject});
    });
    if (url==="/voice/transcribe") return new Promise((resolve,reject)=>{
      transcriptions.push({url,options,resolve:(data,status=200)=>resolve(response(data,status)),reject});
    });
    if(url.startsWith("/v2/memory/links"))return new Promise((resolve,reject)=>{
      links.push({url,options,resolve:(data,status=200)=>resolve(new Response(JSON.stringify(data),{status,headers:{"Content-Type":"application/json"}})),reject});
    });
    if (url.startsWith("/v2/memory/items/") && url.endsWith("/edit")) return new Promise((resolve,reject)=>{
      edits.push({url,options,resolve:(data,status=200)=>resolve(new Response(JSON.stringify(data),{status,headers:{"Content-Type":"application/json"}})),reject});
    });
    if (url.startsWith("/v2/memory/page?")) {
      if(memoryError)return new Response(JSON.stringify({detail:"unavailable"}),{status:500,headers:{"Content-Type":"application/json"}});
      const p=new URL(url,"https://fixture.invalid").searchParams,folder=p.get("folder"),offset=Number(p.get("offset")),limit=Number(p.get("limit"));
      const all=[{id:"1",status:"active",item_type:"project",title:"Синтетический проект",content:"fixture"},...extraMemory].filter(x=>x.status==="active");
      const counts=Object.fromEntries(Object.values(ui.FOLDERS).flatMap(f=>f.types).map(t=>[t,all.filter(x=>x.item_type===t).length]));
      const rows=folder==="all"?all:all.filter(x=>ui.FOLDERS[folder].types.includes(x.item_type));
      const items=rows.slice(offset,offset+limit).map(x=>({id:x.id,item_type:x.item_type,status:x.status,title:x.title,content:typeof x.content==="string"?x.content:JSON.stringify(x.content),item_key:x.item_key??null,valid_until:x.valid_until??null,preview_truncated:false}));
      return new Response(JSON.stringify({folder,offset,limit,total_active:all.length,counts,page_total:rows.length,scanned:items.length,omitted:0,
        next_offset:offset+items.length<rows.length?offset+items.length:null,pagination_limited:false,items}),{headers:{"Content-Type":"application/json"}});
    }
    if(url==="/v2/memory")throw new Error("unbounded legacy route forbidden");
    if (url==="/v2/memory/search/ranked" && options.method==="POST") return new Promise((resolve,reject)=>{
      searches.push({url,options,resolve:(data,status=200)=>resolve(response(data,status)),reject});
    });
    if(url==="/v2/memory/suggestions"&&options.method==="POST")return new Promise((resolve,reject)=>{manualCreates.push({url,options,resolve:(data,status=200)=>resolve(new Response(JSON.stringify(data),{status,headers:{"Content-Type":"application/json"}})),reject});});
    if (url==="/v2/memory/suggestions/review?limit=20") return new Promise((resolve,reject)=>{
      reviews.push({url,options,resolve:(data,status=200)=>resolve(response(data,status)),reject});
    });
    if (url.startsWith("/v2/memory/suggestions/") && url.endsWith("/decision") && options.method==="POST") return new Promise((resolve,reject)=>{
      decisions.push({url,options,resolve:(data,status=200)=>resolve(response(data,status)),reject});
    });
    if(url==="/agent/reminders"&&options.method!=="POST")return new Response(JSON.stringify({items:[],total:0,due_queued:0,upcoming:0,omitted:0,truncated:false,server_now:"2026-12-25T00:00:00+00:00",delivery:"in_app_only"}),{headers:{"Content-Type":"application/json"}});
    if(agentOverride&&url.startsWith("/agent/")){const result=agentOverride(url,options);if(result!==undefined)return result;}
    const observed="2026-12-25T00:00:00.000000+00:00";
    const jsonData=data=>new Response(JSON.stringify(data),{headers:{"Content-Type":"application/json"}});
    if(url==="/agent/worker/status")return jsonData({available:true,migration_required:false,schema_version:3,observation:"not_started",observed_at:observed,heartbeat:null});
    if(url.startsWith("/agent/queue/page?")){
      const scope=new URL(url,"https://fixture.invalid").searchParams.get("filter");
      const totals={all:Number(queued),queued:Number(queued),running:0,succeeded:0,failed:0,cancelled:0,paused:0,blocked:0,waiting:0,due:Number(queued),eligible:Number(queued)};
      const item={id:"00000000-0000-0000-0000-000000000001",tool:"clock.now",status:"queued",due_at:observed,priority:0,paused:false,control_revision:0,dependency_state:"ready",is_due:true};
      return jsonData({available:true,migration_required:false,schema_version:3,filter:scope,after:null,next_after:null,items:totals[scope]?[item]:[],totals,observed_at:observed});
    }
    if(url==="/agent/tasks"&&options.method==="POST"){queued=true;return jsonData({id:"00000000-0000-0000-0000-000000000001",status:"queued"});}
    if(url==="/agent/tasks")throw new Error("legacy queue forbidden for v3");
    if (url==="/chat") return new Promise((resolve,reject)=>{pendingChat={resolve,reject};});
    throw new Error("unexpected "+url);
  };
  class FakeRecorder {
    constructor(){this.state="inactive";this.mimeType="audio/mp4";}
    start(){this.state="recording";}
    stop(){this.state="inactive";this.ondataavailable?.({data:new Blob(["synthetic"],{type:"audio/mp4"})});this.onstop?.();}
  }
  const window={location,localStorage:{getItem:key=>{if(storageUnavailable)throw Error("blocked");return storage.get(key)??null;},setItem:(key,value)=>{if(storageUnavailable||storageWriteDenied)throw Error("blocked");storage.set(key,value);},removeItem:key=>{if(storageUnavailable)throw Error("blocked");storage.delete(key);}},sessionStorage:{getItem:key=>tabStorage.get(key)??null,setItem:(key,value)=>tabStorage.set(key,value),removeItem:key=>tabStorage.delete(key)},K01UI:ui,K01VoiceRecorder:recorder,K01VoicePCM:pcm,K01VoiceTurnPreview:turnPreview,K01VoiceOutput:output,K01LocalSpeech:localSpeech,K01MemoryEdit:edit,K01ManualMemoryDraft:manualMemory,K01MemoryLinks:linksUI,K01MemoryAttachments:attachmentsUI,K01AvatarStage:avatarStage,K01AvatarGLB:avatarGLB,K01AvatarFixture:avatarFixture,K01AvatarSkin:avatarSkin,K01AvatarSkinFixture:avatarSkinFixture,K01AvatarMorph:avatarMorph,K01AvatarMorphFixture:avatarMorphFixture,K01NeuralMap:neuralMap,K01NeuralVolume:neuralVolume,K01FolderBrowser:folderBrowser,K01FolderGraph:folderGraph,K01ReminderUI:reminderUI,K01AgentControls:agentControls,K01AgentStatus:agentStatus,K01AgentNotifications:agentNotifications,K01PlanPreview:planPreview,K01PlanRuntimeUI:planRuntimeUI,K01CoreReadinessUI:coreReadinessUI,K01PlatformAuthUI:platformAuthUI,K01TextStats:textStatsUI,K01ProjectDraftUI:projectDraftUI,isSecureContext:true,URL:{createObjectURL:blob=>URL.createObjectURL(blob),revokeObjectURL:url=>{revoked.push(url);URL.revokeObjectURL(url);}},
    MediaRecorder:FakeRecorder,OfflineAudioContext:decoder,PublicKeyCredential:platformCredential,speechSynthesis,SpeechSynthesisUtterance:Utterance,
    addEventListener:(n,fn)=>windowEvents[n]=fn,scrollTo(){}};
  vm.runInNewContext(source("app.js"), {window,document,navigator:{mediaDevices:{getUserMedia:async()=>({getTracks:()=>[{stop(){}}]})}},fetch,AbortController,URL,Blob,console,setTimeout:fakeSetTimeout,clearTimeout:fakeClearTimeout,encodeURIComponent});
  return {elements,folders,nav,windowEvents,documentEvents,document,requests,searches,reviews,decisions,manualCreates,transcriptions,syntheses,edits,links,revoked,
    flushTimers:()=>{const pending=[...timers.values()];timers.clear();for(const fn of pending) void fn();},
    resolveChat:(data={status:"success",answer},status=200)=>pendingChat.resolve(new Response(JSON.stringify(data),{status,headers:{"Content-Type":"application/json"}})),
    resolveChatRaw:response=>pendingChat.resolve(response),rejectChat:error=>pendingChat.reject(error)};
}
const tick=()=>new Promise(resolve=>setImmediate(resolve));

test("authenticated PWA loads actual memory and task queue; ignores late private chat after logout", async () => {
  const f=browserFixture();
  assert.equal(f.requests.length,0);
  await f.windowEvents.load(); await tick();
  f.nav[2].handlers.click(); await tick();
  assert.equal(f.elements.get("#memoryCount").textContent,"1 активная запись");
  f.folders[1].handlers.click();
  const row=f.elements.get("#folderItems").children[0];
  assert.equal(row.children[0].textContent,"Синтетический проект");
  f.nav[3].handlers.click(); await tick();
  f.elements.get("#agentAdd").handlers.click(); await tick(); await tick();
  assert.equal(f.elements.get("#agentTaskList").children[0].children[1].textContent,"В очереди");
  f.nav[1].handlers.click();
  f.elements.get("#messageInput").value="Секретное синтетическое сообщение";
  const send=f.elements.get("#chatForm").handlers.submit({preventDefault(){}});
  await tick();
  await f.elements.get("#logoutButton").handlers.click();
  assert.equal(f.elements.get("#folderItems").children.length,0);
  assert.equal(f.elements.get("#agentTaskList").children.length,0);
  f.resolveChat(); await send;
  assert.equal(f.elements.get("#messages").children.length,1);
  assert.ok(f.requests.every(request=>request.options.cache==="no-store"));
});


async function openChat(f){await f.windowEvents.load();await tick();f.nav[1].handlers.click();}
function sendChat(f,text){f.elements.get("#messageInput").value=text;return f.elements.get("#chatForm").handlers.submit({preventDefault(){}});}
const chatNotice=f=>f.elements.get("#chatRequestStatus").textContent;
const chatRows=f=>f.elements.get("#messages").children;
const chatCalls=f=>f.requests.filter(r=>r.url==="/chat");
const privateChatMarker="synthetic-provider-private-marker-not-for-display";
test("CORE status failures are fixed service notices, never assistant/history/speech; restore is manual and non-overwriting",async()=>{
  const cases=[[429,/лимит попыток/],[503,/временно недоступно/],[502,/Модель не вернула/],[504,/Время ожидания/],[422,/не принял формат/],[null,/Проверь связь/]];
  for(const [status,label] of cases){
    const f=browserFixture();await openChat(f);const initialRows=chatRows(f).length;
    const send=sendChat(f,"Синтетический неудачный запрос");await tick();
    const call=chatCalls(f)[0];assert.equal(call.options.redirect,"error");assert.equal(call.options.cache,"no-store");assert.equal(call.options.credentials,"same-origin");
    f.elements.get("#messageInput").value="Новый несвязанный черновик";f.elements.get("#messageInput").handlers.input();
    if(status===null)f.rejectChat(Error(privateChatMarker));else f.resolveChat({detail:privateChatMarker},status);
    await send;
    assert.match(chatNotice(f),label);assert.match(chatNotice(f),/Автоматического повтора нет/);assert.match(chatNotice(f),/квота — использована/);
    assert.ok(!chatNotice(f).includes(privateChatMarker));assert.equal(chatRows(f).length,initialRows+1);
    assert.equal(chatRows(f).at(-1).className,"message user");assert.equal(chatRows(f).at(-1).children.length,2);
    assert.equal(chatCalls(f).length,1);assert.equal(f.elements.get("#speechPanel").hidden,true);
    const restore=f.elements.get("#chatRestoreDraft"),input=f.elements.get("#messageInput");
    assert.equal(restore.hidden,false);assert.equal(restore.disabled,true);restore.handlers.click();
    assert.equal(input.value,"Новый несвязанный черновик");assert.equal(chatCalls(f).length,1);
    input.value="";input.handlers.input();assert.equal(restore.disabled,false);restore.handlers.click();
    assert.equal(input.value,"Синтетический неудачный запрос");assert.equal(restore.hidden,true);assert.match(chatNotice(f),/Отправка только вручную/);assert.equal(chatCalls(f).length,1);
    const next=sendChat(f,"Следующий отдельный запрос");await tick();assert.deepEqual(JSON.parse(chatCalls(f)[1].options.body).history,[]);
    f.resolveChat({status:"success",answer:"Подтверждённый ответ"});await next;
    assert.equal(chatRows(f).at(-1).children[1].textContent,"Подтверждённый ответ");assert.equal(chatRows(f).at(-1).children.length,3);
    assert.equal(f.elements.get("#chatRequestState").hidden,true);
  }
});
test("CORE rejects malformed/oversized success without fake assistant and never parses error body",async()=>{
  const f=browserFixture();await openChat(f);const initialRows=chatRows(f).length;
  let parsed=0,cancelled=0;
  const denied=sendChat(f,"Первый");await tick();
  f.resolveChatRaw({ok:false,status:502,json:async()=>{parsed++;return {detail:privateChatMarker};},body:{cancel:()=>{cancelled++;return Promise.resolve();}}});
  await denied;assert.equal(parsed,0);assert.equal(cancelled,1);assert.equal(chatRows(f).length,initialRows+1);
  for(const response of [{answer:privateChatMarker},{status:"success",answer:" "},{status:"success",answer:"x".repeat(10001)},
      {status:"success",answer:"x".repeat(100000)}]){
    const before=chatRows(f).length,p=sendChat(f,"Проверка формы");await tick();f.resolveChat(response);await p;
    assert.match(chatNotice(f),/не подтвердил корректный ответ/);assert.ok(!chatNotice(f).includes(privateChatMarker));
    assert.equal(chatRows(f).length,before+1);assert.equal(chatRows(f).at(-1).className,"message user");
  }
  const before=chatCalls(f).length,rows=chatRows(f).length;
  await sendChat(f,"я".repeat(10001));assert.equal(chatCalls(f).length,before);assert.equal(chatRows(f).length,rows);
  assert.match(chatNotice(f),/Оно не отправлено/);assert.equal(f.elements.get("#messageInput").value.length,10001);
});
test("CORE navigation/hide discard temporary restore and suppress late result; 401 returns to login",async()=>{
  for(const how of ["navigate","hide"]){
    const f=browserFixture();await openChat(f);const pending=sendChat(f,"Закрываем экран");await tick();
    if(how==="navigate")f.nav[0].handlers.click();else{f.document.hidden=true;f.documentEvents.visibilitychange();}
    assert.equal(chatCalls(f)[0].options.signal.aborted,true);
    assert.match(chatNotice(f),/Ожидание прервано/);assert.equal(f.elements.get("#chatRestoreDraft").hidden,true);
    f.resolveChat({status:"success",answer:privateChatMarker});await pending;
    assert.equal(chatRows(f).at(-1).className,"message user");assert.ok(!chatNotice(f).includes(privateChatMarker));
    if(how==="navigate")f.nav[1].handlers.click();else{f.document.hidden=false;f.documentEvents.visibilitychange();}
    const denied=sendChat(f,"Новое сообщение");await tick();f.resolveChat({detail:privateChatMarker},401);await denied;
    assert.equal(f.elements.get("#mainApp").hidden,true);assert.equal(f.elements.get("#loginScreen").hidden,false);
    assert.equal(f.elements.get("#chatRequestState").hidden,true);assert.equal(f.elements.get("#chatRestoreDraft").hidden,true);assert.equal(chatRows(f).length,1);
  }
  const f=browserFixture();await openChat(f);const pending=sendChat(f,"Неподтверждённый запрос");await tick();f.resolveChat({detail:privateChatMarker},503);await pending;
  assert.equal(f.elements.get("#chatRestoreDraft").hidden,false);f.nav[0].handlers.click();f.nav[1].handlers.click();
  assert.equal(f.elements.get("#chatRestoreDraft").hidden,true);assert.equal(f.elements.get("#messageInput").value,"");
});


test("same owner epoch still handles late 401; an older session cannot end a newer login",async()=>{
  const f=browserFixture();await openChat(f);const pending=sendChat(f,"Старый запрос");await tick();f.nav[0].handlers.click();
  f.resolveChat({detail:privateChatMarker},401);await pending;
  assert.equal(f.elements.get("#mainApp").hidden,true);assert.equal(f.elements.get("#chatRequestState").hidden,true);
  const g=browserFixture();await openChat(g);const old=sendChat(g,"Прерванный старый запрос");await tick();
  await g.elements.get("#logoutButton").handlers.click();
  g.elements.get("#loginPassword").value="synthetic";
  await g.elements.get("#loginForm").handlers.submit({preventDefault(){}});await tick();
  assert.equal(g.elements.get("#mainApp").hidden,false);
  g.resolveChat({detail:privateChatMarker},401);await old;
  assert.equal(g.elements.get("#mainApp").hidden,false);assert.equal(g.elements.get("#chatRequestState").hidden,true);
});


const ranked = (title, overrides={})=>({
  items:[{id:"server",status:"active",item_type:"fact",title,content:"Synthetic ranked result"}],
  engine:"fts5",indexed_count:3,active_total:7,truncated:true,...overrides
});
async function openMemory(f){
  await f.windowEvents.load(); await tick();
  f.nav[2].handlers.click(); await tick();
}
function typeSearch(f, value){
  const search=f.elements.get("#memorySearch");
  search.value=value; search.handlers.input();
}
const searchStatus=f=>f.elements.get("#memorySearchStatus").textContent;
const resultRows=f=>f.elements.get("#folderItems").children;
test("PWA debounces private POST Cyrillic query and preserves server relevance and truncation", async()=>{
  const f=browserFixture(); await openMemory(f);
  typeSearch(f,"ё"); typeSearch(f,"ёж & проект");
  assert.equal(f.searches.length,0);
  assert.match(searchStatus(f),/Поиск на сервере/);
  f.flushTimers(); await tick();
  assert.equal(f.searches.length,1);
  const request=f.searches[0], parsed=new URL(request.url,"https://k01.example");
  assert.equal(parsed.search,"");
  assert.equal(request.url,"/v2/memory/search/ranked");
  assert.equal(request.options.method,"POST");
  assert.equal(request.options.headers["Content-Type"],"application/json");
  assert.deepEqual(JSON.parse(request.options.body),{q:"ёж & проект",limit:20});
  assert.equal(request.options.credentials,"same-origin");
  assert.equal(request.options.cache,"no-store");
  request.resolve(ranked("Сервера результат"));
  await tick(); await tick();
  assert.equal(resultRows(f)[0].children[0].textContent,"Сервера результат");
  assert.match(searchStatus(f),/FTS5.*3 из 7.*ограничен/);
});
test("stale search response and stale 401 cannot replace new results or end session", async()=>{
  const f=browserFixture(); await openMemory(f);
  typeSearch(f,"old"); f.flushTimers(); await tick();
  typeSearch(f,"new"); f.flushTimers(); await tick();
  assert.equal(f.searches[0].options.signal.aborted,true);
  f.searches[1].resolve(ranked("Новый")); await tick(); await tick();
  f.searches[0].resolve({detail:"expired"},401); await tick(); await tick();
  assert.equal(resultRows(f)[0].children[0].textContent,"Новый");
  assert.equal(f.elements.get("#mainApp").hidden,false);
});
test("search fallback is explicitly labelled and uses loaded rows only", async()=>{
  const f=browserFixture(); await openMemory(f);
  typeSearch(f,"синтетический"); f.flushTimers(); await tick();
  f.searches[0].resolve({detail:"not found"},404); await tick(); await tick();
  assert.match(searchStatus(f),/Локальный поиск только по коротким предпросмотрам текущей страницы/);
  assert.equal(resultRows(f)[0].children[0].textContent,"Синтетический проект");
  assert.equal(f.requests.filter(r=>r.url.includes("/search/ranked")).length,1);
  assert.ok(f.requests.every(r=>!r.url.includes("синтетический")&&!r.url.includes("?q=")));
  typeSearch(f,"invalid"); f.flushTimers(); await tick();
  f.searches[1].resolve({detail:"invalid"},422); await tick(); await tick();
  assert.match(searchStatus(f),/Уточни/);
  assert.equal(resultRows(f).length,0);
  const failed=browserFixture({memoryError:true}); await openMemory(failed);
  typeSearch(failed,"fixture"); failed.flushTimers(); await tick();
  failed.searches[0].reject(new Error("network")); await tick(); await tick();
  assert.match(searchStatus(failed),/Нет загруженной памяти/);
  assert.equal(resultRows(failed).length,0);
});
test("clear, view change, logout and pagehide cancel search and clear private results", async()=>{
  const f=browserFixture(); await openMemory(f);
  typeSearch(f,"old"); f.flushTimers(); await tick();
  f.elements.get("#folderBack").handlers.click();
  assert.equal(f.searches[0].options.signal.aborted,true);
  f.searches[0].resolve(ranked("Старое")); await tick(); await tick();
  assert.equal(resultRows(f).length,0);
  typeSearch(f,"leave"); f.flushTimers(); await tick();
  f.nav[1].handlers.click();
  assert.equal(f.searches[1].options.signal.aborted,true);
  f.searches[1].resolve(ranked("Устарело")); await tick(); await tick();
  assert.equal(resultRows(f).length,0);
  f.nav[2].handlers.click(); await tick();
  typeSearch(f,"logout"); f.flushTimers(); await tick();
  await f.elements.get("#logoutButton").handlers.click();
  assert.equal(f.searches[2].options.signal.aborted,true);
  f.searches[2].resolve(ranked("Частное")); await tick(); await tick();
  assert.equal(resultRows(f).length,0);
  assert.equal(searchStatus(f),"");
  const h=browserFixture(); await openMemory(h);
  typeSearch(h,"pagehide"); h.flushTimers(); await tick();
  h.windowEvents.pagehide();
  assert.equal(h.searches[0].options.signal.aborted,true);
  h.searches[0].resolve(ranked("Частное")); await tick(); await tick();
  assert.equal(resultRows(h).length,0);
});
test("current unauthorized ranked request signs out, malformed response falls back", async()=>{
  const f=browserFixture(); await openMemory(f);
  typeSearch(f,"fixture"); f.flushTimers(); await tick();
  f.searches[0].resolve({items:[],engine:"malformed"}); await tick(); await tick();
  assert.match(searchStatus(f),/Локальный поиск/);
  typeSearch(f,"new"); f.flushTimers(); await tick();
  f.searches[1].resolve({detail:"expired"},401); await tick(); await tick();
  assert.equal(f.elements.get("#mainApp").hidden,true);
  assert.equal(resultRows(f).length,0);
});


test("fallback excludes expired and invalid dates; forbidden search displays no snapshot", async()=>{
  const item={status:"active",item_type:"project",content:"fixture"};
  const f=browserFixture({extraMemory:[
    {...item,id:"expired",title:"Истекло",valid_until:"2000-01-01T00:00:00Z"},
    {...item,id:"bad",title:"Невалидно",valid_until:"not-a-date"}
  ]});
  await openMemory(f);
  typeSearch(f,"fixture"); f.flushTimers(); await tick();
  f.searches[0].reject(new Error("network")); await tick(); await tick();
  assert.equal(resultRows(f).length,1);
  assert.equal(resultRows(f)[0].children[0].textContent,"Синтетический проект");
  typeSearch(f,"fixture "); f.flushTimers(); await tick();
  f.searches[1].resolve({detail:"forbidden"},403); await tick(); await tick();
  assert.match(searchStatus(f),/Нет доступа/); assert.equal(resultRows(f).length,0);
});

test("ranked PWA distinguishes response omission from corpus truncation and old format", async()=>{
  const f=browserFixture(); await openMemory(f);
  typeSearch(f,"fixture"); f.flushTimers(); await tick();
  f.searches[0].resolve(ranked("result",{items:[],truncated:true,corpus_truncated:false,response_truncated:true}));
  await tick(); await tick();
  assert.match(searchStatus(f),/Объём ответа ограничен/);
  assert.doesNotMatch(searchStatus(f),/Корпус поиска ограничен/);
  assert.match(resultRows(f)[0].textContent,/ограничения ответа/);
  typeSearch(f,"old"); f.flushTimers(); await tick();
  f.searches[1].resolve(ranked("old server"));
  await tick(); await tick();
  assert.match(searchStatus(f),/Корпус поиска ограничен/);
  assert.doesNotMatch(searchStatus(f),/Объём ответа ограничен/);
});

const pendingSuggestion = (id="fixture-id", content="Полная синтетическая запись") => ({
  id,status:"pending",title:"Предложение",item_type:"fact",source_type:"conversation",source_ref:"fixture-source",
  item_key:"fixture",confidence:0.8,created_at:"2026-12-25T00:00:00Z",content
});
const reviewPayload = (items=[],overrides={})=>({items,total_pending:items.length,omitted_oversized:0,omitted_invalid:0,truncated:false,...overrides});
const reviewRows=f=>f.elements.get("#reviewItems").children;
const reviewStatus=f=>f.elements.get("#reviewStatus").textContent;
const reviewActions=f=>reviewRows(f)[0].children[3].children;
async function openedReview(f) {
  await openMemory(f); f.elements.get("#reviewOpen").handlers.click(); await tick();
}
async function resolveReview(f,payload,index=f.reviews.length-1) {
  f.reviews[index].resolve(payload); await tick(); await tick();
}
test("pending review shows full provenance/content, requires exact explicit confirmation, refreshes memory", async()=>{
  const f=browserFixture();
  await openedReview(f);
  assert.equal(f.reviews.length,1); assert.equal(f.decisions.length,0);
  assert.equal(f.reviews[0].options.cache,"no-store");
  const content="Приватный синтетический текст <img onerror=ignored>"+"x".repeat(3000);
  await resolveReview(f,reviewPayload([pendingSuggestion("fixture-id",content)],{total_pending:3,omitted_oversized:1,omitted_invalid:1,truncated:true}));
  assert.match(reviewStatus(f),/1 из 3.*Список неполный.*Слишком большие.*Неразбираемые/);
  const row=reviewRows(f)[0];
  assert.equal(row.children[2].textContent,content);
  assert.match(row.children[1].textContent,/fixture-source/);
  const select=reviewActions(f)[0].handlers.click;
  select();
  assert.equal(f.decisions.length,0);
  const cancel=reviewActions(f)[2].handlers.click;
  cancel(); assert.equal(f.decisions.length,0);
  select(); // detached button cannot choose again
  assert.equal(reviewActions(f)[0].textContent,"Одобрить");
  reviewActions(f)[0].handlers.click();
  const confirm=reviewActions(f)[1].handlers.click;
  confirm(); confirm(); await tick();
  assert.equal(f.decisions.length,1);
  assert.equal(f.decisions[0].url,"/v2/memory/suggestions/fixture-id/decision");
  assert.deepEqual(JSON.parse(f.decisions[0].options.body),{approve:true});
  assert.equal(f.decisions[0].options.cache,"no-store");
  assert.equal(reviewRows(f).length,0);
  f.decisions[0].resolve({status:"approved",memory_item_id:"created"}); await tick(); await tick();
  assert.equal(f.reviews.length,2);
  assert.equal(f.requests.filter(x=>x.url.startsWith("/v2/memory/page?")).length,2);
  await resolveReview(f,reviewPayload());
  assert.match(reviewStatus(f),/Одобрено сервером/);
  assert.equal(reviewRows(f)[0].textContent,"Нет ожидающих предложений.");
});
test("reject conflict refreshes without retry, unknown network result remains explicit", async()=>{
  const f=browserFixture(); await openedReview(f);
  await resolveReview(f,reviewPayload([pendingSuggestion()]));
  reviewActions(f)[1].handlers.click(); reviewActions(f)[1].handlers.click(); await tick();
  assert.deepEqual(JSON.parse(f.decisions[0].options.body),{approve:false});
  f.decisions[0].resolve({detail:"conflict"},409); await tick(); await tick();
  assert.equal(f.decisions.length,1); assert.equal(f.reviews.length,2);
  await resolveReview(f,reviewPayload([pendingSuggestion()]));
  assert.match(reviewStatus(f),/изменилось или уже рассмотрено/);
  // A new explicit decision is allowed only after the new review returns.
  reviewActions(f)[1].handlers.click(); reviewActions(f)[1].handlers.click(); await tick();
  f.decisions[1].reject(new Error("network")); await tick(); await tick();
  assert.equal(f.decisions.length,2); assert.equal(f.reviews.length,3);
  await resolveReview(f,reviewPayload());
  assert.match(reviewStatus(f),/не подтвердил результат.*повторно не отправляю/);
});
test("review refuses malformed lists and does not mistake omitted suggestions for empty memory", async()=>{
  const f=browserFixture(); await openedReview(f);
  await resolveReview(f,reviewPayload([],{total_pending:2,omitted_oversized:2,truncated:true}));
  assert.match(reviewStatus(f),/0 из 2.*Список неполный/);
  assert.match(reviewRows(f)[0].textContent,/Нет предложений, доступных/);
  f.elements.get("#reviewRefresh").handlers.click(); await tick();
  await resolveReview(f,reviewPayload([{...pendingSuggestion(),status:"approved"}]));
  assert.match(reviewStatus(f),/Не удалось получить/);
  assert.equal(reviewRows(f).length,0);
  assert.equal(f.decisions.length,0);
});
test("stale review response, stale confirmation and decision response cannot cross view/session boundary", async()=>{
  const f=browserFixture(); await openedReview(f);
  f.elements.get("#reviewClose").handlers.click();
  assert.equal(f.reviews[0].options.signal.aborted,true);
  f.elements.get("#reviewOpen").handlers.click(); await tick();
  f.reviews[0].resolve({detail:"expired"},401); await tick(); await tick();
  assert.equal(f.elements.get("#mainApp").hidden,false);
  await resolveReview(f,reviewPayload([pendingSuggestion()]));
  reviewActions(f)[0].handlers.click();
  const stale=reviewActions(f)[1].handlers.click;
  f.nav[1].handlers.click(); stale(); await tick();
  assert.equal(f.decisions.length,0); assert.equal(reviewRows(f).length,0);
  f.nav[2].handlers.click(); await tick(); f.elements.get("#reviewOpen").handlers.click(); await tick();
  await resolveReview(f,reviewPayload([pendingSuggestion("other")]));
  reviewActions(f)[0].handlers.click(); reviewActions(f)[1].handlers.click(); await tick();
  await f.elements.get("#logoutButton").handlers.click();
  assert.equal(f.decisions[0].options.signal.aborted,true);
  f.decisions[0].resolve({status:"approved",memory_item_id:"created"}); await tick(); await tick();
  assert.equal(reviewRows(f).length,0); assert.equal(reviewStatus(f),"");
  assert.equal(f.reviews.length,3);
});
test("hidden MEMORY clears private review and stale decisions; interrupted POST requires fresh explicit review without replay",async()=>{
  const f=browserFixture();await openedReview(f);await resolveReview(f,reviewPayload([pendingSuggestion()]));
  const hide=()=>{f.document.hidden=true;f.documentEvents.visibilitychange();};
  const show=()=>{f.document.hidden=false;f.documentEvents.visibilitychange();};
  const closed=()=>{assert.equal(reviewRows(f).length,0);assert.equal(reviewStatus(f),"");assert.equal(f.elements.get("#reviewPanel").hidden,true);};
  reviewActions(f)[0].handlers.click();const stale=reviewActions(f)[1].handlers.click;
  hide();closed();stale();show();stale();await tick();closed();assert.equal(f.decisions.length,0);assert.equal(f.reviews.length,1);
  f.elements.get("#reviewOpen").handlers.click();await tick();hide();closed();assert.equal(f.reviews[1].options.signal.aborted,true);
  await resolveReview(f,reviewPayload([pendingSuggestion("stale")]));closed();show();await tick();closed();assert.equal(f.reviews.length,2);
  f.elements.get("#reviewOpen").handlers.click();await tick();await resolveReview(f,reviewPayload([pendingSuggestion("fresh")]));
  reviewActions(f)[0].handlers.click();reviewActions(f)[1].handlers.click();await tick();assert.equal(f.decisions.length,1);
  hide();closed();assert.equal(f.decisions[0].options.signal.aborted,true);
  f.decisions[0].resolve({status:"approved",memory_item_id:"created"});await tick();await tick();closed();show();await tick();closed();
  assert.equal(f.reviews.length,3);assert.equal(f.decisions.length,1);
  f.elements.get("#reviewOpen").handlers.click();await tick();f.reviews[3].reject(Error("network"));await tick();await tick();
  assert.match(reviewStatus(f),/мог применить.*Не удалось получить/);
  f.elements.get("#reviewRefresh").handlers.click();await tick();await resolveReview(f,reviewPayload());
  assert.match(reviewStatus(f),/мог применить.*повторно не отправлен.*0 из 0/);assert.equal(f.decisions.length,1);
  f.elements.get("#reviewRefresh").handlers.click();await tick();await resolveReview(f,reviewPayload());
  assert.doesNotMatch(reviewStatus(f),/мог применить/);assert.equal(f.decisions.length,1);
});
test("pagehide clears review and current 401 signs out without mutation", async()=>{
  const f=browserFixture(); await openedReview(f);
  await resolveReview(f,reviewPayload([pendingSuggestion()]));
  f.windowEvents.pagehide();
  assert.equal(reviewRows(f).length,0);
  assert.equal(f.elements.get("#reviewPanel").hidden,true);
  const h=browserFixture(); await openedReview(h);
  h.reviews[0].resolve({detail:"expired"},401); await tick(); await tick();
  assert.equal(h.elements.get("#mainApp").hidden,true);
  assert.equal(reviewRows(h).length,0);
  assert.equal(h.decisions.length,0);
});


class VoiceDecoder {
  constructor(channels,frames,rate){this.sampleRate=rate;}
  async decodeAudioData(){return {sampleRate:16000,length:1,numberOfChannels:1,getChannelData:()=>[0]};}
}
async function recordVoice(f){
  await f.windowEvents.load(); await tick();
  f.nav[1].handlers.click();
  f.elements.get("#voiceStart").handlers.click(); await tick();
  f.elements.get("#voiceStop").handlers.click();
}
test("STT capture is local, one explicit consent sends canonical WAV, editable draft never auto-sends",async()=>{
  const f=browserFixture({stt:true,decoder:VoiceDecoder}); await recordVoice(f);
  assert.equal(f.transcriptions.length,0);
  assert.equal(f.elements.get("#voiceTranscribe").disabled,false);
  const pending=f.elements.get("#voiceTranscribe").handlers.click(); await tick();
  assert.equal(f.transcriptions.length,1);
  const r=f.transcriptions[0].options;
  assert.equal(r.headers["X-Voice-Confirm"],"true"); assert.equal(r.headers["Content-Type"],"audio/wav");
  assert.equal(r.body.type,"audio/wav"); assert.equal(r.body.size,46); assert.equal(r.cache,"no-store");
  await f.elements.get("#voiceTranscribe").handlers.click(); assert.equal(f.transcriptions.length,1);
  f.transcriptions[0].resolve({text:"Синтетический черновик"}); await pending;
  assert.equal(f.elements.get("#voiceDraft").value,"Синтетический черновик");
  f.elements.get("#voiceDraft").value="Изменённый черновик";
  f.elements.get("#messageInput").value="Существующее";
  f.elements.get("#voiceUseDraft").handlers.click();
  assert.equal(f.elements.get("#messageInput").value,"Существующее\nИзменённый черновик");
  assert.equal(f.elements.get("#voiceDraftPanel").hidden,true);
  assert.equal(f.requests.filter(x=>x.url==="/chat").length,0);
});
test("STT capability and decode failures prevent any upload",async()=>{
  for(const opts of [{stt:false,decoder:VoiceDecoder},{stt:true,decoder:null},
    {stt:true,decoder:class extends VoiceDecoder{async decodeAudioData(){throw new Error("unsupported");}}}]){
    const f=browserFixture(opts); await recordVoice(f);
    await f.elements.get("#voiceTranscribe").handlers.click();
    assert.equal(f.transcriptions.length,0);
  }
});
test("STT cancels on view change, discards late private transcript and stale 401",async()=>{
  const f=browserFixture({stt:true,decoder:VoiceDecoder}); await recordVoice(f);
  const pending=f.elements.get("#voiceTranscribe").handlers.click(); await tick();
  f.nav[0].handlers.click();
  assert.equal(f.transcriptions[0].options.signal.aborted,true);
  f.transcriptions[0].resolve({text:"late private"},401); await pending;
  assert.equal(f.elements.get("#voiceDraft").value,"");
  assert.equal(f.elements.get("#mainApp").hidden,false);
});
test("STT cancellation during local decode cannot send or expose a draft",async()=>{
  let finish;
  class Slow extends VoiceDecoder{decodeAudioData(){return new Promise(resolve=>{finish=async()=>resolve(await super.decodeAudioData());});}}
  const f=browserFixture({stt:true,decoder:Slow}); await recordVoice(f);
  const pending=f.elements.get("#voiceTranscribe").handlers.click(); await tick();
  f.document.hidden=true; f.documentEvents.visibilitychange();
  await finish(); await pending;
  assert.equal(f.transcriptions.length,0);
  assert.equal(f.elements.get("#voiceDraftPanel").hidden,true);
});


async function answerForSpeech(f){
  await f.windowEvents.load(); await tick(); f.nav[1].handlers.click();
  f.elements.get("#messageInput").value="Синтетический запрос";
  const send=f.elements.get("#chatForm").handlers.submit({preventDefault(){}});
  await tick(); f.resolveChat(); await send;
  return f.elements.get("#messages").children.at(-1).children.at(-1);
}
const speechResponse=()=>new Response(new Uint8Array([73,68,51,0,0,0,0,0,0,0,1,2]),
  {headers:{"content-type":"audio/mpeg"}});
test("TTS selects actual answer then explicit consent, manual playback only, cleanup revokes URL",async()=>{
  const f=browserFixture({tts:true});
  const select=await answerForSpeech(f);
  assert.equal(f.syntheses.length,0); assert.equal(f.elements.get("#speechPanel").hidden,true);
  select.handlers.click(); assert.equal(f.syntheses.length,0);
  assert.equal(f.elements.get("#speechText").value,"Старый приватный ответ");
  f.elements.get("#speechText").value="Выбранный текст"; f.elements.get("#speechText").handlers.input();
  const pending=f.elements.get("#speechSend").handlers.click(); await tick();
  assert.equal(f.syntheses.length,1); const r=f.syntheses[0].options;
  assert.deepEqual(JSON.parse(r.body),{text:"Выбранный текст",confirm_external:true});
  assert.equal(r.cache,"no-store"); assert.equal(r.redirect,"error");
  await f.elements.get("#speechSend").handlers.click(); assert.equal(f.syntheses.length,1);
  f.syntheses[0].resolve(speechResponse()); await pending;
  const preview=f.elements.get("#speechPreview");
  assert.equal(preview.hidden,false); assert.match(preview.src,/^blob:/);
  assert.match(f.elements.get("#speechStatus").textContent,/нажми Play/);
  const url=preview.src; f.elements.get("#speechClose").handlers.click();
  assert.equal(preview.src,undefined); assert.equal(preview.hidden,true); assert.ok(f.revoked.includes(url));
  assert.equal(f.elements.get("#speechText").value,"");
});
test("TTS disabled/overlength/invalid Unicode refuses requests without truncation",async()=>{
  const long="я".repeat(501);
  const f=browserFixture({tts:true,answer:long}), select=await answerForSpeech(f);
  select.handlers.click(); assert.equal(f.elements.get("#speechText").value,long);
  assert.equal(f.elements.get("#speechSend").disabled,true);
  await f.elements.get("#speechSend").handlers.click(); assert.equal(f.syntheses.length,0);
  f.elements.get("#speechText").value="\ud800"; f.elements.get("#speechText").handlers.input();
  await f.elements.get("#speechSend").handlers.click(); assert.equal(f.syntheses.length,0);
  const disabled=browserFixture({tts:false}); (await answerForSpeech(disabled)).handlers.click();
  await disabled.elements.get("#speechSend").handlers.click(); assert.equal(disabled.syntheses.length,0);
});
test("TTS stale response after edit or logout is ignored; fresh error is not retried",async()=>{
  const f=browserFixture({tts:true}); (await answerForSpeech(f)).handlers.click();
  const p1=f.elements.get("#speechSend").handlers.click(); await tick();
  f.elements.get("#speechText").value="Другой текст"; f.elements.get("#speechText").handlers.input();
  assert.equal(f.syntheses[0].options.signal.aborted,true);
  f.syntheses[0].resolve(new Response(null,{status:401})); await p1;
  assert.equal(f.elements.get("#mainApp").hidden,false);
  const p2=f.elements.get("#speechSend").handlers.click(); await tick();
  f.syntheses[1].resolve(new Response("html",{headers:{"Content-Type":"text/html"}})); await p2;
  assert.equal(f.syntheses.length,2); assert.match(f.elements.get("#speechStatus").textContent,/Автоматического повтора нет/);
  const p3=f.elements.get("#speechSend").handlers.click(); await tick();
  await f.elements.get("#logoutButton").handlers.click();
  assert.equal(f.syntheses[2].options.signal.aborted,true);
  f.syntheses[2].resolve(speechResponse()); await p3;
  assert.equal(f.elements.get("#speechPreview").hidden,true);
  assert.equal(f.elements.get("#speechText").value,"");
});


const editable=(id="1",revision=2)=>({id,title:"Исходное\r\nназвание",content_json:'{\r\n "n":9007199254740993\r\n}',revision,updated_at:"2026-12-25T00:00:00Z"});
async function openEdit(f){
  await openMemory(f); f.folders[1].handlers.click();
  const button=f.elements.get("#folderItems").children[0].children[2].children[0];
  button.handlers.click(); await tick();
  return button;
}
test("owner edit loads full record, two-step confirmation preserves exact JSON/large integers",async()=>{
  const f=browserFixture();await openEdit(f);
  assert.equal(f.edits.length,1);assert.equal(f.edits[0].options.method,"GET");
  const row=editable();f.edits[0].resolve(row);await tick();await tick();
  assert.equal(f.elements.get("#editContent").value,edit.normalized(row.content_json));
  f.elements.get("#editName").value="Новое название";f.elements.get("#editName").handlers.input();
  f.elements.get("#editPrepare").handlers.click();
  assert.equal(f.edits.length,1);
  assert.match(f.elements.get("#editConfirmText").textContent,/9007199254740993/);
  f.elements.get("#editConfirm").handlers.click();await tick();
  const patch=f.edits[1];assert.equal(patch.options.method,"PATCH");
  assert.deepEqual(JSON.parse(patch.options.body),{expected_revision:2,title:"Новое название",content_json:row.content_json});
  assert.equal(patch.options.redirect,"error");assert.equal(patch.options.cache,"no-store");
  f.elements.get("#editConfirm").handlers.click();assert.equal(f.edits.length,2);
  patch.resolve({...row,title:"Новое название",revision:3,changed:true});await tick();await tick();
  assert.match(f.elements.get("#editStatus").textContent,/Сохранено.*3/);
  assert.equal(f.elements.get("#neuralNode-projects").dataset.saved,"yes");
});
test("changed draft invalidates confirm; conflict blocks mutation until explicit reload",async()=>{
  const f=browserFixture();await openEdit(f); f.edits[0].resolve(editable()); await tick();await tick();
  f.elements.get("#editPrepare").handlers.click(); f.elements.get("#editContent").value="{}"; f.elements.get("#editContent").handlers.input();
  f.elements.get("#editConfirm").handlers.click();assert.equal(f.edits.length,1);
  f.elements.get("#editPrepare").handlers.click(); f.elements.get("#editConfirm").handlers.click();await tick();
  f.edits[1].resolve({detail:"changed"},409);await tick();await tick();
  assert.match(f.elements.get("#editStatus").textContent,/Сохранять эту версию нельзя/);
  assert.equal(f.elements.get("#editPrepare").disabled,true);
  f.elements.get("#editPrepare").handlers.click(); f.elements.get("#editConfirm").handlers.click();assert.equal(f.edits.length,2);
  f.elements.get("#editReload").handlers.click();await tick();assert.equal(f.edits.length,3);
  f.edits[2].resolve(editable("1",4));await tick();await tick();assert.match(f.elements.get("#editStatus").textContent,/Версия 4/);
});
test("ambiguous response never retries; late GET/PATCH cannot cross record, view or session",async()=>{
  const f=browserFixture({extraMemory:[{id:"2",status:"active",item_type:"project",title:"Other",content:"fixture"}]});
  await openEdit(f);
  f.elements.get("#folderItems").children[1].children[2].children[0].handlers.click();await tick();
  assert.equal(f.edits[0].options.signal.aborted,true);
  f.edits[0].resolve({detail:"stale"},401);f.edits[1].resolve(editable("2"));await tick();await tick();
  assert.equal(f.elements.get("#mainApp").hidden,false);
  f.elements.get("#editPrepare").handlers.click();f.elements.get("#editConfirm").handlers.click();await tick();
  f.edits[2].reject(new Error("network"));await tick();await tick();
  assert.match(f.elements.get("#editStatus").textContent,/мог быть обработан/);assert.equal(f.edits.length,3);
  f.elements.get("#editReload").handlers.click();await tick();f.edits[3].resolve(editable("2",3));await tick();await tick();
  f.elements.get("#editPrepare").handlers.click();f.elements.get("#editConfirm").handlers.click();await tick();
  await f.elements.get("#logoutButton").handlers.click();
  assert.equal(f.edits[4].options.signal.aborted,true);
  f.edits[4].resolve({...editable("2",3),changed:false});await tick();await tick();
  assert.equal(f.elements.get("#editPanel").hidden,true);assert.equal(f.elements.get("#editContent").value,"");
});
test("malformed full or save response fails closed; navigation/hidden clear drafts",async()=>{
  const f=browserFixture();await openEdit(f);f.edits[0].resolve(editable("wrong"));await tick();await tick();
  assert.equal(f.elements.get("#editFields").hidden,true);
  f.elements.get("#editReload").handlers.click();await tick();f.edits[1].resolve(editable());await tick();await tick();
  f.elements.get("#editPrepare").handlers.click();f.elements.get("#editConfirm").handlers.click();await tick();
  f.edits[2].resolve(null);await tick();await tick();
  assert.match(f.elements.get("#editStatus").textContent,/мог быть обработан/);
  f.document.hidden=true;f.documentEvents.visibilitychange();
  assert.equal(f.elements.get("#editPanel").hidden,true);assert.equal(f.elements.get("#editContent").value,"");
});
test("detached row and stale PATCH after folder change cannot restore private data",async()=>{
  const f=browserFixture(), oldButton=await openEdit(f);
  f.edits[0].resolve(editable());await tick();await tick();
  f.elements.get("#editPrepare").handlers.click();f.elements.get("#editConfirm").handlers.click();await tick();
  f.folders[0].handlers.click();
  assert.equal(f.edits[1].options.signal.aborted,true);
  oldButton.handlers.click();assert.equal(f.edits.length,2);
  f.edits[1].resolve({...editable(),changed:false});await tick();await tick();
  assert.equal(f.elements.get("#editPanel").hidden,true);
  assert.equal(f.elements.get("#editContent").value,"");
});


test("Russian count labels handle 0,1,2,5,11,21,24,112",()=>{
  assert.deepEqual([0,1,2,5,11,21,24,112].map(n=>ui.russianCount(n,"запись","записи","записей")),
    ["0 записей","1 запись","2 записи","5 записей","11 записей","21 запись","24 записи","112 записей"]);
  assert.equal(ui.russianCount(1,"задача","задачи","задач"),"1 задача");
});
test("local graphics mode is user-selected only, no network/auto-loading and reset on logout",async()=>{
  const f=browserFixture();await f.windowEvents.load();await tick();
  const app=f.elements.get("#mainApp");
  assert.equal(app.dataset.graphics,"economy");
  f.nav[4].handlers.click();const before=f.requests.length;
  f.elements.get("#graphicsBalanced").handlers.click();
  assert.equal(app.dataset.graphics,"balanced");
  f.elements.get("#graphicsQuality").handlers.click();
  assert.equal(app.dataset.graphics,"quality");assert.equal(f.requests.length,before);
  f.nav[0].handlers.click();f.elements.get("#graphicsEconomy").handlers.click();
  assert.equal(app.dataset.graphics,"quality");
  await f.elements.get("#logoutButton").handlers.click();assert.equal(app.dataset.graphics,"economy");
});


test("neutral stage opens immersive chat without network or mic; camera/room local and exit resets media",async()=>{
  const f=browserFixture();await f.windowEvents.load();await tick();
  const app=f.elements.get("#mainApp"), stage=f.elements.get("#avatarStage"),before=f.requests.length;
  assert.equal(stage.dataset.state,"idle");
  f.elements.get("#avatarRight").handlers.click();
  assert.match(f.elements.get("#avatarCameraStatus").textContent,/30°/);
  f.elements.get("#avatarRoom").handlers.click();assert.equal(stage.dataset.room,"test-room");
  f.elements.get("#avatarOpenHome").handlers.click();
  assert.equal(app.dataset.avatarMode,"immersive");assert.equal(f.requests.length,before);
  assert.equal(f.elements.get("#avatarChatMount").hidden,false);
  assert.equal(f.elements.get("#avatarExit").hidden,false);
  f.elements.get("#avatarExit").handlers.click();
  assert.equal(app.dataset.avatarMode,undefined);
  assert.equal(f.elements.get("#avatarChatMount").hidden,true);
  assert.equal(stage.dataset.state,"paused");
  await f.elements.get("#logoutButton").handlers.click();assert.equal(stage.dataset.room,"neutral");
  assert.match(f.elements.get("#avatarCameraStatus").textContent,/0°/);
});
test("appearance opt-in applies deterministic local backgrounds, manual override and logout reset",async()=>{
  const f=browserFixture();await f.windowEvents.load();await tick();
  const stage=f.elements.get("#avatarStage"),before=f.requests.length;
  assert.equal(stage.dataset.appearance,"neutral");
  f.elements.get("#avatarFocus").handlers.click();
  assert.equal(stage.dataset.appearance,"focus");assert.equal(stage.dataset.model,"cube");
  f.elements.get("#avatarRoom").handlers.click();assert.equal(stage.dataset.room,"test-room");
  f.elements.get("#avatarAutoAppearance").handlers.click();
  assert.match(f.elements.get("#avatarAppearanceStatus").textContent,/Авто по состоянию/);
  f.elements.get("#avatarOpenHome").handlers.click();assert.equal(f.requests.length,before);
  f.elements.get("#voiceStart").handlers.click();await tick();
  assert.equal(stage.dataset.appearance,"dialogue");assert.equal(stage.dataset.room,"neutral");
  f.elements.get("#voiceStop").handlers.click();assert.equal(stage.dataset.room,"test-room");
  f.elements.get("#messageInput").value="Тест";
  const send=f.elements.get("#chatForm").handlers.submit({preventDefault(){}});await tick();
  assert.equal(stage.dataset.appearance,"focus");
  f.elements.get("#avatarNeutral").handlers.click();assert.equal(stage.dataset.appearance,"neutral");
  assert.match(f.elements.get("#avatarAppearanceStatus").textContent,/Вручную/);
  f.resolveChat();await send;assert.equal(stage.dataset.appearance,"neutral");
  f.elements.get("#avatarAutoAppearance").handlers.click();f.elements.get("#avatarDialogue").handlers.click();
  assert.equal(stage.dataset.appearance,"dialogue");
  await f.elements.get("#logoutButton").handlers.click();assert.equal(stage.dataset.appearance,"neutral");assert.match(f.elements.get("#avatarAppearanceStatus").textContent,/Вручную/);
});
test("immersive state follows actual recording and chat, hidden/escape cleans view",async()=>{
  const f=browserFixture();await f.windowEvents.load();await tick();
  f.elements.get("#avatarOpenHome").handlers.click();
  const stage=f.elements.get("#avatarStage");
  f.elements.get("#voiceStart").handlers.click();await tick();
  assert.equal(stage.dataset.state,"listening");
  f.elements.get("#voiceStop").handlers.click(); assert.equal(stage.dataset.state,"idle");
  f.elements.get("#messageInput").value="Тест";
  const send=f.elements.get("#chatForm").handlers.submit({preventDefault(){}});await tick();
  assert.equal(stage.dataset.state,"thinking");f.resolveChat();await send;
  assert.equal(stage.dataset.state,"idle");
  f.document.hidden=true;f.documentEvents.visibilitychange();
  assert.equal(f.elements.get("#mainApp").dataset.avatarMode,undefined);
  assert.equal(stage.dataset.state,"paused");
  f.document.hidden=false;f.documentEvents.visibilitychange();
  f.elements.get("#avatarOpenChat").handlers.click();
  f.documentEvents.keydown({key:"Escape",preventDefault(){}});
  assert.equal(f.elements.get("#mainApp").dataset.avatarMode,undefined);
});
test("stage speaks only on actual playing event, not answer, synthesis, play or stalled",async()=>{
  const f=browserFixture({tts:true});const select=await answerForSpeech(f);
  f.elements.get("#avatarOpenChat").handlers.click();
  const stage=f.elements.get("#avatarStage"),preview=f.elements.get("#speechPreview");
  assert.equal(stage.dataset.state,"idle");
  select.handlers.click();const pending=f.elements.get("#speechSend").handlers.click();await tick();
  assert.equal(stage.dataset.state,"thinking");
  f.syntheses[0].resolve(speechResponse());await pending;
  assert.equal(stage.dataset.state,"idle");
  preview.paused=false;preview.handlers.play();assert.equal(stage.dataset.state,"idle");
  preview.handlers.playing();assert.equal(stage.dataset.state,"speaking");
  preview.handlers.waiting();assert.equal(stage.dataset.state,"idle");
  preview.handlers.playing();assert.equal(stage.dataset.state,"speaking");
  preview.paused=true;preview.handlers.pause();assert.equal(stage.dataset.state,"idle");
  preview.paused=false;preview.handlers.playing();assert.equal(stage.dataset.state,"speaking");
  f.elements.get("#avatarStopSpeech").handlers.click();assert.equal(preview.currentTime,0);
  assert.equal(stage.dataset.state,"idle");assert.equal(f.syntheses.length,1);
});


test("neural map reflects loaded records only, navigates existing category, and clears on logout",async()=>{
  const f=browserFixture({extraMemory:[{id:"2",status:"active",item_type:"fact",title:"PRIVATE NAME",content:"PRIVATE TEXT"}]});
  await f.windowEvents.load();await tick();
  assert.equal(f.elements.get("#neuralCoreCount").textContent,"—");
  f.nav[2].handlers.click();await tick();
  assert.equal(f.elements.get("#neuralCoreCount").textContent,"2");
  assert.equal(f.elements.get("#neuralCount-people").textContent,"1");
  assert.equal(f.elements.get("#neuralCount-tasks").textContent,"0");
  assert.doesNotMatch(f.elements.get("#neuralSummary").textContent,/PRIVATE/);
  const before=f.requests.length;f.elements.get("#neuralRight").handlers.click();
  assert.match(f.elements.get("#neuralCameraStatus").textContent,/30°/);
  f.elements.get("#neuralNode-people").handlers.click();
  assert.equal(f.elements.get("#folderTitle").textContent,"Сведения и люди");
  assert.equal(f.elements.get("#folderItems").children[0].children[0].textContent,"PRIVATE NAME");
  assert.equal(f.requests.length,before);
  await f.elements.get("#logoutButton").handlers.click();
  assert.equal(f.elements.get("#neuralCoreCount").textContent,"—");
  assert.equal(f.elements.get("#neuralNode-people").disabled,true);
});
test("neural search highlights only current confirmed ranked result, fallback not falsely highlighted",async()=>{
  const f=browserFixture();await openMemory(f);
  typeSearch(f,"тест");f.flushTimers();await tick();
  assert.equal(f.elements.get("#neuralNode-people").dataset.highlight,"no");
  f.searches[0].resolve(ranked("Тест"));await tick();await tick();
  assert.equal(f.elements.get("#neuralNode-people").dataset.highlight,"yes");
  assert.equal(f.elements.get("#neuralNode-projects").dataset.highlight,"no");
  typeSearch(f,"другой");f.flushTimers();await tick();
  assert.equal(f.elements.get("#neuralNode-people").dataset.highlight,"no");
  f.searches[1].reject(new Error("network"));await tick();await tick();
  assert.equal(f.elements.get("#neuralNode-people").dataset.highlight,"no");
  f.document.hidden=true;f.documentEvents.visibilitychange();
  assert.equal(f.elements.get("#neuralCoreCount").textContent,"—");
});
test("map distinguishes failed load from zero records and clears on leaving",async()=>{
  const f=browserFixture({memoryError:true});await openMemory(f);
  assert.equal(f.elements.get("#neuralCoreCount").textContent,"—");
  assert.match(f.elements.get("#neuralSummary").textContent,/Не удалось/);
  f.nav[0].handlers.click();assert.equal(f.elements.get("#neuralNode-projects").disabled,true);
});
test("volume mode falls back on unavailable WebGL, preserving economy map and real counts",async()=>{
  const f=browserFixture();await openMemory(f);
  f.elements.get("#neuralVolumeMode").handlers.click();
  assert.match(f.elements.get("#neuralModeStatus").textContent,/WebGL недоступен/);
  assert.equal(f.elements.get("#neuralVolumePanel").hidden,true);
  assert.equal(f.elements.get("#neuralSurface").hidden,false);
  assert.equal(f.elements.get("#neuralCluster-projects").querySelector("span").textContent,"1");
  await f.elements.get("#logoutButton").handlers.click();
  assert.equal(f.elements.get("#neuralCluster-projects").querySelector("span").textContent,"—");
});

test("bounded page metadata rejects forged totals, duplicated or wrong category rows, unsafe size",()=>{
  const counts={fact:0,project:24,task:0,decision:0,preference:0,event:0,conversation_note:0};
  const items=Array.from({length:20},(_,i)=>({id:String(i),status:"active",item_type:"project",title:"Фикстура",item_key:null,content:"предпросмотр",valid_until:null,preview_truncated:true}));
  const good={folder:"projects",offset:0,limit:20,total_active:24,counts,page_total:24,scanned:20,omitted:0,next_offset:20,pagination_limited:false,items};
  assert.equal(ui.validateMemoryPage(good,"projects",0),good);
  for(const bad of [
    {...good,total_active:25},{...good,counts:{...counts,fact:1}},
    {...good,next_offset:40},{...good,items:[items[0],items[0],...items.slice(2)]},
    {...good,items:[{...items[0],item_type:"fact"},...items.slice(1)]},
    {...good,items:[{...items[0],content:"x".repeat(321)},...items.slice(1)]},
    {...good,items:[{...items[0],id:"../private"},...items.slice(1)]},
    {...good,items:[{...items[0],metadata:{hidden:"private"}},...items.slice(1)]},
  ])assert.throws(()=>ui.validateMemoryPage(bad,"projects",0),/Некорректная страница/);
});
test("bounded UTF-8 JSON stream checks actual bytes and cancels overflow or abort",async()=>{
  const raw=new TextEncoder().encode(JSON.stringify({text:"Ксюша 😀"}));
  const ok=new Response(new ReadableStream({start(c){c.enqueue(raw.slice(0,7));c.enqueue(raw.slice(7));c.close();}}));
  assert.deepEqual(await ui.boundedJson(ok,100),{text:"Ксюша 😀"});
  let canceled=false;
  const oversized=new Response(new ReadableStream({start(c){c.enqueue(new Uint8Array(100));},cancel(){canceled=true;}}));
  await assert.rejects(ui.boundedJson(oversized,50),/объём/);assert.equal(canceled,true);
  await assert.rejects(ui.boundedJson(new Response(new Uint8Array([0xff])),50),/Некорректный ответ/);
  const controller=new AbortController();let aborted=false;
  const blocked=new Response(new ReadableStream({cancel(){aborted=true;}}));
  const pending=ui.boundedJson(blocked,50,controller.signal);controller.abort();
  await assert.rejects(pending,/отменена/);assert.equal(aborted,true);
});
test("memory page controls browse real category, preserve actual counts and never fetch legacy full list",async()=>{
  const extraMemory=Array.from({length:25},(_,i)=>({id:String(i+2),status:"active",item_type:"project",title:"Фикстура "+i,content:"synthetic"}));
  const f=browserFixture({extraMemory});await openMemory(f);
  assert.equal(f.elements.get("#memoryCount").textContent,"26 активных записей");
  assert.equal(f.elements.get("#neuralCoreCount").textContent,"26");
  assert.match(f.elements.get("#neuralSummary").textContent,/получено предпросмотров 20/);
  f.elements.get("#neuralNode-projects").handlers.click();await tick();await tick();
  assert.equal(f.elements.get("#folderItems").children.length,20);
  assert.equal(f.elements.get("#memoryPager").hidden,false);
  assert.equal(f.elements.get("#memoryPrev").disabled,true);
  f.elements.get("#memoryNext").handlers.click();await tick();await tick();
  assert.equal(f.elements.get("#folderItems").children.length,6);
  assert.equal(f.elements.get("#memoryNext").disabled,true);
  assert.equal(f.elements.get("#neuralCoreCount").textContent,"26");
  assert.match(f.elements.get("#memorySearchStatus").textContent,/21–26 из 26/);
  f.elements.get("#memoryPrev").handlers.click();await tick();await tick();
  assert.equal(f.elements.get("#folderItems").children.length,20);
  const calls=f.requests.filter(r=>r.url.startsWith("/v2/memory/page?"));
  assert.equal(calls.length,4);assert.match(calls[2].url,/folder=projects&offset=20/);
  assert.ok(calls.every(r=>r.options.redirect==="error"&&r.options.cache==="no-store"));
  assert.ok(!f.requests.some(r=>r.url==="/v2/memory"));
  f.document.hidden=true;f.documentEvents.visibilitychange();
  assert.equal(f.elements.get("#neuralCoreCount").textContent,"—");assert.equal(f.elements.get("#folderItems").children.length,0);
});
test("GLB selection falls back on missing WebGL and preserves existing CSS stage",async()=>{
  const f=browserFixture();await f.windowEvents.load();await tick();
  const canvas=f.elements.get("#avatarGlbCanvas");canvas.clientWidth=320;canvas.clientHeight=290;canvas.getContext=()=>null;
  f.elements.get("#avatarGlbMode").handlers.click();
  assert.equal(f.elements.get("#avatarStage").dataset.model,"cube");
  assert.match(f.elements.get("#avatarModelStatus").textContent,/WebGL недоступен/);
  assert.equal(f.elements.get("#avatarGlbCanvas").hidden,true);
  assert.equal(f.elements.get("#avatarCubePanel").hidden,false);
});


test("links are explicit to selected editor and scrubbed on background before stale payload",async()=>{
  const f=browserFixture();await openEdit(f);assert.equal(f.elements.get("#linksOpen").disabled,true);
  f.edits[0].resolve(editable());await tick();await tick();
  assert.equal(f.links.length,0);assert.equal(f.elements.get("#linksOpen").disabled,false);
  f.elements.get("#linksOpen").handlers.click();await tick();
  f.links[0].resolve({enabled:true,migration_required:false});await tick();await tick();
  assert.equal(f.links[1].url,"/v2/memory/links?item_id=1&status=active&offset=0&limit=20");
  f.document.hidden=true;f.documentEvents.visibilitychange();
  assert.equal(f.links[1].options.signal.aborted,true);
  f.links[1].resolve({detail:"expired"},401);await tick();await tick();
  assert.equal(f.elements.get("#linksPanel").hidden,true);
  assert.equal(f.elements.get("#linksSource").textContent,"");
  assert.equal(f.elements.get("#linksList").children.length,0);
  assert.equal(f.elements.get("#linksConfirmText").textContent,"");
  assert.equal(f.elements.get("#mainApp").hidden,false);
  f.elements.get("#linksConfirm").handlers.click();assert.equal(f.links.length,2);
});

test("CORE chat keeps recent complete turns within UTF-8 wire budget, no partial current message",()=>{
  const past=[];
  for(let i=0;i<20;i++)past.push({role:"user",content:"старый"+i+"я".repeat(1500)},{role:"assistant",content:"ответ"+i+"я".repeat(1500)});
  const wire=ui.chatPayload("Привет 😀",past),body=JSON.parse(wire);
  assert.equal(body.message,"Привет 😀");
  assert.ok(new TextEncoder().encode(wire).length<=24*1024);
  assert.equal(body.history.length%2,0);
  assert.ok(body.history.length<20&&body.history.length>0);
  assert.equal(body.history.at(-1).content,past.at(-1).content);
  assert.deepEqual(JSON.parse(ui.chatPayload("Привет",[{role:"user",content:"before"},{role:"assistant",content:"x".repeat(10001)}])).history,[]);
  assert.throws(()=>ui.chatPayload("я".repeat(10001),[]));
});

test("late worker/page observation cannot cross a view and no automatic legacy or queue mutation",async()=>{
  const pending=[];
  const f=browserFixture({agentOverride:(url,opts)=>{
    if(url==="/agent/worker/status"||url.startsWith("/agent/queue/page?"))return new Promise(resolve=>pending.push({url,opts,resolve}));
  }});
  await f.windowEvents.load();await tick();f.nav[3].handlers.click();await tick();
  assert.equal(pending.length,1);
  pending[0].resolve(new Response(JSON.stringify({available:true,migration_required:false,schema_version:3,observation:"not_started",observed_at:"2026-12-25T00:00:00.000000+00:00",heartbeat:null}),{headers:{"Content-Type":"application/json"}}));
  await tick();await tick();
  assert.equal(pending.length,2);
  assert.ok(pending.every(x=>x.opts.method===undefined&&x.opts.redirect==="error"));
  f.nav[0].handlers.click();
  assert.ok(pending[1].opts.signal.aborted);
  pending[1].resolve(new Response(JSON.stringify({secret:"must not reappear"}),{headers:{"Content-Type":"application/json"}}));
  await tick();
  assert.equal(f.elements.get("#agentWorkerDetails").textContent,"");
  assert.equal(f.elements.get("#agentTaskList").children.length,0);
  assert.equal(f.elements.get("#agentTotals").children.length,0);
  assert.ok(!f.requests.some(x=>x.url==="/agent/tasks"||x.url==="/agent/reminders"));
});

test("malformed AGENT observation hides stale metadata and disables actions, no legacy fallback",async()=>{
  const f=browserFixture({agentOverride:(url)=>{
    if(url==="/agent/worker/status"||url.startsWith("/agent/queue/page?"))return new Response(JSON.stringify({detail:"private input"}),{status:503,headers:{"Content-Type":"application/json"}});
  }});
  await f.windowEvents.load();await tick();f.nav[3].handlers.click();await tick();await tick();
  assert.match(f.elements.get("#agentWorkerStatus").textContent,/недоступно/);
  assert.match(f.elements.get("#agentStatus").textContent,/недоступно/);
  assert.equal(f.elements.get("#agentLegacyPanel").hidden,true);
  assert.equal(f.elements.get("#agentRun").disabled,true);
  f.elements.get("#agentRun").handlers.click();await tick();
  assert.ok(!f.requests.some(x=>x.url.startsWith("/agent/tasks")||x.url==="/agent/reminders"));
});

test("terminal events panel is explicit, never polls, and late responses cannot repopulate after navigation",async()=>{
  const pending=[];
  const f=browserFixture({agentOverride:(url,opts)=>{
    if(url.startsWith("/agent/notifications/page?"))return new Promise(resolve=>pending.push({url,opts,resolve}));
  }});
  await f.windowEvents.load();await tick();f.nav[3].handlers.click();await tick();await tick();
  assert.equal(pending.length,0);
  assert.equal(f.elements.get("#notificationOpen").disabled,false);
  f.elements.get("#notificationOpen").handlers.click();await tick();
  assert.equal(pending.length,1);
  assert.ok(pending[0].url.endsWith("filter=all"));
  assert.equal(pending[0].opts.method,undefined);
  assert.equal(pending[0].opts.cache,"no-store");
  assert.equal(pending[0].opts.redirect,"error");
  assert.equal(f.elements.get("#agentRun").disabled,true);
  f.nav[0].handlers.click();
  assert.equal(pending[0].opts.signal.aborted,true);
  pending[0].resolve(new Response(JSON.stringify({secret:"must not reappear"}),{headers:{"Content-Type":"application/json"}}));await tick();
  assert.equal(f.elements.get("#notificationPanel").hidden,true);
  assert.equal(f.elements.get("#notificationItems").children.length,0);
  assert.equal(f.elements.get("#notificationObserved").textContent,"");
  f.nav[3].handlers.click();await tick();await tick();
  assert.equal(pending.length,1);
  assert.equal(f.elements.get("#notificationPanel").hidden,true);
  assert.ok(!f.requests.some(x=>x.url.startsWith("/agent/notifications")&&x.options.method));
});

test("terminal observation error does not imply unread, delivery or fallback and remains manual refresh only",async()=>{
  const f=browserFixture({agentOverride:(url)=>{
    if(url.startsWith("/agent/notifications/page?"))return new Response(JSON.stringify({detail:"private input"}),{status:503,headers:{"Content-Type":"application/json"}});
  }});
  await f.windowEvents.load();await tick();f.nav[3].handlers.click();await tick();await tick();
  f.elements.get("#notificationOpen").handlers.click();await tick();await tick();
  assert.match(f.elements.get("#notificationStatus").textContent,/недоступны/);
  assert.equal(f.elements.get("#notificationItems").children.length,0);
  assert.equal(f.elements.get("#notificationPagination").hidden,true);
  assert.equal(f.requests.filter(x=>x.url.startsWith("/agent/notifications")).length,1);
  assert.ok(!f.requests.some(x=>x.url==="/agent/tasks"));
  f.elements.get("#notificationRefresh").handlers.click();await tick();await tick();
  assert.equal(f.requests.filter(x=>x.url.startsWith("/agent/notifications")).length,2);
});
test("keyboard and brand navigation move to the active section heading without breaking pointer focus",async()=>{
 const f=browserFixture();await f.windowEvents.load();await tick();
 f.nav[3].handlers.click({detail:0});await tick();assert.equal(f.elements.get("#workView").hidden,false);
 assert.equal(f.elements.get("#workTitle").focused.preventScroll,true);
 f.elements.get("#brandHome").handlers.click({detail:0});assert.equal(f.elements.get("#homeView").hidden,false);
 assert.equal(f.elements.get("#workView").hidden,true);assert.equal(f.elements.get("#homeTitle").focused.preventScroll,true);
 f.nav[4].handlers.click({detail:1});assert.equal(f.elements.get("#moreView").hidden,false);
 assert.equal(f.elements.get("#moreTitle").focused,undefined);
});


test("explicit device-reported local TTS has no provider request, cancels on edit or section change and hide",async()=>{
  const local={voiceURI:"synthetic/local",name:"Тестовый",lang:"ru-RU",localService:true},remote={voiceURI:"remote",name:"Remote",lang:"ru-RU",localService:false};
  const spoken=[];let cancels=0;
  const f=browserFixture({speechSynthesis:{getVoices:()=>[local,remote],speak:u=>spoken.push(u),cancel:()=>cancels++},Utterance:class{constructor(text){this.text=text;}}});
  const e=id=>f.elements.get("#"+id);await f.windowEvents.load();await tick();f.nav[1].handlers.click();e("speechOpen").handlers.click();
  e("speechText").value="Тест";e("speechText").handlers.input();assert.equal(e("localSpeechSpeak").disabled,true);
  const before=f.requests.length;e("localSpeechInspect").handlers.click();assert.equal(e("localSpeechVoice").children.length,2);assert.equal(spoken.length,0);
  e("localSpeechVoice").value="0";e("localSpeechVoice").handlers.change();assert.equal(spoken.length,0);assert.equal(e("localSpeechSpeak").disabled,false);
  e("localSpeechSpeak").handlers.click();assert.equal(spoken.length,1);assert.equal(spoken[0].voice,local);assert.equal(f.requests.length,before);
  e("speechText").value="Другой";e("speechText").handlers.input();assert.equal(cancels,1);
  e("localSpeechSpeak").handlers.click();f.document.hidden=true;f.documentEvents.visibilitychange();assert.equal(cancels,2);assert.equal(e("speechText").value,"");
  assert.equal(e("speechPanel").hidden,true);assert.equal(f.syntheses.length,0);
});

test("WORK text statistics is manual, no HTTP, and clears on navigation, hidden tab, pagehide and logout",async()=>{
  const f=browserFixture(),e=id=>f.elements.get("#"+id);
  await f.windowEvents.load();await tick();f.nav[3].handlers.click();await tick();await tick();
  const before=f.requests.length;
  const open=()=>e("textStatsOpen").handlers.click();
  const fill=()=>{e("textStatsInput").value="Синтетический текст 😀";e("textStatsInput").handlers.input();e("textStatsCalculate").handlers.click();assert.equal(e("textStatsResult").children.length,7);};
  const cleared=()=>{assert.equal(e("textStatsInput").value,"");assert.equal(e("textStatsResult").children.length,0);assert.equal(e("textStatsPanel").hidden,true);};
  open();fill();assert.equal(f.requests.length,before);
  f.nav[0].handlers.click();cleared();
  f.nav[3].handlers.click();await tick();await tick();open();fill();
  f.document.hidden=true;f.documentEvents.visibilitychange();cleared();
  f.document.hidden=false;f.documentEvents.visibilitychange();await tick();await tick();open();fill();
  f.windowEvents.pagehide();cleared();
  f.windowEvents.pageshow({persisted:true});await tick();await tick();f.nav[3].handlers.click();await tick();await tick();
  open();fill();await e("logoutButton").handlers.click();cleared();
  assert.ok(f.requests.every(x=>!String(x.options.body).includes("Синтетический текст")));
});


test("offline logout local lock persists, explicit confirmed login only clears it, never auto-revokes or resumes",async()=>{
  const storage=new Map(),key="k01-require-owner-login";
  const f=browserFixture({storage,logoutOffline:true});await f.windowEvents.load();await tick();
  assert.equal(f.elements.get("#mainApp").hidden,false);
  await f.elements.get("#logoutButton").handlers.click();assert.equal(storage.get(key),"1");assert.equal(f.elements.get("#mainApp").hidden,true);
  assert.equal(f.requests.filter(x=>x.url==="/auth/session"&&x.options.method==="DELETE").length,1);
  const reloaded=browserFixture({storage});await reloaded.windowEvents.load();assert.equal(reloaded.requests.length,0);assert.equal(reloaded.elements.get("#mainApp").hidden,true);assert.match(reloaded.elements.get("#loginError").textContent,/повторный вход/);
  const invalid=browserFixture({storage,loginStatus:"not-confirmed"});await invalid.windowEvents.load();invalid.elements.get("#loginPassword").value="fixture";await invalid.elements.get("#loginForm").handlers.submit({preventDefault(){}});assert.equal(storage.get(key),"1");assert.equal(invalid.elements.get("#mainApp").hidden,true);
  reloaded.elements.get("#loginPassword").value="fixture";await reloaded.elements.get("#loginForm").handlers.submit({preventDefault(){}});assert.equal(storage.has(key),false);assert.equal(reloaded.elements.get("#mainApp").hidden,false);
  const resumed=browserFixture({storage});await resumed.windowEvents.load();assert.equal(resumed.elements.get("#mainApp").hidden,false);assert.equal(resumed.requests.filter(x=>x.url==="/auth/session").length,1);
  await resumed.elements.get("#logoutButton").handlers.click();assert.equal(storage.get(key),"1");assert.equal(resumed.elements.get("#mainApp").hidden,true);
});
test("unavailable local storage does not auto-resume, cross-tab logout invalidates pending state",async()=>{
  const blocked=browserFixture({storageUnavailable:true});await blocked.windowEvents.load();assert.equal(blocked.requests.length,0);assert.equal(blocked.elements.get("#mainApp").hidden,true);
  blocked.elements.get("#loginPassword").value="fixture";await blocked.elements.get("#loginForm").handlers.submit({preventDefault(){}});assert.equal(blocked.elements.get("#mainApp").hidden,false);
  const storage=new Map(),tabStorage=new Map(),f=browserFixture({storage,tabStorage});await f.windowEvents.load();await tick();assert.equal(f.elements.get("#mainApp").hidden,false);
  storage.set("k01-require-owner-login","1");f.windowEvents.storage({key:"k01-require-owner-login",newValue:"1"});assert.equal(tabStorage.get("k01-require-owner-login"),"1");assert.equal(f.elements.get("#mainApp").hidden,true);assert.match(f.elements.get("#loginError").textContent,/повторный вход/);
  const n=f.requests.length;await f.windowEvents.pageshow({persisted:true});await tick();assert.equal(f.requests.length,n);
});


test("write-denied origin storage fails closed; tab lock protects reload when origin storage recovers",async()=>{
  const storage=new Map(),tabStorage=new Map(),key="k01-require-owner-login";
  const f=browserFixture({storage,tabStorage,storageWriteDenied:true,logoutOffline:true});await f.windowEvents.load();assert.equal(f.requests.length,0);
  f.elements.get("#loginPassword").value="fixture";await f.elements.get("#loginForm").handlers.submit({preventDefault(){}});assert.equal(f.elements.get("#mainApp").hidden,false);
  await f.elements.get("#logoutButton").handlers.click();assert.equal(storage.has(key),false);assert.equal(tabStorage.get(key),"1");
  const recovered=browserFixture({storage,tabStorage});await recovered.windowEvents.load();assert.equal(recovered.requests.length,0);assert.equal(recovered.elements.get("#mainApp").hidden,true);
  recovered.elements.get("#loginPassword").value="fixture";await recovered.elements.get("#loginForm").handlers.submit({preventDefault(){}});assert.equal(tabStorage.has(key),false);assert.equal(storage.size,0);
});


test("platform authenticator diagnostic is explicit, local and cleared on hidden, navigation and logout",async()=>{
  let calls=0,resolve;
  const platformCredential={isUserVerifyingPlatformAuthenticatorAvailable(){calls++;return new Promise(r=>resolve=r)}};
  const f=browserFixture({platformCredential});const e=id=>f.elements.get("#"+id);await f.windowEvents.load();await tick();assert.equal(calls,0);
  f.nav[4].handlers.click();await tick();assert.equal(calls,0);assert.equal(e("platformAuthCheck").disabled,false);const before=f.requests.length;
  e("platformAuthCheck").handlers.click();assert.equal(calls,1);assert.equal(e("platformAuthCheck").disabled,true);resolve(true);await tick();assert.match(e("platformAuthStatus").textContent,/Браузер сообщил.*Face ID/);assert.equal(f.requests.length,before);
  e("platformAuthCheck").handlers.click();f.document.hidden=true;f.documentEvents.visibilitychange();resolve(true);await tick();assert.match(e("platformAuthStatus").textContent,/Не проверено/);assert.equal(e("platformAuthCheck").disabled,true);
  f.document.hidden=false;f.documentEvents.visibilitychange();assert.equal(e("platformAuthCheck").disabled,false);e("platformAuthCheck").handlers.click();f.nav[0].handlers.click();resolve(true);await tick();assert.match(e("platformAuthStatus").textContent,/Не проверено/);
  f.nav[4].handlers.click();e("platformAuthCheck").handlers.click();await e("logoutButton").handlers.click();resolve(true);await tick();assert.match(e("platformAuthStatus").textContent,/Не проверено/);assert.equal(e("platformAuthCheck").disabled,true);assert.equal(calls,4);
});


test("immersive stop interrupts local speech and capture, local playback prohibited while recording",async()=>{
  const spoken=[];let cancels=0,fail=false;
  const local={voiceURI:"synthetic/local",name:"Тестовый",lang:"ru-RU",localService:true};
  const f=browserFixture({speechSynthesis:{getVoices:()=>[local],speak:u=>{spoken.push(u);},cancel:()=>{cancels++;if(fail)throw Error("stop failed");}},Utterance:class{constructor(text){this.text=text;}},tts:true});const e=id=>f.elements.get("#"+id);
  await f.windowEvents.load();await tick();e("avatarOpenHome").handlers.click();
  const choose=()=>{e("speechOpen").handlers.click();e("speechText").value="Тест";e("speechText").handlers.input();e("localSpeechInspect").handlers.click();e("localSpeechVoice").value="0";e("localSpeechVoice").handlers.change();};
  choose();e("localSpeechSpeak").handlers.click();assert.equal(spoken.length,1);assert.equal(e("avatarStopSpeech").disabled,false);assert.equal(e("avatarStage").dataset.state,"idle");spoken[0].onstart();assert.equal(e("avatarStage").dataset.state,"speaking");
  fail=true;e("avatarStopSpeech").handlers.click();assert.equal(e("avatarStopSpeech").disabled,false);assert.equal(e("localSpeechSpeak").disabled,true);e("voiceStart").handlers.click();await tick();assert.match(e("voiceStatus").textContent,/Запись не запущена/);assert.notEqual(e("avatarStage").dataset.state,"listening");
  fail=false;e("avatarStopSpeech").handlers.click();assert.equal(e("avatarStopSpeech").disabled,true);e("localSpeechSpeak").handlers.click();assert.equal(spoken.length,2);
  e("voiceStart").handlers.click();await tick();assert.equal(e("avatarStage").dataset.state,"listening");assert.equal(e("avatarStopSpeech").disabled,false);choose();assert.equal(e("localSpeechSpeak").disabled,true);assert.equal(e("speechSend").disabled,true);e("localSpeechSpeak").handlers.click();await e("speechSend").handlers.click();assert.equal(spoken.length,2);assert.equal(f.syntheses.length,0);
  e("avatarStopSpeech").handlers.click();assert.equal(e("avatarStage").dataset.state,"idle");assert.equal(e("localSpeechSpeak").disabled,false);e("localSpeechSpeak").handlers.click();assert.equal(spoken.length,3);e("avatarStopSpeech").handlers.click();assert.equal(e("avatarStopSpeech").disabled,true);assert.ok(cancels>=4);
});

test("WORK project draft is manual, no HTTP or persistence, stale edits and all lifecycle exits clear it",async()=>{
  const storage=new Map(),tabStorage=new Map(),f=browserFixture({storage,tabStorage});const e=id=>f.elements.get("#"+id);await f.windowEvents.load();await tick();f.nav[3].handlers.click();await tick();await tick();const before=f.requests.length;
  const open=()=>e("projectDraftOpen").handlers.click();const fill=()=>{e("projectDraftTitleInput").value="Демо <img>";e("projectDraftDescriptionInput").value="Описание 😀";e("projectDraftReview").handlers.click();};const cleared=()=>{for(const id of ["projectDraftTitleInput","projectDraftDescriptionInput","projectDraftJson"])assert.equal(e(id).value,"");assert.equal(e("projectDraftPanel").hidden,true);};
  open();fill();assert.equal(e("projectDraftPreviewTitle").textContent,"Демо <img>");assert.equal(e("projectDraftResult").hidden,false);assert.equal(f.requests.length,before);assert.equal(storage.size,0);assert.equal(tabStorage.size,0);
  e("projectDraftTitleInput").value="Другой";e("projectDraftTitleInput").handlers.input();assert.equal(e("projectDraftResult").hidden,true);assert.equal(e("projectDraftJson").value,"");
  fill();f.document.hidden=true;f.documentEvents.visibilitychange();cleared();f.document.hidden=false;f.documentEvents.visibilitychange();await tick();await tick();open();fill();f.nav[0].handlers.click();cleared();
  f.nav[3].handlers.click();await tick();await tick();open();fill();f.windowEvents.pagehide();cleared();
  await f.windowEvents.load();await tick();f.nav[3].handlers.click();await tick();await tick();open();fill();await e("logoutButton").handlers.click();cleared();
});


test("MEMORY manual suggestion sends only pending after confirmation, explicit review; hidden cancellation keeps safety marker",async()=>{
  const storage=new Map(),f=browserFixture({storage});const e=id=>f.elements.get("#"+id);await f.windowEvents.load();await tick();f.nav[2].handlers.click();await tick();
  const openFill=()=>{e("manualMemoryOpen").handlers.click();e("manualMemoryType").value="project";e("manualMemoryTitleInput").value=" Тест ";e("manualMemoryContentInput").value="Описание";e("manualMemoryPreview").handlers.click();};
  openFill();assert.equal(f.manualCreates.length,0);e("manualMemoryConfirm").handlers.click();await tick();assert.equal(f.manualCreates.length,1);assert.equal(storage.get("k01-manual-memory-pending"),"1");f.manualCreates[0].resolve({status:"pending_approval",id:"12345678-1234-4abc-8abc-123456789abc"});await tick();await tick();assert.equal(storage.has("k01-manual-memory-pending"),false);assert.equal(f.reviews.length,0);assert.match(e("manualMemoryStatus").textContent,/ещё не добавлено/);
  e("manualMemoryReviewLink").handlers.click();assert.equal(f.reviews.length,1);f.reviews[0].resolve({items:[],total_pending:0,omitted_oversized:0,omitted_invalid:0,truncated:false});await tick();
  openFill();e("manualMemoryConfirm").handlers.click();await tick();assert.equal(f.manualCreates.length,2);f.document.hidden=true;f.documentEvents.visibilitychange();assert.equal(f.manualCreates[1].options.signal.aborted,true);assert.equal(storage.get("k01-manual-memory-pending"),"1");assert.equal(e("manualMemoryContentInput").value,"");f.manualCreates[1].resolve({status:"pending_approval",id:"12345678-1234-4abc-8abc-123456789abc"});await tick();assert.equal(storage.get("k01-manual-memory-pending"),"1");assert.equal(e("manualMemoryPanel").hidden,true);assert.equal(f.requests.filter(x=>x.url==="/v2/memory").length,0);
});

test('native speech busy after cancel keeps local and remote controls blocked until explicit retry',async()=>{const local={voiceURI:'synthetic/local',name:'Тестовый',lang:'ru-RU',localService:true};const spoken=[];const synth={getVoices:()=>[local],speaking:false,pending:false,speak(u){spoken.push(u);this.speaking=true;u.onstart()},cancel(){}};const f=browserFixture({speechSynthesis:synth,Utterance:class{constructor(text){this.text=text;}},tts:true}),e=id=>f.elements.get('#'+id);await f.windowEvents.load();await tick();e('avatarOpenHome').handlers.click();e('speechOpen').handlers.click();e('speechText').value='Тест';e('speechText').handlers.input();e('localSpeechInspect').handlers.click();e('localSpeechVoice').value='0';e('localSpeechVoice').handlers.change();e('localSpeechSpeak').handlers.click();assert.equal(spoken.length,1);e('avatarStopSpeech').handlers.click();assert.equal(e('avatarStopSpeech').disabled,false);assert.equal(e('localSpeechSpeak').disabled,true);assert.equal(e('speechSend').disabled,true);await e('speechSend').handlers.click();assert.equal(f.syntheses.length,0);e('voiceStart').handlers.click();await tick();assert.match(e('voiceStatus').textContent,/Запись не запущена/);assert.notEqual(e('avatarStage').dataset.state,'listening');synth.speaking=false;e('avatarStopSpeech').handlers.click();assert.equal(e('avatarStopSpeech').disabled,true);assert.equal(e('localSpeechSpeak').disabled,false);assert.equal(e('speechSend').disabled,false);});

test('neutral presentation is downgrade-only, explicit and reset on hide/navigation/logout',async()=>{
  assert.deepEqual(JSON.parse(ui.chatPayload('fixture',[])),{message:'fixture',history:[]});
  assert.equal(JSON.parse(ui.chatPayload('fixture',[],'neutral')).presentation_mode,'neutral');
  assert.throws(()=>ui.chatPayload('fixture',[],'playful'));
  const f=browserFixture();await openChat(f);const selector=f.elements.get('#chatNeutral');
  const old=f.requests.length;selector.checked=true;assert.equal(f.requests.length,old);
  let p=sendChat(f,'fixture');await tick();assert.equal(JSON.parse(chatCalls(f).at(-1).options.body).presentation_mode,'neutral');f.resolveChat();await p;
  f.document.hidden=true;f.documentEvents.visibilitychange();assert.equal(selector.checked,false);
  f.document.hidden=false;f.documentEvents.visibilitychange();
  p=sendChat(f,'fixture next');await tick();assert.equal(Object.hasOwn(JSON.parse(chatCalls(f).at(-1).options.body),'presentation_mode'),false);f.resolveChat();await p;
  selector.checked=true;f.nav[0].handlers.click();assert.equal(selector.checked,false);
  f.nav[1].handlers.click();selector.checked=true;await f.elements.get('#logoutButton').handlers.click();assert.equal(selector.checked,false);
});


test("login requires a separate credentialed GET: cookie refused is distinct from password or connectivity failure",async()=>{
  const key="k01-require-owner-login";
  for(const [status,notice] of [[401,/Пароль принят.*Secure-cookie/],[503,/Нет подтверждения связи/],["offline",/Нет подтверждения связи/]]){
    const storage=new Map([[key,"1"]]);const f=browserFixture({storage,sessionAfterPost:status,location:{protocol:"http:",hostname:"127.0.0.1"}});await f.windowEvents.load();
    f.elements.get("#loginPassword").value="fixture";await f.elements.get("#loginForm").handlers.submit({preventDefault(){}});
    assert.equal(f.elements.get("#mainApp").hidden,true);assert.match(f.elements.get("#loginError").textContent,notice);assert.doesNotMatch(f.elements.get("#loginError").textContent,/fixture private network detail/);
    assert.equal(f.elements.get("#loginPassword").value,"");assert.equal(storage.get(key),"1");
    assert.deepEqual(f.requests.map(r=>[r.url,r.options.method||"GET"]),[["/auth/session","POST"],["/auth/session","GET"]]);
    for(const r of f.requests){assert.equal(r.options.cache,"no-store");assert.equal(r.options.credentials,"same-origin");assert.equal(r.options.redirect,"error");}
    assert.equal(f.requests[1].options.body,undefined);
  }
});
test("unverified startup and unsafe public HTTP stay locked; successful loopback labels HTTP and reconnect never replays password",async()=>{
  const unsafe=browserFixture({location:{protocol:"http:",hostname:"example.invalid"}});await unsafe.windowEvents.load();unsafe.elements.get("#loginPassword").value="fixture";await unsafe.elements.get("#loginForm").handlers.submit({preventDefault(){}});assert.equal(unsafe.requests.length,0);assert.match(unsafe.elements.get("#loginError").textContent,/Вход заблокирован/);
  for(const options of [{sessionStatus:"offline"},{sessionStatus:503},{sessionPayload:"not-confirmed"}]){const f=browserFixture(options);await f.windowEvents.load();assert.equal(f.elements.get("#mainApp").hidden,true);assert.match(f.elements.get("#loginError").textContent,/Нет подтверждения связи/);}
  const f=browserFixture({location:{protocol:"http:",hostname:"localhost"},sessionStatus:401,sessionAfterPost:200});await f.windowEvents.load();assert.equal(f.elements.get("#mainApp").hidden,true);f.elements.get("#loginPassword").value="fixture";await f.elements.get("#loginForm").handlers.submit({preventDefault(){}});await tick();assert.equal(f.elements.get("#mainApp").hidden,false);assert.equal(f.elements.get(".status-right").textContent,"LOCAL");f.windowEvents.offline();assert.equal(f.elements.get(".status-right").textContent,"CHECK");f.windowEvents.online();await tick();assert.equal(f.elements.get(".status-right").textContent,"LOCAL");assert.equal(f.requests.filter(r=>r.options.method==="POST").length,1);
});
