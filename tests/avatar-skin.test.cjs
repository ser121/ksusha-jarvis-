const test=require("node:test");
const assert=require("node:assert/strict");
const skin=require("../app/avatar-skin.js"),fixture=require("../app/avatar-skin-fixture.js"),old=require("../app/avatar-glb.js"),base=require("../app/avatar-fixture.js");
test("two-joint GLB skin decodes exact rest geometry, weighted clip changes actual vertices/normals",()=>{
 const data=skin.geometry(fixture.bytes()),parsed=skin.parse(fixture.bytes());
 assert.equal(data.triangles,880);assert.ok(Math.abs(data.duration-2.4)<1e-6);assert.deepEqual(data.mesh,old.geometry(base.bytes()).mesh);
 assert.deepEqual(data.pose(0),data.mesh);assert.deepEqual(data.pose(1),data.mesh);
 assert.notDeepEqual(data.pose(.25),data.mesh);assert.notDeepEqual(data.pose(.5),data.pose(.25));assert.ok(data.pose(.5).every(Number.isFinite));
 assert.ok(parsed.weights.some(w=>w[0]>0&&w[1]>0));assert.ok(parsed.weights.some(w=>w[1]===1));
 assert.equal(parsed.matrices.length,2);assert.equal(parsed.times.length,5);
 for(const args of [[-1],[1.1],[NaN],[.5,.1]])assert.throws(()=>data.pose(...args));
 assert.throws(()=>old.geometry(fixture.bytes()));assert.throws(()=>skin.geometry(base.bytes()));
});
test("reject malformed weights, joints, inverse bind, keyframes, skin metadata and truncation",()=>{
 const raw=fixture.bytes(),v=new DataView(raw.buffer),n=v.getUint32(12,true),start=28+n,doc=JSON.parse(new TextDecoder().decode(raw.slice(20,20+n)));
 const altered=(fn)=>{const copy=raw.slice();const view=new DataView(copy.buffer);fn(view,copy);return copy;};
 const at=k=>start+doc.bufferViews[k].byteOffset;
 const corrupt=[
  altered(v=>v.setUint8(at(2)+1,9)),
  altered(v=>v.setFloat32(at(3),.2,true)),
  altered(v=>v.setFloat32(at(3),NaN,true)),
  altered(v=>v.setFloat32(at(4)+16*4+12*4,50,true)),
  altered(v=>v.setFloat32(at(5)+8,.1,true)),
  altered(v=>v.setFloat32(at(6)+4*4+0,.8,true)),
  raw.slice(0,-1),new Uint8Array(100000)
 ];
 for(const item of corrupt)assert.throws(()=>skin.geometry(item));
 const bad=raw.slice(),text=new TextDecoder().decode(bad.slice(20,20+n));
 const replaced=text.replace('"joints":[1,2]','"joints":[2,1]');assert.equal(replaced.length,text.length);bad.set(new TextEncoder().encode(replaced),20);assert.throws(()=>skin.geometry(bad));
});
test("explicit bounded skin animation resets on stop, hidden or stale RAF; no timer loop survives",()=>{
 let active=true,reduced=false,seq=0,timer,cleared=0;const frames=new Map(),poses=[],status=[];
 const c=new skin.SkinClock({raf:f=>{frames.set(++seq,f);return seq},caf:n=>frames.delete(n),active:()=>active,reduced:()=>reduced,onPose:p=>poses.push(p),onStatus:s=>status.push(s),setTimer:f=>{timer=f;return 7},clearTimer:n=>{assert.equal(n,7);cleared++}});
 const frame=t=>{const [key,fn]=frames.entries().next().value;frames.delete(key);fn(t);};
 assert.equal(c.start(),true);frame(100);frame(700);assert.ok(poses.at(-1)>.2);frame(2500);assert.equal(c.running,false);assert.equal(poses.at(-1),0);assert.equal(frames.size,0);
 assert.equal(c.start(),true);const oldFrame=frames.values().next().value;c.stop();assert.equal(c.start(),true);oldFrame(2000);assert.equal(c.running,true);assert.equal(frames.size,1);
 active=false;frame(2100);assert.equal(c.running,false);assert.equal(frames.size,0);assert.equal(c.start(),false);
 active=true;reduced=true;assert.equal(c.start(),false);reduced=false;assert.equal(c.start(),true);timer();assert.equal(c.running,false);assert.equal(frames.size,0);assert.equal(poses.at(-1),0);assert.ok(cleared>=4);
});
