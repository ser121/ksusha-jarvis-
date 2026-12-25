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
 f.g.show();assert.deepEqual(f.calls.at(-1),[1,1,null]);assert.match(f.get("folderGraphStatus").textContent,/всего 30/);
 assert.match(f.get("folderGraphStatus").textContent,/Лимит 10/);assert.match(f.get("folderGraphStatus").textContent,/недоступны/);
 f.g.select("folder:0");assert.deepEqual(f.calls.at(-1),[1,1,"folder:0"]);assert.deepEqual(f.opened,[]);
 f.get("folderGraphOpen").handlers.click();assert.deepEqual(f.opened,[["folder:0",1]]);
 f.g.update(null,false);assert.equal(f.g.data,null);assert.equal(f.get("folderGraphOpen").disabled,true);
});
test("refresh clears selection, hidden scope closes and removes metadata",()=>{
 const f=setup();f.g.show();f.g.select("entry:0");f.g.update(f.make(2),false);assert.equal(f.g.choice,null);
 f.get("folderGraphOpen").handlers.click();assert.equal(f.opened.length,0);
 f.g.select("entry:0");f.inactive();f.g.update(f.make(2),false);
 assert.equal(f.g.enabled,false);assert.equal(f.get("folderGraphChoice").children.length,0);assert.equal(f.g.data,null);
});
