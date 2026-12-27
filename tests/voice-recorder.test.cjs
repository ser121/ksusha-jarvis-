const test = require("node:test");
const assert = require("node:assert/strict");
const {LocalVoiceRecorder, MAX_SECONDS, MAX_BYTES} = require("../app/voice-recorder.js");

function fixture({permission} = {}) {
  let requested = 0, stopped = 0, revoked = [], states = [], timer;
  const stream = {getTracks: () => [{stop: () => stopped++}]};
  let active;
  class FakeRecorder {
    constructor() { active = this; this.state = "inactive"; this.mimeType = "audio/webm"; }
    start() { this.state = "recording"; }
    stop() { this.state = "inactive"; this.onstop?.(); }
    chunk(size) { this.ondataavailable?.({data: new Blob([new Uint8Array(size)])}); }
  }
  const recorder = new LocalVoiceRecorder({
    mediaDevices: {getUserMedia: opts => {requested++; assert.deepEqual(opts, {audio:true, video:false}); return permission ? permission(stream) : Promise.resolve(stream);}},
    Recorder: FakeRecorder,
    urls: {createObjectURL: () => "blob:local-fixture", revokeObjectURL: url => revoked.push(url)},
    onState: state => states.push(state),
    setTimer: (fn, delay) => {timer = {fn, delay}; return 1;},
    clearTimer: () => {},
  });
  return {recorder, get active(){return active;}, get requested(){return requested;}, get stopped(){return stopped;}, get timer(){return timer;}, revoked, states, stream};
}

test("no microphone request until explicit start; stop and reset discard local recording", async () => {
  const f = fixture();
  assert.equal(f.requested, 0);
  await f.recorder.start();
  assert.equal(f.requested, 1);
  assert.equal(f.recorder.state, "recording");
  f.active.chunk(12);
  f.recorder.stop();
  assert.equal(f.recorder.state, "ready");
  assert.equal(f.states.at(-1).url, "blob:local-fixture");
  assert.ok(f.stopped > 0);
  assert.equal(f.recorder.blob.size,12);
  f.recorder.reset();
  assert.equal(f.recorder.blob,null);
  assert.deepEqual(f.revoked, ["blob:local-fixture"]);
  assert.equal(f.recorder.state, "idle");
});

test("cancel while permission is pending releases newly returned stream", async () => {
  let resolve;
  const f = fixture({permission: stream => new Promise(r => {resolve = () => r(stream);})});
  const pending = f.recorder.start();
  assert.equal(f.recorder.state, "permission");
  f.recorder.reset();
  resolve();
  await pending;
  assert.ok(f.stopped > 0);
  assert.equal(f.recorder.state, "idle");
  assert.equal(f.active, undefined);
});

test("automatic bounded duration stops recording", async () => {
  const f = fixture();
  await f.recorder.start();
  f.active.chunk(4);
  assert.equal(f.timer.delay, MAX_SECONDS * 1000);
  f.timer.fn();
  assert.equal(f.recorder.state, "ready");
});

test("oversized recording is discarded, never creates a preview", async () => {
  const f = fixture();
  await f.recorder.start();
  f.active.chunk(MAX_BYTES + 1);
  assert.equal(f.recorder.state, "error");
  assert.equal(f.states.at(-1).reason, "size-limit");
  assert.equal(f.recorder.url, null);
  assert.ok(f.stopped > 0);
});

test("denied or unsupported microphone never starts recording", async () => {
  const f = fixture({permission: () => Promise.reject(new Error("denied"))});
  await f.recorder.start();
  assert.equal(f.recorder.state, "error");
  const unavailable = new LocalVoiceRecorder({mediaDevices:null, Recorder:null, urls:{}});
  await unavailable.start();
  assert.equal(unavailable.state, "unavailable");
});

test("default browser timers keep their Window receiver through start, stop and reset", async () => {
  const vm=require("node:vm"), fs=require("node:fs"), path=require("node:path");
  const context=vm.createContext({Blob});
  vm.runInContext(`
    let scheduled=0,cleared=0,stopped=0,revoked=0,current;
    globalThis.setTimeout=function(callback, delay) {
      "use strict";
      if(this!==globalThis) throw new TypeError("Illegal invocation");
      if(delay!==30000) throw new Error("invalid duration");
      scheduled++;return scheduled;
    };
    globalThis.clearTimeout=function(handle) {
      "use strict";
      if(this!==globalThis) throw new TypeError("Illegal invocation");
      cleared++;
    };
    class FixtureRecorder {
      constructor(){current=this;this.state="inactive";this.mimeType="audio/webm";}
      start(){this.state="recording";}
      stop(){this.state="inactive";this.onstop?.();}
    }
  `,context);
  vm.runInContext(fs.readFileSync(path.join(__dirname,"../app/voice-recorder.js"),"utf8"),context);
  const result=await vm.runInContext(`(async()=>{
    const r=new K01VoiceRecorder.LocalVoiceRecorder({
      mediaDevices:{getUserMedia:async()=>({getTracks:()=>[{stop:()=>stopped++}]})},
      Recorder:FixtureRecorder,
      urls:{createObjectURL:()=>"blob:fixture",revokeObjectURL:()=>revoked++}
    });
    await r.start();
    if(r.state!=="recording")throw new Error("recording did not start");
    current.ondataavailable({data:new Blob(["synthetic"])});
    r.stop();
    if(r.state!=="ready"||!r.blob)throw new Error("preview unavailable");
    r.reset();
    await r.start();
    r.reset();
    return {scheduled,cleared,stopped,revoked,state:r.state,blob:r.blob};
  })()`,context);
  assert.equal(result.scheduled,2);
  assert.equal(result.cleared,2);
  assert.equal(result.stopped,2);
  assert.equal(result.revoked,1);
  assert.equal(result.state,"idle");
  assert.equal(result.blob,null);
});
