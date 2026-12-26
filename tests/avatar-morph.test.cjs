const test=require("node:test");
const assert=require("node:assert/strict");
const glb=require("../app/avatar-glb.js"),fixture=require("../app/avatar-fixture.js"),morph=require("../app/avatar-morph-fixture.js"),clock=require("../app/avatar-morph.js");
test("narrow two-morph neutral fixture deforms real geometry and preserves static baseline",()=>{
 const d=glb.geometry(morph.bytes(),true);
 assert.equal(d.triangles,880);assert.deepEqual(d.mesh,glb.geometry(fixture.bytes()).mesh);
 assert.deepEqual(d.pose(0,0),d.mesh);assert.notDeepEqual(d.pose(1,0),d.mesh);
 assert.notDeepEqual(d.pose(0,1),d.mesh);assert.notDeepEqual(d.pose(1,1),d.pose(1,0));
 for(const weights of [[-1,0],[0,2],[NaN,0]])assert.throws(()=>d.pose(...weights));
 assert.throws(()=>glb.geometry(morph.bytes()));
});
test("silent bounded 4-second audio is exact and synthetic viseme track is deterministic",()=>{
 const bytes=clock.silentWav(),view=new DataView(bytes.buffer);
 assert.equal(bytes.length,64044);assert.equal(view.getUint32(24,true),8000);assert.ok(bytes.slice(44).every(v=>v===0));
 assert.equal(clock.sample(.7).viseme,"A");assert.equal(clock.sample(1.3).viseme,"MBP");
 assert.equal(clock.sample(1.9).viseme,"O");assert.equal(clock.sample(3).viseme,"E");
 assert.deepEqual(clock.sample(4).pose,[0,0]);assert.deepEqual(clock.sample(NaN).pose,[0,0]);
});
test("local audio clock requires actual playing, follows currentTime, removes listeners and disposes URL",async()=>{
 const events=new Map(),frames=new Map(),poses=[],revoked=[];let active=true,seq=0;
 const audio={paused:true,ended:false,currentTime:0,duration:4,addEventListener(n,f){events.set(n,f)},removeEventListener(n){events.delete(n)},async play(){this.paused=false},pause(){this.paused=true},removeAttribute(){delete this.src}};
 const c=new clock.MorphClock({audio,urls:{createObjectURL:()=>"blob:test",revokeObjectURL:u=>revoked.push(u)},raf:f=>{frames.set(++seq,f);return seq},caf:n=>frames.delete(n),active:()=>active,reduced:()=>false,onPose:s=>poses.push(s),onStatus:()=>{}});
 assert.equal(await c.start(),true);assert.equal(frames.size,0);
 events.get("playing")();assert.equal(frames.size,1);
 audio.currentTime=.8;const [k,f]=frames.entries().next().value;frames.delete(k);f(100);
 assert.equal(poses[0].viseme,"A");assert.ok(poses[0].pose[1]>.8);
 active=false;const [k2,f2]=frames.entries().next().value;frames.delete(k2);f2(150);
 assert.equal(c.running,false);assert.equal(events.size,0);assert.equal(frames.size,0);assert.deepEqual(revoked,["blob:test"]);assert.deepEqual(poses.at(-1).pose,[0,0]);
 assert.equal(await c.start(),false);
});
test("startup timeout cleans pending local play promise and prevents old frames after reset",async()=>{
 let release,tick,cleared=0,revoked=0;const audio={paused:false,addEventListener(){},removeEventListener(){},play(){return new Promise(r=>release=r)},pause(){this.paused=true},removeAttribute(){delete this.src}};
 const c=new clock.MorphClock({audio,urls:{createObjectURL:()=>"blob:test",revokeObjectURL:()=>revoked++},raf:()=>1,caf:()=>{},active:()=>true,reduced:()=>false,onPose:()=>{},onStatus:()=>{},setTimer:f=>{tick=f;return 7},clearTimer:n=>{assert.equal(n,7);cleared++}});
 const pending=c.start();assert.equal(c.running,true);tick();assert.equal(c.running,false);release();assert.equal(await pending,false);assert.equal(cleared,1);assert.equal(revoked,1);
});
