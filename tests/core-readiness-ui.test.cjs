const test=require("node:test");
const assert=require("node:assert/strict");
const {validate,utcDay,CoreReadinessPanel}=require("../app/core-readiness-ui.js");
function defaults(){
 return {provider_configured:false,provider_mode:"openai_compatible",transport:"unverified",
  consent_flags:{generic_remote_data:false,generic_possible_charges:false,generic_saved_memory:false,yandex_payg:false,yandex_saved_memory:false},
  process_attempt_limit:{available:true,max_attempts:12,attempts_remaining:12,window_seconds:600,max_concurrency:2,in_flight:0},
  durable_attempt_limit:{selected:false,available:false,daily_limit:null,attempts_remaining:null,utc_day:null},
  provider_billing_verified:false,currency_cap_verified:false,provider_connectivity_verified:false};
}
function exhausted(){
 const d=defaults();d.provider_configured=true;d.transport="remote";d.consent_flags.generic_remote_data=true;d.consent_flags.generic_possible_charges=true;
 d.durable_attempt_limit={selected:true,available:true,daily_limit:1,attempts_remaining:0,utc_day:"2026-12-25"};return d;
}
test("strict safe readiness schema distinguishes config flags and attempts from billing and connectivity",()=>{
 assert.deepEqual(validate(defaults()),defaults());assert.deepEqual(validate(exhausted()),exhausted());assert.equal(utcDay("2027-02-31"),false);
 const unusable=defaults();unusable.provider_mode="unknown";unusable.process_attempt_limit={available:false,max_attempts:null,attempts_remaining:null,window_seconds:null,max_concurrency:null,in_flight:null};assert.deepEqual(validate(unusable),unusable);
 const loopback=defaults();loopback.provider_configured=true;loopback.transport="literal_loopback";assert.deepEqual(validate(loopback),loopback);
 for(const mutate of [
  x=>x.provider_connectivity_verified=true,x=>x.provider_billing_verified=true,x=>x.currency_cap_verified=true,x=>x.provider_mode="secret",
  x=>x.provider_configured=false,x=>x.transport="unverified",x=>x.consent_flags.generic_remote_data=1,x=>x.consent_flags.extra="private",
  x=>x.process_attempt_limit.max_attempts=121,x=>x.process_attempt_limit.attempts_remaining=13,x=>x.process_attempt_limit.window_seconds=59,
  x=>x.process_attempt_limit.in_flight=3,x=>x.process_attempt_limit.available=false,x=>x.durable_attempt_limit.daily_limit=0,
  x=>x.durable_attempt_limit.utc_day="2027-02-31",x=>x.durable_attempt_limit.available=false,x=>x.durable_attempt_limit.attempts_remaining=2,x=>x.secret="private"
 ]){const d=exhausted();mutate(d);assert.throws(()=>validate(d));}
});
class El{constructor(){this.handlers={};this.children=[];this.textContent="";this.disabled=false;this.hidden=true;}addEventListener(k,f){this.handlers[k]=f;}replaceChildren(...v){this.children=v;}append(...v){this.children.push(...v);}}
test("explicit manual read only, flags/counter snapshot, invalid responses and 503 clear stale result",async()=>{
 const els=new Map(),calls=[];let release,reject,active=true;
 const get=id=>{if(!els.has(id))els.set(id,new El());return els.get(id);};
 const panel=new CoreReadinessPanel({get,element:()=>new El(),api:(path,opts,max)=>{calls.push({path,opts,max});return new Promise((r,j)=>{release=r;reject=j;})},active:()=>active});
 assert.equal(calls.length,0);const first=panel.check();assert.equal(calls.length,1);assert.equal(calls[0].path,"/core/readiness");
 assert.equal(calls[0].opts.method,undefined);assert.equal(calls[0].max,8192);release(exhausted());await first;
 assert.equal(get("coreReadinessResult").hidden,false);assert.match(get("coreReadinessDurable").textContent,/0 из 1 попыток/);
 assert.equal(get("coreReadinessFlags").children.length,5);assert.match(get("coreReadinessStatus").textContent,/Провайдер не вызывался/);
 const second=panel.check();assert.equal(get("coreReadinessResult").hidden,true);reject(Object.assign(Error("private path"),{status:503}));await second;
 assert.equal(get("coreReadinessResult").hidden,true);assert.match(get("coreReadinessStatus").textContent,/недоступны/);
 const third=panel.check();const bad=defaults();bad.provider_billing_verified=true;release(bad);await third;
 assert.equal(get("coreReadinessResult").hidden,true);assert.equal(calls.length,3);
 active=false;panel.close();assert.equal(get("coreReadinessFlags").children.length,0);assert.equal(get("coreReadinessCheck").disabled,true);
});
test("stale hidden/nav request aborted, no retry and 20s timeout clears old snapshot",async()=>{
 const els=new Map(),calls=[];let release,tick,active=true;
 const get=id=>{if(!els.has(id))els.set(id,new El());return els.get(id);};
 const panel=new CoreReadinessPanel({get,element:()=>new El(),api:(_path,opts)=>{calls.push(opts.signal);return new Promise(r=>release=r)},active:()=>active,setTimer:f=>{tick=f;return 3},clearTimer:()=>{}});
 const first=panel.check();active=false;panel.close();assert.equal(calls[0].aborted,true);release(defaults());await first;assert.equal(get("coreReadinessResult").hidden,true);
 active=true;panel.refresh();assert.equal(calls.length,1);assert.equal(get("coreReadinessCheck").disabled,false);
 const second=panel.check();tick();assert.equal(calls[1].aborted,true);release(defaults());await second;assert.match(get("coreReadinessStatus").textContent,/Истекло время/);assert.equal(get("coreReadinessResult").hidden,true);assert.equal(calls.length,2);
});

const {validatePersona,PersonaPanel}=require("../app/core-readiness-ui.js");
test("persona observation is strict, read-only and manual; stale results cleared",async()=>{
 const fixture={status:"configured",schema_version:2,tone:"warm",detail:"brief",grammar:"feminine",expression:"playful"};
 assert.deepEqual(validatePersona(fixture),fixture);
 for(const x of [{...fixture,expression:"private marker"},{...fixture,schema_version:1},{...fixture,prompt:"private marker"},{...fixture,status:"invalid"}])assert.throws(()=>validatePersona(x));
 const els=new Map(),calls=[];let release,tick,active=true;
 const get=id=>{if(!els.has(id))els.set(id,new El());return els.get(id);};
 const panel=new PersonaPanel({get,api:(path,opts,max)=>{calls.push({path,opts,max});return new Promise(r=>release=r)},active:()=>active,setTimer:f=>{tick=f;return 3},clearTimer:()=>{}});
 assert.equal(calls.length,0);let run=panel.check();assert.equal(calls[0].path,"/core/persona");assert.equal(calls[0].opts.method,undefined);assert.equal(calls[0].opts.redirect,"error");assert.equal(calls[0].max,1024);release(fixture);await run;
 assert.match(get("personaResult").textContent,/игровой/);assert.match(get("personaStatus").textContent,/Провайдер не вызывался/);
 run=panel.check();active=false;panel.close();assert.equal(calls[1].opts.signal.aborted,true);release(fixture);await run;assert.equal(get("personaResult").textContent,"");assert.equal(get("personaCheck").disabled,true);
 active=true;panel.refresh();assert.equal(calls.length,2);run=panel.check();tick();release(fixture);await run;assert.equal(calls[2].opts.signal.aborted,true);assert.equal(get("personaResult").hidden,true);assert.match(get("personaStatus").textContent,/истекло/);
});
