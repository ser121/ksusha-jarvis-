const test=require("node:test");
const assert=require("node:assert/strict");
const map=require("../app/neural-map.js");
const {FOLDERS}=require("../app/ui-state.js");
const row=(id,type,extra={})=>({id,item_type:type,status:"active",title:"PRIVATE",content:"PRIVATE CONTENT",...extra});

test("six categories map exact existing types, do not export private content or IDs",()=>{
  for(const area of map.AREAS)assert.deepEqual(area.types,FOLDERS[area.key].types);
  const m=map.model({status:"loaded",records:[row("PRIVATE-ID","fact"),row("2","project"),row("3","event"),row("4","conversation_note"),row("2","task"),row("5","unknown"),row("6","fact",{status:"archived"})],selected:"notes",savedId:"3"});
  assert.equal(m.received,7);assert.equal(m.counted,4);assert.equal(m.skipped,3);
  assert.equal(m.nodes.find(n=>n.key==="notes").count,2);
  assert.equal(m.nodes.find(n=>n.key==="notes").saved,true);
  assert.equal(m.nodes.find(n=>n.key==="notes").selected,true);
  assert.doesNotMatch(JSON.stringify(m),/PRIVATE|PRIVATE-ID/);
});
test("unknown/loading/error are null, loaded empty is zero; bounded map labels actual subset",()=>{
  for(const status of ["unloaded","loading","error"]){
    const m=map.model({status,records:[row("1","fact")]});
    assert.equal(m.counted,null);assert.ok(m.nodes.every(n=>n.count===null));
  }
  assert.equal(map.model({status:"loaded",records:[]}).counted,0);
  const records=Array.from({length:map.LIMIT+1},(_,i)=>row(String(i),"fact"));
  const m=map.model({status:"loaded",records});assert.equal(m.counted,map.LIMIT);
  assert.equal(m.received,map.LIMIT+1);assert.equal(m.truncated,true);
});
test("only ranked response highlights actual matching categories, local fallback never",()=>{
  const args={status:"loaded",records:[row("1","fact"),row("2","task")],searchItems:[row("2","task"),row("2","task"),row("3","event")]};
  const m=map.model({...args,searchMode:"ranked"});
  assert.equal(m.matched,2);assert.equal(m.nodes.find(n=>n.key==="tasks").matches,1);
  assert.equal(m.nodes.find(n=>n.key==="notes").matches,1);
  assert.equal(m.nodes.find(n=>n.key==="people").matches,0);
  assert.ok(map.model({...args,searchMode:"fallback"}).nodes.every(n=>n.matches===null));
});
test("projection rotates full circle and keeps anchors inside bounds even after invalid/huge zoom",()=>{
  const first=map.projection(0,0,1),turned=map.projection(60,0,1);
  assert.notDeepEqual(first,turned);
  const wrapped=map.projection(360,0,1);
  for(let i=0;i<first.length;i++){assert.ok(Math.abs(first[i].x-wrapped[i].x)<1e-8);assert.ok(Math.abs(first[i].y-wrapped[i].y)<1e-8);}
  for(const p of [...map.projection(100,999,999),...map.projection(NaN,NaN,NaN)])assert.ok(p.x>=14&&p.x<=86&&p.y>=14&&p.y<=86);
});
test("server owned whole-store counts drive visual growth without full record payload",()=>{
  const aggregate={total_active:106,counts:{fact:100,project:6,task:0,decision:0,preference:0,event:0,conversation_note:0},omitted:0};
  const m=map.model({status:"loaded",records:[row("1","fact")],aggregate});
  assert.equal(m.source,"server_counts");assert.equal(m.counted,106);assert.equal(m.received,1);
  assert.equal(m.nodes.find(n=>n.key==="people").count,100);
  assert.equal(m.nodes.find(n=>n.key==="projects").count,6);
  assert.equal(map.model({status:"unloaded",records:[],aggregate}).counted,null);
  assert.equal(map.model({status:"loaded",records:[row("1","fact")],aggregate:{...aggregate,total_active:9}}).counted,1);
});
