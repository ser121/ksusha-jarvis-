const test=require('node:test');const assert=require('node:assert/strict');
const {build,confirmed,ManualMemoryDraft,MARKER_KEY,TIMEOUT_MS,MAX_RESPONSE_BYTES}=require('../app/memory-manual-draft.js');
const ID='12345678-1234-4abc-8abc-123456789abc';
const OK={status:'pending_approval',id:ID};
test('manual suggestion exact typed plaintext, canonical title, bounds and strict pending response',()=>{
 const value=build('project','  Сайт 😀  ','Строка\nТаб\t<safe>');assert.deepEqual(JSON.parse(value.raw),{item_type:'project',title:'Сайт 😀',content:'Строка\nТаб\t<safe>',source_type:'user_manual'});
 assert.equal(build('fact','😀'.repeat(160),'😀'.repeat(4000)).content.length,8000);assert.equal(build('fact','\ufeff','Текст').title,'\ufeff');
 for(const a of [['bad','x','y'],['fact',' ','x'],['fact','x','\t\n'],['fact','a\n','x'],['fact','x','a\r'],['fact','x','a\u007f'],['fact','x','a\u2028'],['fact','\ud800','x'],['fact','x','\udfff'],['fact','😀'.repeat(161),'x'],['fact','x','😀'.repeat(4001)]])assert.throws(()=>build(...a));
 assert.ok(confirmed(OK));assert.equal(confirmed({...OK,extra:true}),false);assert.equal(confirmed({status:'approved',id:ID}),false);assert.equal(confirmed({status:'pending_approval',id:'path/secret'}),false);
});
function fixture({store=new Map(),storageDenied=false,writeDenied=false}={}){
 const nodes=new Map(),calls=[],timers=new Map();let active=true,reviewReady=false,reviewOpens=0,n=0;
 function get(id){if(!nodes.has(id))nodes.set(id,{textContent:'',value:'',hidden:false,disabled:false,handlers:{},addEventListener(k,f){this.handlers[k]=f;},setAttribute(){},focus(){}});return nodes.get(id);}
 const panel=new ManualMemoryDraft({get,api:(url,options,limit)=>new Promise((resolve,reject)=>{assert.equal(limit,MAX_RESPONSE_BYTES);assert.equal(store.get(MARKER_KEY),'1');calls.push({url,options,resolve,reject});}),active:()=>active,openReview:()=>{reviewOpens++;return true},reviewReady:()=>reviewReady,storage:()=>{if(storageDenied)throw Error('denied');return {getItem:k=>store.get(k)??null,setItem:(k,v)=>{if(writeDenied)throw Error('denied');store.set(k,v)},removeItem:k=>store.delete(k)}},setTimer:(fn,ms)=>{assert.equal(ms,TIMEOUT_MS);timers.set(++n,fn);return n},clearTimer:id=>timers.delete(id)});
 return {panel,get,calls,timers,store,hide:()=>active=false,ready:()=>{reviewReady=true;panel.refresh();},get reviewOpens(){return reviewOpens},fill:()=>{get('manualMemoryType').value='project';get('manualMemoryTitleInput').value='  Тест  ';get('manualMemoryContentInput').value='Описание\n😀';}};
}
test('explicit preview then one POST pending only; no automatic review or retry; confirmed clears marker',async()=>{
 const f=fixture();f.panel.open();f.fill();await f.panel.submit();assert.equal(f.calls.length,0);f.panel.preview();assert.equal(f.get('manualMemoryPreviewTitle').textContent,'Тест');assert.equal(f.calls.length,0);
 const pending=f.panel.submit();await f.panel.submit();assert.equal(f.calls.length,1);assert.equal(f.store.get(MARKER_KEY),'1');assert.equal(f.calls[0].url,'/v2/memory/suggestions');assert.equal(f.calls[0].options.method,'POST');assert.deepEqual(JSON.parse(f.calls[0].options.body),{item_type:'project',title:'Тест',content:'Описание\n😀',source_type:'user_manual'});f.calls[0].resolve(OK);await pending;assert.equal(f.store.has(MARKER_KEY),false);assert.match(f.get('manualMemoryStatus').textContent,/ещё не добавлено/);assert.equal(f.get('manualMemoryContentInput').value,'');assert.equal(f.reviewOpens,0);f.get('manualMemoryReviewLink').handlers.click();assert.equal(f.reviewOpens,1);
});
test('ambiguous timeout or hidden close preserves one boolean, blocks reload and stale completion, explicit reviewed unlock only',async()=>{
 const f=fixture();f.panel.open();f.get("manualMemoryReviewLink").handlers.click();f.ready();f.fill();f.panel.preview();const pending=f.panel.submit();[...f.timers.values()][0]();assert.equal(f.calls[0].options.signal.aborted,true);assert.equal(f.store.get(MARKER_KEY),'1');assert.equal(f.get('manualMemoryUnlock').disabled,true);assert.equal(f.get('manualMemoryContentInput').value,'');f.calls[0].resolve(OK);await pending;assert.equal(f.store.get(MARKER_KEY),'1');
 const g=fixture({store:f.store});g.panel.open();assert.equal(g.get('manualMemoryPreview').disabled,true);g.fill();g.panel.preview();await g.panel.submit();assert.equal(g.calls.length,0);g.panel.unlock();assert.equal(g.store.get(MARKER_KEY),'1');g.get('manualMemoryReviewLink').handlers.click();g.panel.unlock();assert.equal(g.store.get(MARKER_KEY),'1');g.ready();assert.equal(g.get('manualMemoryUnlock').disabled,false);g.panel.unlock();assert.equal(g.store.has(MARKER_KEY),false);
 g.fill();g.panel.preview();const late=g.panel.submit();g.hide();g.panel.close();assert.equal(g.store.get(MARKER_KEY),'1');assert.equal(g.calls[0].options.signal.aborted,true);g.calls[0].resolve(OK);await late;assert.equal(g.store.get(MARKER_KEY),'1');assert.equal(g.get('manualMemoryContentInput').value,'');
});
test('storage denied/write failure refuses transport, stale input and cross-tab marker refuse duplicate',async()=>{
 for(const opts of [{storageDenied:true},{writeDenied:true}]){const f=fixture(opts);f.panel.open();f.fill();f.panel.preview();await f.panel.submit();assert.equal(f.calls.length,0);assert.match(f.get('manualMemoryStatus').textContent,/отметк/i);}
 const f=fixture();f.panel.open();f.fill();f.panel.preview();f.get('manualMemoryTitleInput').value='New';await f.panel.submit();assert.equal(f.calls.length,0);assert.equal(f.get('manualMemoryResult').hidden,true);
 f.panel.preview();f.store.set(MARKER_KEY,'1');f.panel.storageChanged({key:MARKER_KEY,newValue:'1'});await f.panel.submit();assert.equal(f.calls.length,0);assert.equal(f.get('manualMemoryContentInput').value,'');assert.equal(f.get('manualMemoryUnlock').disabled,true);
});
