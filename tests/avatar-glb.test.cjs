const test=require("node:test");
const assert=require("node:assert/strict");
const fixture=require("../app/avatar-fixture.js");
const glb=require("../app/avatar-glb.js");
test("narrow neutral GLB renderer parses actual embedded geometry with depth and 1.73m fixture",()=>{
  const data=glb.geometry(fixture.bytes());
  assert.equal(data.triangles,880);assert.ok(Math.abs(data.height-1.73)<1e-5);
  assert.equal(data.mesh.length,880*3*6);assert.ok(data.mesh.every(Number.isFinite));
  let z=[];for(let i=2;i<data.mesh.length;i+=6)z.push(data.mesh[i]);
  assert.ok(Math.max(...z)>0&&Math.min(...z)<0);
});
test("reject truncated, wrong header, excess index, nonfinite position and unsupported fixture",()=>{
  const bytes=fixture.bytes();
  const badHeader=bytes.slice();badHeader[0]=0;
  const idx=bytes.slice(),v=new DataView(idx.buffer),jsonLen=v.getUint32(12,true),bin=28+jsonLen;
  const doc=JSON.parse(new TextDecoder().decode(idx.subarray(20,20+jsonLen)));
  v.setUint16(bin+doc.bufferViews[1].byteOffset,65535,true);
  const nan=bytes.slice();new DataView(nan.buffer).setFloat32(bin,NaN,true);
  for(const bad of [bytes.slice(0,-1),badHeader,idx,nan,new Uint8Array(100000)])assert.throws(()=>glb.geometry(bad));
});
test("unavailable WebGL and empty canvas fail safely without GPU state",()=>{
  const r=new glb.Renderer({clientWidth:320,clientHeight:250,getContext:()=>null},fixture.bytes);
  assert.throws(()=>r.draw({yaw:0,pitch:0,zoom:1}),/WebGL unavailable/);
  r.stop();assert.equal(r.gpu,null);
  assert.equal(new glb.Renderer({clientWidth:0,clientHeight:0},fixture.bytes).draw({yaw:0,pitch:0,zoom:1}),false);
});
test("local room has deterministic bounded non-coplanar geometry and exactly twelve material batches",()=>{
  const a=glb.roomGeometry(),b=glb.roomGeometry();assert.deepEqual(a,b);assert.equal(a.triangles,376);assert.equal(a.groups.length,12);
  assert.equal(a.mesh.length,a.triangles*3*6);assert.ok(a.mesh.every(Number.isFinite));
  let next=0;
  for(const g of a.groups){
    assert.equal(g.first,next);assert.equal(g.count%3,0);assert.ok(g.count>0);
    assert.ok(g.tint.every(x=>x>=0&&x<=1));assert.ok(g.glow>=0&&g.glow<=1);next+=g.count;
  }
  assert.equal(next,a.mesh.length/6);
  for(let i=0;i<a.mesh.length;i+=6){assert.ok(a.mesh.slice(i,i+3).every(x=>Math.abs(x)<=1.6));assert.equal(Math.hypot(...a.mesh.slice(i+3,i+6)),1);}
  const group=name=>a.groups.find(g=>g.name===name);
  assert.ok(glb.roomGroupVisible(group("back-wall"),{yaw:0,pitch:0}));assert.equal(glb.roomGroupVisible(group("back-wall"),{yaw:180,pitch:0}),false);
  assert.ok(glb.roomGroupVisible(group("side-wall"),{yaw:-90,pitch:0}));assert.equal(glb.roomGroupVisible(group("side-wall"),{yaw:90,pitch:0}),false);
  assert.ok(glb.roomGroupVisible(group("desk"),{yaw:180,pitch:45}));
});
test("room buffer is allocated only on demand, reused and explicitly deleted",()=>{
  let made=0,uploaded=0,deleted=0;
  const r=new glb.Renderer({},fixture.bytes);
  const fake={ARRAY_BUFFER:1,STATIC_DRAW:2,createBuffer(){made++;return {id:made}},bindBuffer(){},bufferData(_t,mesh){uploaded++;assert.ok(mesh instanceof Float32Array)},deleteBuffer(){deleted++}};
  r.gpu={gl:fake,room:null};assert.equal(made,0);const a=r.roomBuffer();assert.equal(r.roomBuffer(),a);assert.equal(made,1);assert.equal(uploaded,1);
  r.dropRoom();assert.equal(deleted,1);assert.equal(r.gpu.room,null);r.dropRoom();assert.equal(deleted,1);
});
