/* Local-only conversion of a browser recording to canonical PCM WAV.
   No network, no fallback to sending the original container. */
(function (root) {
  "use strict";
  const SAMPLE_RATE = 16000, MAX_FRAMES = SAMPLE_RATE * 30;
  const MAX_WAV_BYTES = 44 + MAX_FRAMES * 2, MAX_INPUT_BYTES = 5 * 1024 * 1024;
  function encodeWav(buffer) {
    if (!buffer || buffer.sampleRate !== SAMPLE_RATE ||
        !Number.isInteger(buffer.length) || buffer.length < 1 || buffer.length > MAX_FRAMES ||
        ![1, 2].includes(buffer.numberOfChannels)) throw new Error("Unsupported decoded audio");
    const channels = Array.from({length:buffer.numberOfChannels}, (_, i) => buffer.getChannelData(i));
    if (channels.some(c => c.length !== buffer.length)) throw new Error("Invalid channel length");
    const bytes = new ArrayBuffer(44 + buffer.length * 2), view = new DataView(bytes);
    const ascii = (offset, value) => [...value].forEach((ch,i) => view.setUint8(offset+i,ch.charCodeAt(0)));
    ascii(0,"RIFF"); view.setUint32(4,bytes.byteLength-8,true);
    ascii(8,"WAVE"); ascii(12,"fmt "); view.setUint32(16,16,true);
    view.setUint16(20,1,true); view.setUint16(22,1,true);
    view.setUint32(24,SAMPLE_RATE,true); view.setUint32(28,SAMPLE_RATE*2,true);
    view.setUint16(32,2,true); view.setUint16(34,16,true);
    ascii(36,"data"); view.setUint32(40,buffer.length*2,true);
    for (let i=0;i<buffer.length;i++) {
      if (channels.some(c => !Number.isFinite(c[i]))) throw new Error("Invalid audio sample");
      const sample = Math.max(-1,Math.min(1,channels.reduce((sum,c)=>sum+c[i],0)/channels.length));
      view.setInt16(44+i*2,Math.round(sample*(sample<0?32768:32767)),true);
    }
    return new Blob([bytes],{type:"audio/wav"});
  }
  async function convertRecording(blob, OfflineContext, signal) {
    const current = () => {if (signal?.aborted) throw new Error("Cancelled");};
    current();
    if (!blob || !Number.isInteger(blob.size) || blob.size < 1 || blob.size > MAX_INPUT_BYTES ||
        typeof OfflineContext !== "function") throw new Error("Local audio conversion unavailable");
    const bytes = await blob.arrayBuffer();
    current();
    if (bytes.byteLength !== blob.size) throw new Error("Invalid recording size");
    const context = new OfflineContext(1,1,SAMPLE_RATE);
    if (context.sampleRate !== SAMPLE_RATE || typeof context.decodeAudioData !== "function")
      throw new Error("Unsupported local decoder");
    const decoded = await context.decodeAudioData(bytes);
    current();
    return encodeWav(decoded);
  }
  const api = {encodeWav,convertRecording,SAMPLE_RATE,MAX_WAV_BYTES};
  if (typeof module !== "undefined" && module.exports) module.exports=api;
  else root.K01VoicePCM=api;
})(globalThis);
