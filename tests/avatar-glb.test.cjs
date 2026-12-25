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
