const test=require('node:test');const assert=require('node:assert/strict');
const {LocalSpeech,localVoices,validText,MAX_MS}=require('../app/voice-local-speech.js');
const local={voiceURI:'ru.local',name:'Synthetic Russian',lang:'ru-RU',localService:true};
const other={voiceURI:'ru.remote',name:'Remote',lang:'ru-RU',localService:false};
function fixture(voices=[local,other]){
  const spoken=[],notices=[],timers=new Map();let cancels=0,active=true,n=0;
  const synth={getVoices:()=>voices,speak:x=>spoken.push(x),cancel:()=>cancels++,speaking:false,pending:false};
  class Utterance{constructor(text){this.text=text;}}
  const t=new LocalSpeech({synthesis:synth,Utterance,active:()=>active,onStatus:x=>notices.push(x),schedule:(fn,ms)=>{assert.equal(ms,MAX_MS);timers.set(++n,fn);return n;},unschedule:id=>timers.delete(id)});
  return {t,synth,spoken,notices,timers,get cancels(){return cancels;},hide:()=>active=false};
}
test('only explicitly local Russian, unique identity; remote/default/undefined and huge or malformed voice lists refused',()=>{
  const voices=[local,other,{...local,voiceURI:'ru.generic',lang:'ru'}, {...local,voiceURI:'en',lang:'en-US'}, {...local,voiceURI:'missing',localService:undefined}, {...local,voiceURI:'truthy',localService:'true'}, {...local,voiceURI:'duplicate'}, {...local,voiceURI:'duplicate'}];
  assert.deepEqual(localVoices({getVoices:()=>voices}).map(x=>x.voice.voiceURI),['ru.local','ru.generic']);
  assert.deepEqual(localVoices({getVoices:()=>Array(257).fill(local)}),[]);assert.deepEqual(localVoices({getVoices:()=>{throw Error()}}),[]);
  const f=fixture([other]);assert.deepEqual(f.t.inspect(),[]);f.t.choose(0);assert.equal(f.t.speak('Тест'),false);assert.equal(f.spoken.length,0);
});
test('manual inspection and selected explicit voice, no default fallback, recheck and bounded text',()=>{
  const f=fixture();assert.equal(f.t.speak('Привет'),false);assert.equal(f.t.inspect().length,1);assert.equal(f.spoken.length,0);
  f.t.choose(0);assert.equal(f.spoken.length,0);assert.equal(f.t.speak('а'.repeat(501)),false);assert.equal(validText('\ud800'),false);
  f.synth.getVoices=()=>[other];assert.equal(f.t.speak('Тест'),false);assert.equal(f.spoken.length,0);
  f.synth.getVoices=()=>[local];f.t.inspect();f.t.choose(0);f.synth.pending=true;assert.equal(f.t.speak('Тест'),false);f.synth.pending=false;
  assert.equal(f.t.speak('  Привет  '),true);assert.equal(f.spoken[0].text,'Привет');assert.equal(f.spoken[0].voice,local);assert.equal(f.spoken[0].lang,'ru-RU');assert.equal(f.t.speak('Повтор'),false);
  f.spoken[0].onstart();assert.match(f.notices.at(-1),/начале/);f.spoken[0].onend();assert.equal(f.t.current,null);assert.equal(f.timers.size,0);assert.equal(f.cancels,0);
});
test('stop/reset/time limit and hidden stale callbacks do not alter newer speech or start again',()=>{
  const f=fixture();f.t.inspect();f.t.choose(0);f.t.speak('Первый');const stale=f.spoken[0].onend,timeout=[...f.timers.values()][0];
  f.t.stop();assert.equal(f.cancels,1);assert.equal(f.timers.size,0);f.t.speak('Второй');stale();timeout();assert.equal(f.t.current.utterance.text,'Второй');
  [...f.timers.values()][0]();assert.equal(f.cancels,2);assert.equal(f.t.current,null);assert.match(f.notices.at(-1),/45 секунд/);
  f.t.speak('Третий');const late=f.spoken[2].onstart;f.hide();f.t.reset();late();assert.equal(f.cancels,3);assert.equal(f.timers.size,0);assert.equal(f.notices.at(-1),'');assert.equal(f.t.speak('Скрыт'),false);assert.equal(f.spoken.length,3);
});
test('setter refuses voice, error or cancellation exceptions fail closed',()=>{
  const f=fixture();f.t.inspect();f.t.choose(0);f.t.Utterance=class{set voice(x){} get voice(){return null;}};assert.equal(f.t.speak('Тест'),false);assert.equal(f.spoken.length,0);
  f.t.Utterance=class{};f.synth.speak=()=>{throw Error()};assert.equal(f.t.speak('Тест'),false);assert.equal(f.t.current,null);assert.equal(f.cancels,1);
  f.synth.speak=x=>f.spoken.push(x);f.synth.cancel=()=>{throw Error()};assert.equal(f.t.speak('Тест'),true);f.spoken[0].onerror();assert.equal(f.t.current,null);assert.match(f.notices.at(-1),/не подтвердил/);
});


test('failed local stop remains explicitly stoppable, blocks new speech until cancellation is accepted',()=>{
  const f=fixture();f.t.inspect();f.t.choose(0);assert.equal(f.t.speak('Тест'),true);f.spoken[0].onstart();assert.equal(f.t.current.started,true);
  const late=f.spoken[0].onend;f.synth.cancel=()=>{throw Error('stop failed')};assert.equal(f.t.stop(),false);assert.equal(f.t.stopUnconfirmed,true);assert.equal(f.t.current,null);assert.equal(f.t.canSpeak('Другой'),false);assert.deepEqual(f.t.inspect(),[]);late();assert.equal(f.t.stopUnconfirmed,true);
  f.synth.cancel=()=>{};assert.equal(f.t.stop(),true);assert.equal(f.t.stopUnconfirmed,false);assert.equal(f.t.speak('Другой'),true);
});

test('cancel without exception but with native busy flags remains unconfirmed until explicit successful retry',()=>{const f=fixture();f.t.inspect();f.t.choose(0);assert.equal(f.t.speak('Тест'),true);f.synth.speaking=true;f.synth.pending=true;assert.equal(f.t.stop(),false);assert.equal(f.t.stopUnconfirmed,true);assert.equal(f.t.canSpeak('Другой'),false);assert.equal(f.t.stop(),false);f.synth.speaking=false;assert.equal(f.t.stop(),false);f.synth.pending=false;assert.equal(f.t.stop(),true);assert.equal(f.t.stopUnconfirmed,false);assert.equal(f.t.canSpeak('Другой'),true);});
