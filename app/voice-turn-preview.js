/* Explicit, local analysis of an already recorded mono PCM clip.
   Same uncalibrated thresholds as voice/turn_activity.py, no verifier, VAD or STT. */
(function(root){"use strict";
const FRAME=320,FRAME_MS=20,MAX_FRAMES=1500,MAX_WAV=960044,MAX_RUNS=24,BIN_FRAMES=25;
const LABELS={active:"Повышенная амплитуда",quiet:"Низкая амплитуда",uncertain:"Неопределённая амплитуда"};
function classify(view,offset){
  if(!(view instanceof DataView)||!Number.isInteger(offset)||offset<0||offset+FRAME*2>view.byteLength)throw Error("Invalid PCM frame");
  let squares=0,clipped=0;
  for(let i=0;i<FRAME;i++){const value=view.getInt16(offset+i*2,true);squares+=value*value;if(Math.abs(value)>=32760)clipped++;}
  if(clipped*10>=FRAME)return "uncertain";
  if(squares<=200**2*FRAME)return "quiet";
  if(squares>=600**2*FRAME)return "active";
  return "uncertain";
}
function analyzeWav(bytes){
  if(!(bytes instanceof ArrayBuffer)||bytes.byteLength<46||bytes.byteLength>MAX_WAV||bytes.byteLength%2)throw Error("Invalid local WAV");
  const v=new DataView(bytes),ascii=(at,text)=>[...text].every((c,i)=>v.getUint8(at+i)===c.charCodeAt(0));
  if(!ascii(0,"RIFF")||v.getUint32(4,true)!==bytes.byteLength-8||!ascii(8,"WAVE")||!ascii(12,"fmt ")||
    v.getUint32(16,true)!==16||v.getUint16(20,true)!==1||v.getUint16(22,true)!==1||v.getUint32(24,true)!==16000||
    v.getUint32(28,true)!==32000||v.getUint16(32,true)!==2||v.getUint16(34,true)!==16||!ascii(36,"data")||
    v.getUint32(40,true)!==bytes.byteLength-44)throw Error("Invalid local WAV format");
  const samples=(bytes.byteLength-44)/2,frames=Math.floor(samples/FRAME);
  if(!frames||frames>MAX_FRAMES)throw Error("Insufficient bounded PCM frames");
  const counts={quiet:0,active:0,uncertain:0},bins=[],runs=[];
  let runCount=0,last=null,above=0,below=0,start=null,lastActive=null,candidate=null;
  for(let i=0;i<frames;i++){
    const label=classify(v,44+i*FRAME*2);counts[label]++;
    if(label!==last){runCount++;if(runs.length<MAX_RUNS)runs.push({label,from:i*FRAME_MS,to:(i+1)*FRAME_MS});last=label;}
    else if(runCount<=MAX_RUNS)runs.at(-1).to=(i+1)*FRAME_MS;
    if(i%BIN_FRAMES===0)bins.push({quiet:0,active:0,uncertain:0});
    bins.at(-1)[label]++;
    // Only the first completed energy candidate, same start/quiet tail as server's pure prototype.
    if(candidate===null){
      if(start===null){above=label==="active"?above+1:0;if(above===3){start=i-2;lastActive=i;}}
      else {if(label==="active")lastActive=i;below=label==="quiet"?below+1:0;if(below===10)candidate={from:start*FRAME_MS,to:(lastActive+1)*FRAME_MS};}
    }
  }
  return {frames,counts,bins,runs,runCount,ignoredSamples:samples%FRAME,candidate};
}
class TurnPreview{
  constructor({get,element,current,valid,active,convert,stopPlayback,onBusy=()=>{},setTimer=root.setTimeout.bind(root),clearTimer=root.clearTimeout.bind(root)}){
    Object.assign(this,{get,element,current,valid,active,convert,stopPlayback,onBusy,setTimer,clearTimer});this.controller=null;this.timeout=null;
    get("voiceTurnInspect").addEventListener("click",()=>void this.inspect());
    get("voiceTurnClose").addEventListener("click",()=>this.reset());
    get("voiceTurnStopPlayback").addEventListener("click",()=>{
      if(this.active()&&!get("voiceTurnPanel").hidden){this.stopPlayback();get("voiceTurnPlaybackStatus").textContent="Локальное воспроизведение остановлено. Эта команда не отправляет данные.";}
    });
  }
  get busy(){return this.controller!==null;}
  refresh(){this.get("voiceTurnInspect").disabled=!(this.active()&&this.current()&&!this.busy);}
  clearResult(){this.get("voiceTurnSummary").textContent="";this.get("voiceTurnTimeline").replaceChildren();this.get("voiceTurnRuns").replaceChildren();this.get("voiceTurnCandidate").textContent="";this.get("voiceTurnResult").hidden=true;}
  reset(){
    this.controller?.abort();this.controller=null;if(this.timeout!==null)this.clearTimer(this.timeout);this.timeout=null;
    this.clearResult();this.get("voiceTurnPanel").hidden=true;this.get("voiceTurnInspect").setAttribute("aria-expanded","false");this.get("voiceTurnStatus").textContent="";this.get("voiceTurnPlaybackStatus").textContent="";
    this.refresh();this.onBusy();
  }
  done(){if(this.timeout!==null)this.clearTimer(this.timeout);this.timeout=null;this.controller=null;this.refresh();this.onBusy();}
  async inspect(){
    if(!this.active()||this.busy)return;const snap=this.current();if(!snap)return;
    this.clearResult();this.get("voiceTurnPanel").hidden=false;this.get("voiceTurnInspect").setAttribute("aria-expanded","true");this.get("voiceTurnPlaybackStatus").textContent="";
    const c=new AbortController();this.controller=c;const valid=()=>this.controller===c&&!c.signal.aborted&&this.active()&&this.valid(snap);
    this.refresh();this.onBusy();this.get("voiceTurnStatus").textContent="Преобразую готовую запись локально…";
    this.timeout=this.setTimer(()=>{if(this.controller!==c)return;if(!valid()){this.reset();return;}c.abort();this.done();this.get("voiceTurnStatus").textContent="Локальный предел времени. Ничего не отправлено.";},12000);
    try{
      const wav=await this.convert(snap.blob,c.signal);if(!valid())return;
      if(wav?.type!=="audio/wav"||!Number.isInteger(wav.size)||wav.size>MAX_WAV||wav.size<46)throw Error("Invalid local WAV");
      const bytes=await wav.arrayBuffer();if(!valid())return;
      if(bytes.byteLength!==wav.size)throw Error("Invalid local WAV size");
      const result=analyzeWav(bytes);if(!valid())return;
      this.render(result);this.done();this.get("voiceTurnStatus").textContent="Готово на устройстве. Идентификация говорящего не выполнялась.";
    }catch(_){if(valid()){this.clearResult();this.done();this.get("voiceTurnStatus").textContent="Не удалось проверить эту запись локально. Ничего не отправлено.";}}
    finally{if(this.controller===c&&!valid())this.reset();}
  }
  render(result){
    const sec=ms=>(ms/1000).toFixed(2)+" с",fmt=n=>sec(n*FRAME_MS),counts=result.counts;
    this.get("voiceTurnSummary").textContent="Полных кадров: "+result.frames+" ("+fmt(result.frames)+"). Повышенная: "+fmt(counts.active)+" · низкая: "+fmt(counts.quiet)+" · неопределённая: "+fmt(counts.uncertain)+"."+
      (result.ignoredSamples?" Неполный хвост ("+(result.ignoredSamples/16).toFixed(1)+" мс) не классифицирован.":"");
    const timeline=this.get("voiceTurnTimeline");
    for(const bin of result.bins){
      const cell=this.element("span");cell.className="voice-turn-bin";
      const nonzero=Object.keys(bin).filter(key=>bin[key]>0);
      cell.dataset.level=nonzero.length===1?nonzero[0]:"uncertain";
      const label="Повышенная "+fmt(bin.active)+", низкая "+fmt(bin.quiet)+", неопределённая "+fmt(bin.uncertain);cell.setAttribute("aria-label",label);
      cell.title=label;timeline.append(cell);
    }
    const runs=this.get("voiceTurnRuns");
    for(const item of result.runs){const row=this.element("p");row.textContent=sec(item.from)+" – "+sec(item.to)+" · "+LABELS[item.label];runs.append(row);}
    if(result.runCount>result.runs.length){const p=this.element("p");p.textContent="Показаны первые "+result.runs.length+" из "+result.runCount+" участков.";runs.append(p);}
    this.get("voiceTurnCandidate").textContent=result.candidate?
      "Первый завершённый кандидат амплитуды: "+sec(result.candidate.from)+" – "+sec(result.candidate.to)+". Проверка личности, числа голосов и разрешения передачи отсутствует.":
      "Завершённый кандидат по тестовым порогам не найден. Это не оценка наличия речи или личности.";
    this.get("voiceTurnResult").hidden=false;
  }
}
const api={classify,analyzeWav,TurnPreview,FRAME,FRAME_MS,MAX_FRAMES,MAX_RUNS,BIN_FRAMES};if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.K01VoiceTurnPreview=api;})(globalThis);
