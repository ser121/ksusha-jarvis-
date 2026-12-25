const test=require('node:test');const assert=require('node:assert/strict');
const {build,ProjectDraftPanel,MAX_REQUEST_BYTES,REVOKE_MS}=require('../app/project-draft-ui.js');
test('strict draft matches codepoint limits, Python whitespace, controls, exact UTF-8 bytes and only two fields',()=>{
 const title='  Сайт 😀 <test>  ',description='Описание & "кавычки" \\';const out=build(title,description);
 assert.deepEqual(JSON.parse(out.raw),{title,description});assert.equal(out.bytes,Buffer.byteLength(out.raw,'utf8'));assert.ok(out.bytes<=MAX_REQUEST_BYTES);assert.ok(out.raw.endsWith('\n'));
 assert.equal(build('😀'.repeat(120),'😀'.repeat(800)).title.length,240);
 for(const [a,b] of [['😀'.repeat(121),'x'],['x','😀'.repeat(801)],['','x'],['x','\u00a0\u3000'],['\n','x'],['x','a\u007f'],['x','a\u009f'],['x','a\u2028'],['x','a\u2029'],['\ud800','x'],['x','\udfff'],[1,'x']])assert.throws(()=>build(a,b),/invalid_draft/);
 // Python str.strip does not strip U+FEFF, unlike JavaScript trim().
 assert.equal(build('\ufeff','x').title,'\ufeff');
});
function fixture({downloadable=true,throwClick=false}={}){
 const nodes=new Map(),revoked=[],blobs=[],clicks=[],timers=new Map();let active=true,n=0;
 function element(name='div'){const node={name,hidden:false,disabled:false,textContent:'',value:'',children:[],handlers:{},addEventListener(k,f){this.handlers[k]=f;},setAttribute(){},append(a){this.children.push(a);},focus(){},remove(){this.removed=true;}};if(name==='a'&&downloadable){node.download='';node.click=()=>{if(throwClick)throw Error();clicks.push(node);};}return node;}
 const get=id=>{if(!nodes.has(id))nodes.set(id,element());return nodes.get(id);};const panel=new ProjectDraftPanel({get,element,active:()=>active,urls:{createObjectURL:blob=>{blobs.push(blob);return 'blob:fixture-'+blobs.length},revokeObjectURL:url=>revoked.push(url)},BlobCtor:Blob,setTimer:(fn,ms)=>{assert.equal(ms,REVOKE_MS);timers.set(++n,fn);return n},clearTimer:id=>timers.delete(id)});
 return {panel,get,blobs,clicks,revoked,timers,hide:()=>active=false,fill:(a='Тест <img>',b='Описание 😀')=>{get('projectDraftTitleInput').value=a;get('projectDraftDescriptionInput').value=b}};
}
test('explicit preview escapes via textContent and exact manual JSON download; edit invalidates and revokes',async()=>{
 const f=fixture();f.panel.open();f.fill();f.panel.download();assert.equal(f.clicks.length,0);f.panel.review();assert.equal(f.get('projectDraftPreviewTitle').textContent,'Тест <img>');assert.equal(f.get('projectDraftPreviewTitle').innerHTML,undefined);assert.equal(f.blobs.length,0);
 const raw=f.get('projectDraftJson').value;f.panel.download();assert.equal(f.clicks.length,1);assert.equal(f.clicks[0].download,'k01-project-draft.json');assert.equal(await f.blobs[0].text(),raw);assert.equal(f.clicks[0].removed,true);assert.equal(f.timers.size,1);
 f.fill('Другой','Описание');f.panel.changed();assert.deepEqual(f.revoked,['blob:fixture-1']);assert.equal(f.get('projectDraftJson').value,'');assert.equal(f.get('projectDraftResult').hidden,true);f.panel.download();assert.equal(f.clicks.length,1);
});
test('unavailable browser download exposes manual JSON only; stale programmatic edit cannot download',()=>{
 const f=fixture({downloadable:false});f.panel.open();f.fill();f.panel.review();const raw=f.get('projectDraftJson').value;f.panel.download();assert.equal(f.blobs.length,0);assert.equal(f.get('projectDraftJson').value,raw);assert.match(f.get('projectDraftStatus').textContent,/Скопируй/);
 f.fill('Изменено','Описание');f.panel.download();assert.equal(f.get('projectDraftJson').value,'');assert.equal(f.get('projectDraftResult').hidden,true);
 const g=fixture({throwClick:true});g.panel.open();g.fill();g.panel.review();g.panel.download();assert.deepEqual(g.revoked,['blob:fixture-1']);assert.equal(g.timers.size,0);assert.match(g.get('projectDraftStatus').textContent,/Скопируй/);
});
test('timer cannot revoke newer object URL; close/hide clears fields, exact JSON and resources',()=>{
 const f=fixture();f.panel.open();f.fill();f.panel.review();f.panel.download();const stale=[...f.timers.values()][0];f.panel.download();assert.deepEqual(f.revoked,['blob:fixture-1']);stale();assert.deepEqual(f.revoked,['blob:fixture-1']);f.hide();f.panel.close();assert.deepEqual(f.revoked,['blob:fixture-1','blob:fixture-2']);assert.equal(f.timers.size,0);
 for(const id of ['projectDraftTitleInput','projectDraftDescriptionInput','projectDraftJson'])assert.equal(f.get(id).value,'');assert.equal(f.get('projectDraftPanel').hidden,true);f.panel.download();assert.equal(f.clicks.length,2);
});
