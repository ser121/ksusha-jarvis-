/* Local-only microphone capture. No network, uploads, transcription, or
   automatic permission request. The caller must invoke start on a user click. */
(function (root) {
  "use strict";
  const MAX_SECONDS = 30;
  const MAX_BYTES = 5 * 1024 * 1024;

  class LocalVoiceRecorder {
    constructor({mediaDevices, Recorder, urls, onState = () => {},
      // Native Window timers reject an unrelated receiver in Chromium.
      setTimer = (callback, delay) => root.setTimeout(callback, delay),
      clearTimer = handle => root.clearTimeout(handle)}) {
      this.mediaDevices = mediaDevices;
      this.Recorder = Recorder;
      this.urls = urls;
      this.onState = onState;
      this.setTimer = setTimer;
      this.clearTimer = clearTimer;
      this.generation = 0;
      this.state = "idle";
      this.stream = null;
      this.recorder = null;
      this.timer = null;
      this.url = null;
      this.blob = null;
      this.chunks = [];
      this.bytes = 0;
    }
    get available() {
      return !!(this.mediaDevices && typeof this.mediaDevices.getUserMedia === "function" && this.Recorder);
    }
    _emit(state, extra = {}) {
      this.state = state;
      this.onState({state, ...extra});
    }
    _release(stream = this.stream) {
      if (stream) for (const track of stream.getTracks()) track.stop();
      if (stream === this.stream) this.stream = null;
    }
    _clearTimer() {
      if (this.timer !== null) this.clearTimer(this.timer);
      this.timer = null;
    }
    reset() {
      ++this.generation;
      this._clearTimer();
      const recorder = this.recorder;
      this.recorder = null;
      if (recorder && recorder.state !== "inactive") {
        try { recorder.stop(); } catch (_) {}
      }
      this._release();
      if (this.url) this.urls.revokeObjectURL(this.url);
      this.url = null;
      this.blob = null;
      this.chunks = [];
      this.bytes = 0;
      this._emit("idle");
    }
    async start() {
      if (!this.available) { this._emit("unavailable"); return; }
      if (["permission", "recording", "stopping"].includes(this.state)) return;
      this.reset();
      const generation = this.generation;
      this._emit("permission");
      try {
        const stream = await this.mediaDevices.getUserMedia({audio: true, video: false});
        if (generation !== this.generation) { this._release(stream); return; }
        this.stream = stream;
        const recorder = new this.Recorder(stream);
        this.recorder = recorder;
        recorder.ondataavailable = event => {
          if (generation !== this.generation || !event.data || !event.data.size) return;
          if (this.bytes + event.data.size > MAX_BYTES) {
            this.reset();
            this._emit("error", {reason: "size-limit"});
            return;
          }
          this.chunks.push(event.data);
          this.bytes += event.data.size;
        };
        recorder.onerror = () => {
          if (generation !== this.generation) return;
          this.reset();
          this._emit("error", {reason: "recording-failed"});
        };
        recorder.onstop = () => {
          if (generation !== this.generation) return;
          this._clearTimer();
          this._release();
          this.recorder = null;
          if (!this.bytes) { this._emit("idle"); return; }
          const blob = new Blob(this.chunks, {type: recorder.mimeType || this.chunks[0].type});
          this.chunks = [];
          this.bytes = 0;
          this.blob = blob;
          this.url = this.urls.createObjectURL(blob);
          this._emit("ready", {url: this.url, bytes: blob.size, type: blob.type});
        };
        recorder.start(250);
        this._emit("recording");
        this.timer = this.setTimer(() => this.stop(), MAX_SECONDS * 1000);
      } catch (_) {
        if (generation !== this.generation) return;
        this.reset();
        this._emit("error", {reason: "permission-or-device"});
      }
    }
    stop() {
      if (this.state !== "recording" || !this.recorder) return;
      this._clearTimer();
      this._emit("stopping");
      try { this.recorder.stop(); }
      catch (_) { this.reset(); this._emit("error", {reason: "recording-failed"}); }
      this._release();
    }
  }

  const moduleApi = {LocalVoiceRecorder, MAX_SECONDS, MAX_BYTES};
  if (typeof module !== "undefined" && module.exports) module.exports = moduleApi;
  else root.K01VoiceRecorder = moduleApi;
})(globalThis);
