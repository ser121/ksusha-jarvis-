/* Explicit device-reported local Russian Web Speech; no app requests or fallback. */
(function(root){"use strict";
const MAX_CHARS=500,MAX_VOICES=256,MAX_MS=45000;
const validText=text=>typeof text==="string"&&!!text.trim()&&[...text.trim()].length<=MAX_CHARS&&!/[\uD800-\uDFFF]/u.test(text);
function key(voice){
  if(!voice||voice.localService!==true||typeof voice.lang!=="string"||!/^ru(?:-RU)?$/i.test(voice.lang)||
    typeof voice.name!=="string"||!voice.name.trim()||voice.name.length>150||/[\u0000-\u001f\u007f]/.test(voice.name)||
    typeof voice.voiceURI!=="string"||!voice.voiceURI||voice.voiceURI.length>300)return null;
  return JSON.stringify([voice.voiceURI,voice.name,voice.lang.toLowerCase()]);
}
function localVoices(synthesis){
  try{
    const voices=synthesis.getVoices();if(!Array.isArray(voices)||voices.length>MAX_VOICES)return [];
    const rows=[],counts=new Map();
    for(const voice of voices){const id=key(voice);if(id){counts.set(id,(counts.get(id)||0)+1);rows.push({id,voice});}}
    return rows.filter(row=>counts.get(row.id)===1);
  }catch(_){return [];}
}
class LocalSpeech{
  constructor({synthesis,Utterance,active,onStatus,onChange=()=>{},schedule=(fn,ms)=>setTimeout(fn,ms),unschedule=id=>clearTimeout(id)}){
    Object.assign(this,{synthesis,Utterance,active,onStatus,onChange,schedule,unschedule});this.rows=[];this.selected=null;this.current=null;this.stopUnconfirmed=false;
  }
  get available(){return typeof this.Utterance==="function"&&typeof this.synthesis?.getVoices==="function"&&typeof this.synthesis?.speak==="function"&&typeof this.synthesis?.cancel==="function";}
  inspect(){
    if(!this.active()||this.current||this.stopUnconfirmed)return [];
    this.selected=null;this.rows=this.available?localVoices(this.synthesis):[];
    this.onStatus(!this.available?"Локальное озвучивание не поддерживается браузером.":!this.rows.length?"Браузер не сообщил о локальном русском голосе. Удалённый голос не используется.":"Выбери локальный русский голос, указанный браузером.");
    this.onChange();return this.rows.map(({voice})=>({name:voice.name,lang:voice.lang}));
  }
  choose(index){this.selected=this.active()&&!this.current&&!this.stopUnconfirmed&&Number.isInteger(index)?this.rows[index]?.id??null:null;this.onChange();}
  canSpeak(text){return this.available&&this.active()&&!this.current&&!this.stopUnconfirmed&&!!this.selected&&validText(text);}
  speak(text){
    if(!this.canSpeak(text))return false;
    const row=localVoices(this.synthesis).find(candidate=>candidate.id===this.selected);
    if(!row){this.selected=null;this.onStatus("Выбранный локальный голос больше не доступен. Проверь голоса снова.");this.onChange();return false;}
    if(this.synthesis.speaking||this.synthesis.pending){this.onStatus("Браузер занят другим озвучиванием. Автоматического повтора нет.");return false;}
    let utterance;
    try{utterance=new this.Utterance(text.trim());utterance.voice=row.voice;utterance.lang=row.voice.lang;
      if(utterance.voice!==row.voice||key(utterance.voice)!==row.id)throw Error("Voice selection rejected");
    }catch(_){this.onStatus("Браузер не принял выбранный локальный голос. Запасной голос не используется.");return false;}
    const run={utterance,timer:null,started:false};this.current=run;
    const valid=()=>this.current===run&&this.active();
    utterance.onstart=()=>{if(valid()){run.started=true;this.onStatus("Браузер сообщил о начале локального озвучивания.");this.onChange();}};
    utterance.onend=()=>{if(valid())this.finish(run,"Браузер сообщил о завершении озвучивания.");};
    utterance.onerror=()=>{if(valid())this.finish(run,"Озвучивание не завершилось. Автоматического повтора нет.",true);};
    this.onStatus("Запуск выбранного локального голоса…");this.onChange();
    try{
      run.timer=this.schedule(()=>{if(this.current===run)this.finish(run,"Истекло 45 секунд. Озвучивание остановлено.",true);},MAX_MS);
      this.synthesis.speak(utterance);return true;
    }catch(_){this.finish(run,"Не удалось запустить локальное озвучивание. Автоматического повтора нет.",true);return false;}
  }
  cancelConfirmed(){try{this.synthesis.cancel();return !this.synthesis.speaking&&!this.synthesis.pending;}catch(_){return false;}}
  finish(run,notice,cancel=false){
    if(this.current!==run)return;
    this.current=null;if(run.timer!==null)this.unschedule(run.timer);
    run.utterance.onstart=run.utterance.onend=run.utterance.onerror=null;
    if(cancel){this.stopUnconfirmed=!this.cancelConfirmed();if(this.stopUnconfirmed)notice="Браузер не подтвердил остановку озвучивания.";}
    this.onStatus(notice);this.onChange();return !this.stopUnconfirmed;
  }
  stop(notice="Запрошена остановка локального озвучивания."){
    if(this.current)return this.finish(this.current,notice,true);
    if(this.stopUnconfirmed){this.stopUnconfirmed=!this.cancelConfirmed();if(this.stopUnconfirmed)notice="Браузер не подтвердил остановку озвучивания.";
      this.onStatus(notice);this.onChange();return !this.stopUnconfirmed;}
    return true;
  }
  reset(){const stopped=this.stop();this.rows=[];this.selected=null;if(stopped)this.onStatus("");this.onChange();}
}
const api={LocalSpeech,localVoices,validText,MAX_MS};if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.K01LocalSpeech=api;
})(globalThis);
