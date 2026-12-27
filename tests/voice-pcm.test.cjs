const test = require("node:test");
const assert = require("node:assert/strict");
const {encodeWav,convertRecording,MAX_WAV_BYTES} = require("../app/voice-pcm.js");
function buffer(channels,rate=16000,length=channels[0].length) {
  return {sampleRate:rate,length,numberOfChannels:channels.length,getChannelData:i=>channels[i]};
}
test("canonical mono PCM WAV: exact lengths, little endian, signed samples and stereo downmix",async()=>{
  const wav=encodeWav(buffer([[-1,1,0.5],[-1,1,-0.5]]));
  assert.equal(wav.type,"audio/wav");
  const raw=Buffer.from(await wav.arrayBuffer());
  assert.equal(raw.length,50); assert.equal(raw.toString("ascii",0,4),"RIFF");
  assert.equal(raw.readUInt32LE(4),42); assert.equal(raw.toString("ascii",8,16),"WAVEfmt ");
  assert.equal(raw.readUInt32LE(16),16); assert.equal(raw.readUInt16LE(20),1);
  assert.equal(raw.readUInt16LE(22),1); assert.equal(raw.readUInt32LE(24),16000);
  assert.equal(raw.readUInt32LE(28),32000); assert.equal(raw.readUInt16LE(32),2);
  assert.equal(raw.readUInt16LE(34),16); assert.equal(raw.toString("ascii",36,40),"data");
  assert.equal(raw.readUInt32LE(40),6); assert.deepEqual([44,46,48].map(i=>raw.readInt16LE(i)),[-32768,32767,0]);
  assert.equal(encodeWav(buffer([new Float32Array(480000)])).size,MAX_WAV_BYTES);
});
test("reject wrong sample rate, long/empty/nonfinite and unsupported channels",()=>{
  for(const b of [buffer([[0]],48000),buffer([[]]),buffer([[0]],16000,480001),
    buffer([[NaN]]),buffer([[Infinity]]),buffer([[0],[0],[0]]),buffer([[0],[0,1]])])
    assert.throws(()=>encodeWav(b));
});
test("local decoder uses 16kHz context and never falls back to original container",async()=>{
  const blob=new Blob(["synthetic-container"],{type:"audio/mp4"});
  class Context {
    constructor(channels,frames,rate){assert.deepEqual([channels,frames,rate],[1,1,16000]);this.sampleRate=rate;}
    async decodeAudioData(bytes){assert.equal(bytes.byteLength,blob.size);return buffer([[0]]);}
  }
  assert.equal((await convertRecording(blob,Context)).size,46);
  await assert.rejects(convertRecording(blob,null));
  await assert.rejects(convertRecording(new Blob([new Uint8Array(5*1024*1024+1)]),Context));
  class Bad extends Context{async decodeAudioData(){throw new Error("unsupported");}}
  await assert.rejects(convertRecording(blob,Bad));
  const ctl=new AbortController();
  class Late extends Context{async decodeAudioData(){ctl.abort();return buffer([[0]]);}}
  await assert.rejects(convertRecording(blob,Late,ctl.signal));
});
