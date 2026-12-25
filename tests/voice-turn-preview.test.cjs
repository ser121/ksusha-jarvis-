const test=require("node:test");
const assert=require("node:assert/strict");
const pcm=require("../app/voice-pcm.js"),turn=require("../app/voice-turn-preview.js");
async function wav(levels,tail=0){
  const values=Float32Array.from({length:levels.length*320+tail},(_,i)=>(levels[Math.floor(i/320)]||0)/32768);
  return pcm.encodeWav({sampleRate:16000,length:values.length,numberOfChannels:1,getChannelData:()=>values});
}
async function inspect(levels,tail=0){return turn.analyzeWav(await (await wav(levels,tail)).arrayBuffer());}
test("fixed threshold matches PCM prototype, clipping uncertain, exact complete energy candidate",async()=>{
 const x=await inspect([...Array(5).fill(0),...Array(3).fill(800),...Array(2).fill(400),...Array(3).fill(800),...Array(10).fill(0),32767],17);
 assert.equal(x.frames,24);assert.equal(x.ignoredSamples,17);
 assert.deepEqual(x.counts,{quiet:15,active:6,uncertain:3});
 assert.deepEqual(x.candidate,{from:100,to:260});assert.equal(x.bins.length,1);
 assert.equal(x.runs[1].label,"active");assert.equal(x.runs[1].from,100);assert.equal(x.runs[1].to,160);
 assert.equal((await inspect([800,800,800,0,0,0])).candidate,null);
 assert.equal((await inspect([0,0,0])).candidate,null);
});
test("threshold endpoints exactly match Python integer squares, reject malformed or incomplete PCM",async()=>{
 const frame=new DataView(new ArrayBuffer(640));
 for(const [v,want] of [[200,"quiet"],[201,"uncertain"],[599,"uncertain"],[600,"active"],[32760,"uncertain"],[-32768,"uncertain"]]){
   for(let i=0;i<320;i++)frame.setInt16(i*2,v,true);
   assert.equal(turn.classify(frame,0),want);
 }
 assert.throws(()=>turn.classify(frame,1));assert.throws(()=>turn.analyzeWav(new ArrayBuffer(46)));
 const bytes=await(await wav([0])).arrayBuffer();new DataView(bytes).setUint32(24,44100,true);assert.throws(()=>turn.analyzeWav(bytes));
 await assert.rejects(inspect([],1));
});
test("bounded 30 seconds; exact aggregate counts, capped runs and bins, no PCM retained in result",async()=>{
 const levels=Array.from({length:1500},(_,i)=>i%2?(i%4===1?800:400):0);
 const x=await inspect(levels);assert.equal(x.frames,1500);assert.equal(x.runCount,1500);assert.equal(x.runs.length,24);assert.equal(x.bins.length,60);
 assert.deepEqual(x.counts,{quiet:750,active:375,uncertain:375});
 assert.deepEqual(Object.keys(x).sort(),["bins","candidate","counts","frames","ignoredSamples","runCount","runs"]);
});
class El{constructor(){this.handlers={};this.children=[];this.dataset={};this.textContent="";this.disabled=false;this.hidden=true;}addEventListener(k,f){this.handlers[k]=f;}replaceChildren(...nodes){this.children=nodes;}append(...nodes){this.children.push(...nodes);}setAttribute(k,v){this[k]=v;}}
test("explicit inspection, stale recording cancellation, stop playback separate from analysis",async()=>{
 const els=new Map(),calls=[];let release,stopped=0,active=true,gen=1,tick,cleared=0;
 const get=id=>{if(!els.has(id))els.set(id,new El());return els.get(id);},clip=await wav([0,800,800,800,...Array(10).fill(0)]);
 const panel=new turn.TurnPreview({get,element:()=>new El(),current:()=>({blob:clip,generation:gen}),valid:s=>s.generation===gen,active:()=>active,convert:(_b,s)=>{calls.push(s);return new Promise(r=>release=r)},stopPlayback:()=>stopped++,setTimer:f=>{tick=f;return 1},clearTimer:()=>cleared++});
 assert.equal(calls.length,0);const first=panel.inspect();assert.equal(calls.length,1);assert.equal(panel.busy,true);
 panel.reset();assert.equal(calls[0].aborted,true);release(clip);await first;assert.equal(get("voiceTurnResult").hidden,true);
 const next=panel.inspect();release(clip);await next;assert.equal(get("voiceTurnResult").hidden,false);
 assert.equal(stopped,0);get("voiceTurnStopPlayback").handlers.click();assert.equal(stopped,1);
 assert.match(get("voiceTurnCandidate").textContent,/Проверка личности/);assert.equal(panel.busy,false);
 const third=panel.inspect();tick();assert.equal(calls[2].aborted,true);release(clip);await third;assert.equal(get("voiceTurnResult").hidden,true);assert.equal(cleared,3);
 active=false;gen++;panel.reset();assert.equal(get("voiceTurnTimeline").children.length,0);assert.equal(get("voiceTurnPanel").hidden,true);
});
