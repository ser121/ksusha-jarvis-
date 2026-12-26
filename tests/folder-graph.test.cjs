const test=require("node:test");
const assert=require("node:assert/strict");
const {FolderGraph}=require("../app/folder-graph.js"),{OrbitCamera}=require("../app/avatar-stage.js");
class El{
 constructor(){this.handlers={};this.children=[];this.value="";this.disabled=false;this.hidden=true;this.textContent="";}
 addEventListener(name,fn){this.handlers[name]=fn;}setAttribute(name,value){this[name]=value;}replaceChildren(...nodes){this.children=nodes;}append(...nodes){this.children.push(...nodes);}
}
function setup(){
 const els=new Map(),calls=[],opened=[];let active=true;
 const get=id=>{if(!els.has(id))els.set(id,new El());return els.get(id);};
 const make=(generation=1)=>({generation,folders:{labels:["Test private metadata"],offset:0,received:12,total:30,omitted:1},entries:{labels:["Record label"],offset:20,received:1,total:21,omitted:0}});
 class R{constructor(){this.active=false;}orbit(){this.active=true;}setFolderGraph(...args){calls.push(args);}stop(){this.active=false;}}
 const g=new FolderGraph({get,element:()=>new El(),current:()=>make(),openNode:(...args)=>opened.push(args),active:()=>active,volume:{Renderer:R},Camera:OrbitCamera,win:{}});
 return {g,get,calls,opened,make,inactive:()=>{active=false;}};
}
test("explicit graph opens only locally; renderer sees counts and opaque keys, not labels/IDs",()=>{
 const f=setup();f.g.update(f.make(),false);assert.equal(f.calls.length,0);assert.equal(f.g.data,null);
 f.g.show();assert.deepEqual(f.calls.at(-1),[1,1,null,[]]);assert.match(f.get("folderGraphStatus").textContent,/всего 30/);
 assert.match(f.get("folderGraphStatus").textContent,/Лимит 10/);assert.match(f.get("folderGraphStatus").textContent,/недоступны/);
 f.g.select("folder:0");assert.deepEqual(f.calls.at(-1),[1,1,"folder:0",[]]);assert.deepEqual(f.opened,[]);
 f.get("folderGraphOpen").handlers.click();assert.deepEqual(f.opened,[["folder:0",1]]);
 f.g.update(null,false);assert.equal(f.g.data,null);assert.equal(f.get("folderGraphOpen").disabled,true);
});
test("refresh clears selection, hidden scope closes and removes metadata",()=>{
 const f=setup();f.g.show();f.g.select("entry:0");f.g.update(f.make(2),false);assert.equal(f.g.choice,null);
 f.get("folderGraphOpen").handlers.click();assert.equal(f.opened.length,0);
 f.g.select("entry:0");f.inactive();f.g.update(f.make(2),false);
 assert.equal(f.g.enabled,false);assert.equal(f.get("folderGraphChoice").children.length,0);assert.equal(f.g.data,null);
});
test("selected-record relation read is explicit, bounded projection passed to renderer, stale choice clears it",async()=>{
 const els=new Map(),calls=[],reads=[];let release,timer,active=true;
 const get=id=>{if(!els.has(id))els.set(id,new El());return els.get(id);};
 const snap={generation:7,folders:{labels:["Folder"],offset:0,received:1,total:1,omitted:0},entries:{labels:["One","Two","Three"],offset:0,received:3,total:3,omitted:0}};
 class R{constructor(){this.active=false;}orbit(){this.active=true;}setFolderGraph(...args){calls.push(args);}stop(){this.active=false;}}
 const g=new FolderGraph({get,element:()=>new El(),current:()=>snap,openNode:()=>{},loadRelations:(key,gen,signal)=>{reads.push({key,gen,signal});return new Promise(r=>release=r)},active:()=>active,volume:{Renderer:R},Camera:OrbitCamera,win:{},setTimer:f=>{timer=f;return 1},clearTimer:()=>{}});
 g.show();g.select("folder:0");await g.requestRelations();assert.equal(reads.length,0);
 g.select("entry:0");assert.equal(reads.length,0);const first=g.requestRelations();assert.equal(reads.length,1);
 release({available:true,pairs:[["entry:0","entry:1"]],total:23,received:20,omitted:0,more:true});await first;
 assert.deepEqual(calls.at(-1),[1,3,"entry:0",[["entry:0","entry:1"]]]);
 assert.match(get("folderGraphLinkStatus").textContent,/первая страница/);assert.match(get("folderGraphLinkList").children[0].textContent,/Two/);
 const second=g.requestRelations();g.select("entry:2");assert.equal(reads[1].signal.aborted,true);
 release({available:true,pairs:[["entry:0","entry:1"]],total:1,received:1,omitted:0,more:false});await second;
 assert.deepEqual(calls.at(-1),[1,3,"entry:2",[]]);assert.equal(get("folderGraphLinkList").children.length,0);
 const third=g.requestRelations();timer();assert.equal(reads[2].signal.aborted,true);
 release({available:true,pairs:[],total:0,received:0,omitted:0,more:false});await third;
 assert.match(get("folderGraphLinkStatus").textContent,/Предел ожидания/);
 active=false;g.update(null,true);assert.equal(g.relations,null);assert.equal(get("folderGraphLinkStatus").textContent,"");
});
test("projection rejects invented, duplicate, non-entry or out-of-bounds opaque endpoints",()=>{
 const valid=require("../app/folder-graph.js").validProjection,source="entry:0",keys=["entry:0","entry:1","folder:0"];
 const good={available:true,pairs:[[source,"entry:1"]],total:1,received:1,omitted:0,more:false};
 assert.equal(valid(good,source,keys),good);
 for(const bad of [{...good,pairs:[[source,"folder:0"]]},{...good,pairs:[[source,"entry:9"]]},{...good,pairs:[["entry:1",source]]},{...good,pairs:[[source,"entry:1"],[source,"entry:1"]],received:2,total:2},{...good,extra:"private"},{...good,more:true}])assert.throws(()=>valid(bad,source,keys));
});
