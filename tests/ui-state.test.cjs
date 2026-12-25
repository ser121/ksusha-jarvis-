const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
const ui = require("../app/ui-state.js");
const recorder = require("../app/voice-recorder.js");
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
  const caches = {keys:async()=>["k01-shell-v2","k01-shell-v3","unrelated-cache"],
    delete:async key=>deleted.push(key), open:async()=>({match:async()=>"static",addAll:async()=>{}})};
  vm.runInNewContext(source("sw.js"), {self,caches,URL,fetch:()=>{throw new Error("unexpected network");}});
  for (const [method,url] of [["GET","https://k01.example/v2/memory"],["GET","https://k01.example/auth/session"],
    ["GET","https://k01.example/agent/tasks"],["POST","https://k01.example/app/app.js"],
    ["GET","https://k01.example/app/app.js?private=1"],["GET","https://other.example/app/app.js"]]) {
    let intercepted = false;
    handlers.fetch({request:{method,url},respondWith:()=>{intercepted=true;}});
    assert.equal(intercepted,false);
  }
  let response;
  handlers.fetch({request:{method:"GET",url:"https://k01.example/app/app.js"},respondWith:p=>response=p});
  assert.equal(await response,"static");
  let activated; handlers.activate({waitUntil:p=>activated=p}); await activated;
  assert.deepEqual(deleted,["k01-shell-v2"]);
});

class Element {
  constructor() {this.handlers={};this.children=[];this.dataset={};this.hidden=false;this.disabled=false;this.value="";this.textContent="";this.style={};this.classList={toggle(){}};}
  addEventListener(type,fn){this.handlers[type]=fn;}
  querySelector(sel){return this.sub?.[sel] || (this.sub={...this.sub,[sel]:new Element()})[sel];}
  append(...children){this.children.push(...children);}
  replaceChildren(...children){this.children=children;}
  scrollIntoView(){}
  setAttribute(){}
  removeAttribute(name){delete this[name];}
  pause(){}
}
function browserFixture(){
  const elements = new Map([...source("index.html").matchAll(/id="([^"]+)"/g)].map(m=>["#"+m[1],new Element()]));
  for (const extra of [".status-right",".chat-status span","#chatForm button"]) elements.set(extra,new Element());
  const folders = Object.keys(ui.FOLDERS).map(folder=>{const el=new Element();el.dataset.folder=folder;return el;});
  const nav = ["home","chat","memory","work","more"].map(view=>{const el=new Element();el.dataset.view=view;return el;});
  const windowEvents={}, documentEvents={}, requests=[];
  const document={querySelector:s=>{if(!elements.has(s))throw new Error("missing "+s);return elements.get(s);},
    querySelectorAll:s=>s===".branch"?folders:s===".branch small"?folders.map(e=>e.querySelector("small")):nav,
    createElement:()=>new Element(),addEventListener:(n,fn)=>documentEvents[n]=fn};
  let pendingChat, queued=false;
  const response=(data,status=200)=>({ok:status<300,status,json:async()=>data});
  const fetch=async (url,options={})=>{
    requests.push({url,options});
    if (url==="/auth/session") return response({status:"authenticated"});
    if (url==="/health") return response({status:"healthy",ai_configured:false});
    if (url==="/voice/capabilities") return response({transcription:false,synthesis:false});
    if (url==="/v2/memory") return response([{id:"1",status:"active",item_type:"project",title:"Синтетический проект",content:"fixture"}]);
    if (url==="/agent/tasks") {
      if(options.method==="POST"){queued=true;return response({id:"task",status:"queued"});}
      return response(queued?[{id:"task",tool:"clock.now",status:"queued",result:null}]:[]);
    }
    if (url==="/chat") return new Promise(resolve=>{pendingChat=()=>resolve(response({answer:"Старый приватный ответ"}));});
    throw new Error("unexpected "+url);
  };
  const window={K01UI:ui,K01VoiceRecorder:recorder,isSecureContext:false,URL,
    addEventListener:(n,fn)=>windowEvents[n]=fn,scrollTo(){}};
  vm.runInNewContext(source("app.js"), {window,document,navigator:{},fetch,AbortController,URL,Blob,console,setTimeout,clearTimeout,encodeURIComponent});
  return {elements,folders,nav,windowEvents,requests,resolveChat:()=>pendingChat()};
}
const tick=()=>new Promise(resolve=>setImmediate(resolve));

test("authenticated PWA loads actual memory and task queue; ignores late private chat after logout", async () => {
  const f=browserFixture();
  assert.equal(f.requests.length,0);
  await f.windowEvents.load(); await tick();
  f.nav[2].handlers.click(); await tick();
  assert.equal(f.elements.get("#memoryCount").textContent,"1 активных записей");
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
