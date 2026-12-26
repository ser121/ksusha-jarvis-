const test=require("node:test");
const assert=require("node:assert/strict");
const {FolderBrowser,page,validateMutation}=require("../app/folder-browser.js");
const ID="8c5a37bd-3fce-4a65-a808-65128502ec02",OTHER="8c5a37bd-3fce-4a65-a808-65128502ec03";
const now="2026-12-25T00:00:00Z";
const row=(extra={})=>({id:ID,parent_id:null,name:"Проекты",status:"active",revision:0,created_at:now,updated_at:now,...extra});
const listing=(items=[],offset=0,total=items.length)=>({items,offset,limit:20,total,scanned:items.length,omitted:0,next_offset:offset+items.length<total?offset+items.length:null,pagination_limited:false});
class Element{
  constructor(){this.handlers={};this.children=[];this.hidden=false;this.disabled=false;this.value="";this.textContent="";}
  addEventListener(k,f){this.handlers[k]=f;} append(...x){this.children.push(...x);}replaceChildren(...x){this.children=x;}
}
function fixture(handler){
  const elements=new Map(),calls=[];let active=true;
  const get=id=>{if(!elements.has(id))elements.set(id,new Element());return elements.get(id);};
  const b=new FolderBrowser({get,element:()=>new Element(),api:async(path,options)=>{calls.push({path,options});return handler(path,options);},active:()=>active,openEdit:()=>{}});
  return {b,get,calls,disable:()=>{active=false;}};
}
test("strict folder pages reject wrong parent, false counts, unsafe record IDs and extra fields",()=>{
  const r={...row(),folder_count:1,item_count:2};
  assert.equal(page(listing([r]),"folders",0,null).items[0].name,"Проекты");
  assert.throws(()=>page(listing([{...r,parent_id:OTHER}]),"folders",0,null));
  assert.throws(()=>page({...listing([r]),scanned:2},"folders",0,null));
  assert.throws(()=>page(listing([{...r,metadata:"private"}]),"folders",0,null));
  assert.throws(()=>page(listing([{id:"../private",item_type:"fact",title:"Test",placement_revision:0}]),"entries",0,null));
});
test("v1 unavailable status never calls list or migration",async()=>{
  const f=fixture(()=>({enabled:false,migration_required:true}));
  await f.b.open();
  assert.equal(f.calls.length,1);assert.equal(f.get("realFoldersControls").hidden,true);
  assert.match(f.get("realFoldersStatus").textContent,/миграция/);
  f.get("realFolderConfirm").handlers.click();assert.equal(f.calls.length,1);
});
test("create name is a draft until separate confirmation, no automatic retry",async()=>{
  let exists=false;
  const f=fixture((path,options)=>{
    if(path.endsWith("capabilities"))return {enabled:true,migration_required:false};
    if(options.method==="POST"){exists=true;return row();}
    if(path.includes("/entries?"))return listing();
    return listing(exists?[{...row(),folder_count:0,item_count:0}]:[]);
  });
  await f.b.open();assert.equal(f.calls.length,3);
  f.get("realFolderName").value="Проекты";f.b.prepareName("create");
  assert.equal(f.calls.length,3);assert.equal(f.get("realFolderConfirmPanel").hidden,false);
  await f.b.confirm();
  assert.equal(f.calls.filter(x=>x.options.method==="POST").length,1);
  assert.deepEqual(JSON.parse(f.calls[3].options.body),{name:"Проекты",parent_id:null,confirm:true});
  assert.equal(f.get("realFoldersList").children.length,1);
  await f.b.confirm();assert.equal(f.calls.length,6);
});
test("changing prepared name clears confirmation and ambiguous result requires explicit refresh",async()=>{
  const f=fixture((path,opts)=>{
    if(path.endsWith("capabilities"))return {enabled:true,migration_required:false};
    if(opts.method==="POST")return {bad:"unexpected"};
    return listing();
  });
  await f.b.open();f.get("realFolderName").value="Проекты";f.b.prepareName("create");
  f.get("realFolderName").value="Другое";f.get("realFolderName").handlers.input();
  await f.b.confirm();assert.equal(f.calls.length,3);
  f.b.prepareName("create");await f.b.confirm();
  assert.equal(f.calls.length,4);assert.match(f.get("realFoldersStatus").textContent,/Результат не подтверждён/);
  await f.b.confirm();assert.equal(f.calls.length,4);
});
test("close clears private folder state and stale response cannot restore it",async()=>{
  let resolveFolders,resolveEntries;
  const f=fixture((path)=>{
    if(path.endsWith("capabilities"))return {enabled:true,migration_required:false};
    return new Promise(resolve=>{if(path.includes("/entries?"))resolveEntries=resolve;else resolveFolders=resolve;});
  });
  const pending=f.b.open();await new Promise(r=>setImmediate(r));
  f.b.close();resolveFolders(listing([{...row(),folder_count:0,item_count:0}]));resolveEntries(listing());await pending;
  assert.equal(f.get("realFoldersPanel").hidden,true);assert.equal(f.get("realFoldersList").children.length,0);
  assert.equal(f.b.children,null);
});
test("mutation response must bind exact revision/id/destination",()=>{
  const pending={kind:"assign",body:{item_id:"r1",folder_id:ID,expected_revision:3}};
  assert.equal(validateMutation(pending,{item_id:"r1",folder_id:ID,revision:4}),true);
  assert.equal(validateMutation(pending,{item_id:"r1",folder_id:OTHER,revision:4}),false);
  assert.equal(validateMutation(pending,{item_id:"r1",folder_id:ID,revision:3}),false);
});
test("failed list refresh is explicit and recoverable without reopening or auto retry",async()=>{
  let failed=true;
  const f=fixture((path)=>{
    if(path.endsWith("capabilities"))return {enabled:true,migration_required:false};
    if(failed&&path.includes("/entries?"))throw new Error("offline");
    return listing();
  });
  await f.b.open();
  assert.match(f.get("realFoldersStatus").textContent,/Не удалось/);
  assert.equal(f.calls.length,3);
  assert.equal(f.get("realFoldersRefresh").disabled,false);
  failed=false;
  f.b.refresh();await new Promise(r=>setImmediate(r));
  assert.equal(f.calls.length,5);assert.match(f.get("realFoldersStatus").textContent,/Папок: 0/);
});
test("moving a folder into its own visible descendant is blocked before preparing POST",async()=>{
  const f=fixture((path)=>{
    if(path.endsWith("capabilities"))return {enabled:true,migration_required:false};
    return listing();
  });
  await f.b.open();
  f.b.move={kind:"move",id:ID,revision:0,name:"Root",oldParent:null};
  f.b.trail=[{id:ID,name:"Root"},{id:OTHER,name:"Child"}];
  assert.equal(f.b.canMoveHere(),false);f.b.prepareMove();
  assert.equal(f.b.pending,null);
  assert.equal(f.calls.length,3);
});
test("category responses must attest selected scope and contain only matching record types",()=>{
  const project={id:"p1",item_type:"project",title:"Synthetic project",placement_revision:1};
  const pageData={...listing([project]),category:"projects"};
  assert.equal(page(pageData,"entries",0,null,"projects").items[0].id,"p1");
  assert.throws(()=>page(listing([project]),"entries",0,null,"projects"));
  assert.throws(()=>page({...pageData,category:"people"},"entries",0,null,"projects"));
  assert.throws(()=>page({...pageData,items:[{...project,item_type:"fact"}]},"entries",0,null,"projects"));
  assert.throws(()=>page(pageData,"entries",0,null));
  assert.throws(()=>page({...listing(),category:"bad"},"folders",0,null,"bad"));
  assert.throws(()=>page({...listing([{...row(),folder_count:0,item_count:0}]),category:"projects"},"folders",0,null,"projects"));
});
test("scoped browsing only exposes matching paths and exact edit, with separate all-folder management",async()=>{
  const f=fixture((path)=>{
    if(path.endsWith("capabilities"))return {enabled:true,migration_required:false};
    const scoped=path.includes("category=projects");
    const result=path.includes("/entries?")?listing():listing([{...row(),folder_count:1,item_count:0}]);
    return scoped?{...result,category:"projects"}:result;
  });
  await f.b.open("projects");
  assert.equal(f.calls.length,3);assert.ok(f.calls.slice(1).every(x=>x.path.includes("category=projects")));
  assert.match(f.get("realFoldersTrail").textContent,/Проекты/);
  assert.equal(f.get("realFolderMutations").hidden,true);
  assert.equal(f.get("realFoldersList").children[0].children[2].children.length,1);
  f.get("realFolderName").value="No";f.b.prepareName("create");
  f.b.prepare({kind:"archive",description:"No"});await f.b.confirm();
  assert.equal(f.b.pending,null);assert.equal(f.calls.length,3);
  await f.b.open(null);
  assert.equal(f.calls.length,6);assert.ok(f.calls.slice(4).every(x=>!x.path.includes("category=")));
  assert.equal(f.get("realFolderMutations").hidden,false);
  assert.equal(f.get("realFoldersList").children[0].children[2].children.length,4);
});
test("old server ignoring category query fails closed and never displays broad results",async()=>{
  const f=fixture(path=>path.endsWith("capabilities")?{enabled:true,migration_required:false}:listing());
  await f.b.open("projects");
  assert.match(f.get("realFoldersStatus").textContent,/Не удалось/);
  assert.equal(f.b.children,null);assert.equal(f.b.entries,null);
  assert.equal(f.get("realFoldersList").children.length,0);
  assert.equal(f.calls.length,3);
});
test("switching category cancels old scoped pages and detached rows",async()=>{
  let resolveFolders,resolveEntries;
  const f=fixture(path=>{
    if(path.endsWith("capabilities"))return {enabled:true,migration_required:false};
    if(path.includes("category=projects"))return new Promise(resolve=>{if(path.includes("/entries?"))resolveEntries=resolve;else resolveFolders=resolve;});
    return {...listing(),category:"people"};
  });
  const old=f.b.open("projects");await new Promise(r=>setImmediate(r));
  await f.b.open("people");
  resolveFolders({...listing([{...row(),folder_count:0,item_count:1}]),category:"projects"});
  resolveEntries({...listing(),category:"projects"});await old;
  assert.equal(f.b.category,"people");assert.equal(f.b.children.category,"people");
  assert.equal(f.b.children.total,0);assert.match(f.get("realFoldersTrail").textContent,/Сведения/);
});
test("graph snapshot contains bounded page labels and selection cannot bypass generation or scope",async()=>{
 const entered=[];
 const f=fixture(path=>{
   if(path.endsWith("capabilities"))return {enabled:true,migration_required:false};
   if(path.includes("/entries?"))return {...listing([{id:"r1",title:"Synthetic",item_type:"project",placement_revision:0}]),category:"projects"};
   return {...listing([{...row(),folder_count:1,item_count:1}]),category:"projects"};
 });
 f.b.openEdit=id=>entered.push(id);await f.b.open("projects");
 const graph=f.b.graphSnapshot();assert.deepEqual(graph.folders.labels,["Проекты"]);assert.deepEqual(graph.entries.labels,["Synthetic"]);
 assert.equal(f.b.openGraphNode("entry:0",graph.generation-1),false);
 assert.equal(f.b.openGraphNode("entry:1",graph.generation),false);
 assert.equal(f.b.openGraphNode("entry:0",graph.generation),true);
 assert.deepEqual(entered,["r1"]);assert.equal(f.calls.length,3);
 f.b.close();assert.equal(f.b.graphSnapshot(),null);assert.equal(f.b.openGraphNode("entry:0",graph.generation),false);
});
test("one explicit selected record relation read intersects current authorized page and excludes outside nodes",async()=>{
 const ids=["r1","r2","r3"],entry=(id)=>({id,item_type:"project",title:"Test "+id,placement_revision:0});
 const link=(related,id)=>({id,item_a:"r1",item_b:related,status:"active",revision:0,created_at:now,updated_at:now,related_id:related,related_type:"project",related_title:"Never draw title"});
 const f=fixture(path=>{
   if(path==="/v2/memory/folders/capabilities"||path==="/v2/memory/links/capabilities")return {enabled:true,migration_required:false};
   if(path.includes("/folders/entries?"))return listing(ids.map(entry));
   if(path.includes("/memory/links?"))return {...listing([link("r2",ID),link("z-outside",OTHER)]),item_id:"r1",status:"active"};
   return listing([]);
 });
 await f.b.open();const gen=f.b.graphSnapshot().generation;assert.equal(f.calls.length,3);
 const abort=new AbortController();assert.equal(await f.b.graphRelations("folder:0",gen,abort.signal),null);assert.equal(f.calls.length,3);
 const result=await f.b.graphRelations("entry:0",gen,abort.signal);
 assert.deepEqual(result,{available:true,pairs:[["entry:0","entry:1"]],total:2,received:2,omitted:0,more:false});
 assert.equal(f.calls.length,5);assert.match(f.calls[4].path,/item_id=r1&status=active&offset=0&limit=20/);
 assert.equal(JSON.stringify(result).includes("Never draw title"),false);assert.equal(JSON.stringify(result).includes("z-outside"),false);
 f.b.close();assert.equal(await f.b.graphRelations("entry:0",gen,abort.signal),null);
});
