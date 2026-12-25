const test=require("node:test");
const assert=require("node:assert/strict");
const v=require("../app/neural-volume.js");
const map=require("../app/neural-map.js");
function model(n=4){return map.model({status:"loaded",records:Array.from({length:n},(_,i)=>({id:String(i),status:"active",item_type:"project"}))});}
test("procedural mesh has actual depth and bounded finite triangles and lines",()=>{
  const shell=v.shell();
  assert.ok(shell.triangles.length>10000&&shell.triangles.length<200000);
  assert.equal(shell.triangles.length%24,0);assert.equal(shell.lines.length%16,0);
  assert.ok(shell.triangles.every(Number.isFinite));
  const z=[];for(let i=2;i<shell.triangles.length;i+=8)z.push(shell.triangles[i]);
  assert.ok(Math.max(...z)>1&&Math.min(...z)<-1);
});
test("clusters grow only from confirmed counts, capped and unknown is distinct",()=>{
  const empty=v.buildClusters(model(0)),some=v.buildClusters(model(4)),large=v.buildClusters(model(1500));
  const projects=x=>x.clusters.find(c=>c.key==="projects");
  assert.equal(projects(empty).points.length,0);assert.equal(projects(some).points.length,4);
  assert.equal(projects(large).points.length,v.MAX_PER_AREA);assert.equal(projects(large).count,1500);
  assert.equal(v.buildClusters(map.model({status:"loading"})).clusters[0].count,null);
  assert.ok(some.edges.length===4&&some.clusters.every(c=>!Object.hasOwn(c,"id")));
});
test("animated impulse vertices stay on actual decorative segments and stop in static mode",()=>{
  const scene=v.buildClusters(model(4)),a=v.geometry(scene,1000,true),b=v.geometry(scene,2000,true);
  assert.equal(a.pulses.length/8,scene.edges.length);assert.notDeepEqual(a.pulses,b.pulses);
  assert.equal(v.geometry(scene,1000,false).pulses.length,0);
  for(let i=0;i<scene.edges.length;i++){
    const e=scene.edges[i];
    for(let j=0;j<3;j++)assert.ok(a.pulses[i*8+j]>=Math.min(e.a[j],e.b[j])-1e-6&&a.pulses[i*8+j]<=Math.max(e.a[j],e.b[j])+1e-6);
  }
});
test("projection rotates actual depth and picks only loaded centers",()=>{
  const scene=v.buildClusters(model()),c={yaw:0,pitch:0,zoom:1,focus:[0,0,0]};
  const p=v.project(v.CENTERS.projects,c,390,310),flipped=v.project(v.CENTERS.projects,{...c,yaw:180},390,310);
  assert.ok(p.x>195&&flipped.x<195);assert.equal(v.pick(scene,c,390,310,p.x,p.y),"projects");
  assert.equal(v.pick(v.buildClusters(map.model({status:"error"})),c,390,310,p.x,p.y),null);
  assert.equal(v.pick(scene,c,390,310,0,0),null);
});
test("unavailable WebGL never schedules frames and stops with no private aggregate",()=>{
  const r=new v.Renderer({getContext:()=>null},{raf:()=>{throw Error("no frame");},reduced:()=>false});
  assert.throws(()=>r.set(model()),/WebGL unavailable/);
  r.fail();assert.equal(r.scene,null);assert.equal(r.active,false);assert.equal(r.handle,null);
});
test("volume camera keeps wider tilt and touch zoom without changing avatar defaults",()=>{
  const {OrbitCamera}=require("../app/avatar-stage.js");
  const camera=new OrbitCamera({pitchLimit:85,minZoom:.65,maxZoom:2.4});
  camera.rotate(450,125);assert.deepEqual(camera.snapshot(),{yaw:90,pitch:85,zoom:1});
  camera.down(1,0,0);camera.down(2,30,0);camera.move(2,300,0);assert.equal(camera.zoom,2.4);
  const old=new OrbitCamera();old.rotate(450,125);old.scale(9);assert.deepEqual(old.snapshot(),{yaw:90,pitch:45,zoom:1.8});
});
test("folder scene contains only exact current-page counts and actual root-child containment",()=>{
  const graph=v.buildFolderScene(3,2);
  assert.equal(graph.clusters.length,6);assert.equal(graph.edges.length,5);
  assert.equal(graph.clusters[0].key,null);assert.ok(graph.edges.every(e=>e.a.every(x=>x===0)));
  const c={yaw:0,pitch:12,zoom:1,focus:[0,0,0]};
  for(const node of graph.clusters.slice(1)){
    assert.equal(node.count,1);const p=v.project(node.center,c,390,230);
    assert.equal(v.pick(graph,c,390,230,p.x,p.y),node.key);
  }
  assert.equal(v.geometry(graph,123,false).pulses.length,0);
  assert.equal(v.buildFolderScene(0,0).edges.length,0);
  assert.throws(()=>v.buildFolderScene(11,0));assert.throws(()=>v.buildFolderScene(-1,0));
});
test("confirmed relation joins only selected displayed entry centers with distinct visual encoding",()=>{
 const ordinary=v.buildFolderScene(2,3,"entry:0"),linked=v.buildFolderScene(2,3,"entry:0",[["entry:0","entry:1"],["entry:0","entry:2"]]);
 assert.equal(linked.edges.length,ordinary.edges.length+2);assert.equal(linked.edges.filter(e=>e.kind==="containment").length,5);
 const relation=linked.edges.filter(e=>e.kind==="relation");assert.equal(relation.length,2);
 assert.deepEqual(relation[0].a,linked.clusters.find(n=>n.key==="entry:0").center);assert.deepEqual(relation[0].b,linked.clusters.find(n=>n.key==="entry:1").center);
 const vertices=v.geometry(linked,0,false).links;assert.ok(Math.abs(vertices.at(-2)-.86)<1e-6);
 assert.equal(v.geometry(linked,0,false).pulses.length,0);
 for(const pairs of [[["entry:1","entry:0"]],[["entry:0","folder:0"]],[["entry:0","entry:9"]],[["entry:0","entry:0"]],[["entry:0","entry:1"],["entry:0","entry:1"]]])assert.throws(()=>v.buildFolderScene(2,3,"entry:0",pairs));
});
