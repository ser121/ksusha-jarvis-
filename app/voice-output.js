/* Bounded same-origin speech response; no playback, no network on its own. */
(function(root) {
  "use strict";
  const MAX_AUDIO_BYTES = 2 * 1024 * 1024;
  async function readMp3(response, signal) {
    const current = () => {if (signal?.aborted) throw new Error("Cancelled");};
    const reject = () => {
      try { void response.body?.cancel().catch(()=>{}); } catch (_) {}
      throw new Error("Invalid speech response");
    };
    if (signal?.aborted || !response.ok ||
        response.headers.get("content-type")?.split(";",1)[0].trim().toLowerCase() !== "audio/mpeg")
      return reject();
    const length = response.headers.get("content-length");
    if (length !== null && (!/^\d+$/.test(length) || Number(length) < 10 || Number(length) > MAX_AUDIO_BYTES))
      return reject();
    if (!response.body || typeof response.body.getReader !== "function") return reject();
    const reader = response.body.getReader();
    const chunks = [], prefix = new Uint8Array(10);
    let total = 0, complete = false;
    try {
      while (true) {
        current();
        const {done,value} = await reader.read();
        current();
        if (done) break;
        if (!(value instanceof Uint8Array) || total+value.byteLength > MAX_AUDIO_BYTES)
          throw new Error("Invalid speech size");
        if (total < prefix.length) prefix.set(value.subarray(0,prefix.length-total),total);
        total += value.byteLength; chunks.push(value);
      }
      if (total < 10 || (length !== null && total !== Number(length)) ||
          !((prefix[0]===73 && prefix[1]===68 && prefix[2]===51) ||
          (prefix[0]===255 && (prefix[1]&224)===224))) throw new Error("Invalid MP3");
      complete = true;
      return new Blob(chunks,{type:"audio/mpeg"});
    } finally {
      if (!complete) {try { await reader.cancel(); } catch (_) {}}
      reader.releaseLock();
    }
  }
  const api={readMp3,MAX_AUDIO_BYTES};
  if(typeof module!=="undefined" && module.exports) module.exports=api;
  else root.K01VoiceOutput=api;
})(globalThis);
