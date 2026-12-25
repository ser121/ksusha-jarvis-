const test=require('node:test');const assert=require('node:assert/strict');
const {PlatformAuthPanel,STATUS,TIMEOUT_MS}=require('../app/platform-auth-ui.js');
function fixture({secure=true,credential=null}={}){
 const nodes={platformAuthCheck:{addEventListener(n,fn){this.click=fn}},platformAuthStatus:{}};let active=true,reads=0,n=0;const timers=new Map();
 const panel=new PlatformAuthPanel({get:id=>nodes[id],active:()=>active,secure:()=>secure,credential:()=>{reads++;return credential;},setTimer:(fn,ms)=>{assert.equal(ms,TIMEOUT_MS);timers.set(++n,fn);return n;},clearTimer:id=>timers.delete(id)});
 return {panel,nodes,timers,get reads(){return reads;},hide:()=>active=false,show:()=>active=true};
}
const tick=()=>new Promise(resolve=>setImmediate(resolve));
test('no device read until explicit click; insecure and unsupported are separate',async()=>{
 const noNetwork=()=>{throw Error('must never check')};
 const f=fixture({secure:false,credential:{isUserVerifyingPlatformAuthenticatorAvailable:noNetwork}});assert.equal(f.reads,0);assert.equal(f.nodes.platformAuthStatus.textContent,STATUS.initial);await f.panel.check();assert.equal(f.reads,0);assert.equal(f.nodes.platformAuthStatus.textContent,STATUS.insecure);
 const g=fixture();assert.equal(g.reads,0);await g.panel.check();assert.equal(g.reads,1);assert.equal(g.nodes.platformAuthStatus.textContent,STATUS.unsupported);
});
test('exact platform-reported booleans only; no credential ceremony, method receiver preserved',async()=>{
 const credential={calls:0,result:true,isUserVerifyingPlatformAuthenticatorAvailable(){assert.equal(this,credential);this.calls++;return Promise.resolve(this.result)},create(){throw Error('forbidden')},get(){throw Error('forbidden')}};
 const f=fixture({credential});await f.panel.check();assert.equal(credential.calls,1);assert.equal(f.nodes.platformAuthStatus.textContent,STATUS.available);assert.match(STATUS.available,/Face ID.*не проверены/);assert.equal(f.timers.size,0);
 credential.result=false;await f.panel.check();assert.equal(f.nodes.platformAuthStatus.textContent,STATUS.unavailable);credential.result='true';await f.panel.check();assert.equal(f.nodes.platformAuthStatus.textContent,STATUS.unverified);
 credential.isUserVerifyingPlatformAuthenticatorAvailable=()=>true;await f.panel.check();assert.equal(f.nodes.platformAuthStatus.textContent,STATUS.unverified);
});
test('pending check does not duplicate, timeout and stale callback cannot overwrite newer result',async()=>{
 let resolve,reads=0;const credential={isUserVerifyingPlatformAuthenticatorAvailable(){reads++;return new Promise(r=>resolve=r)}};const f=fixture({credential});const pending=f.panel.check();assert.equal(f.nodes.platformAuthCheck.disabled,true);await f.panel.check();assert.equal(reads,1);
 const late=resolve;[...f.timers.values()][0]();assert.equal(f.nodes.platformAuthStatus.textContent,STATUS.timeout);assert.equal(f.nodes.platformAuthCheck.disabled,false);assert.equal(f.timers.size,0);
 const newer=f.panel.check();resolve(false);await newer;late(true);await pending;assert.equal(f.nodes.platformAuthStatus.textContent,STATUS.unavailable);assert.equal(f.timers.size,0);
});
test('hidden/logout/navigation close clears state and late rejection/settlement, without auto retry',async()=>{
 let reject;const credential={isUserVerifyingPlatformAuthenticatorAvailable:()=>new Promise((_,r)=>reject=r)};const f=fixture({credential});const pending=f.panel.check();f.hide();f.panel.close();assert.equal(f.nodes.platformAuthCheck.disabled,true);reject(Error('private raw message'));await pending;assert.equal(f.nodes.platformAuthStatus.textContent,STATUS.initial);assert.equal(f.timers.size,0);f.show();f.panel.refresh();assert.equal(f.nodes.platformAuthCheck.disabled,false);assert.equal(f.reads,1);
 const denied=f.panel.check();reject(Error('NotAllowedError'));await denied;assert.equal(f.nodes.platformAuthStatus.textContent,STATUS.unverified);assert.equal(f.timers.size,0);
});
