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
function fixture({downloadable=true,throwClick=false,subtle=globalThis.crypto?.subtle}={}){
 const nodes=new Map(),revoked=[],blobs=[],clicks=[],timers=new Map();let active=true,n=0;
 function element(name='div'){const node={name,hidden:false,disabled:false,textContent:'',value:'',children:[],handlers:{},addEventListener(k,f){this.handlers[k]=f;},setAttribute(){},append(a){this.children.push(a);},focus(){},remove(){this.removed=true;}};if(name==='a'&&downloadable){node.download='';node.click=()=>{if(throwClick)throw Error();clicks.push(node);};}return node;}
 const get=id=>{if(!nodes.has(id))nodes.set(id,element());return nodes.get(id);};const panel=new ProjectDraftPanel({get,element,active:()=>active,urls:{createObjectURL:blob=>{blobs.push(blob);return 'blob:fixture-'+blobs.length},revokeObjectURL:url=>revoked.push(url)},BlobCtor:Blob,subtle,setTimer:(fn,ms)=>{assert.equal(ms,REVOKE_MS);timers.set(++n,fn);return n},clearTimer:id=>timers.delete(id)});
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

const {buildBusiness}=require('../app/project-draft-ui.js');
test('business draft strict bounded schema and Unicode preserve the exact CLI input shape',()=>{
 const title='Студия <img>',desc='Описание 😀',services=[{name:'Эскиз',description:'Изменение & "текст"'}],about='О проекте',contact='Заглушка';
 const draft=buildBusiness(title,desc,services,about,contact);
 assert.deepEqual(JSON.parse(draft.raw),{kind:'business-v1',title,description:desc,services,about,contact});
 assert.equal(draft.bytes,Buffer.byteLength(draft.raw,'utf8'));
 const max=buildBusiness('😀'.repeat(100),'😀'.repeat(180),Array(3).fill({name:'😀'.repeat(80),description:'😀'.repeat(160)}),'😀'.repeat(180),'😀'.repeat(100));
 assert.ok(max.bytes<=MAX_REQUEST_BYTES);
 for(const args of [[title,desc,[],about,contact],[title,desc,Array(4).fill(services[0]),about,contact],
    [title,desc,Array(1),about,contact],[title,desc,[{...services[0],href:'https://invalid'}],about,contact],
    [title,desc,services,about,'x'.repeat(101)],['x'.repeat(101),desc,services,about,contact],
    [title,desc,[{name:'\ud800',description:'x'}],about,contact],[title,desc,services,'\n',contact]])
   assert.throws(()=>buildBusiness(...args),/invalid_draft/);
});
function toBusiness(f,count='2'){
 f.get('projectDraftMode').value='business';f.get('projectDraftMode').handlers.change();
 f.get('projectDraftServiceCount').value=count;f.get('projectDraftServiceCount').handlers.change();
 f.fill('Студия','Описание');f.get('projectDraftAboutInput').value='О проекте';f.get('projectDraftContactInput').value='Контакт позже';
 for(let i=1;i<=Number(count);i++){
   f.get('projectDraftService'+i+'NameInput').value='Услуга '+i;
   f.get('projectDraftService'+i+'DescriptionInput').value='Описание '+i;
 }
}
test('business text-only review, precise field change, explicit JSON and count/mode cleanup',async()=>{
 const f=fixture();f.panel.open();f.fill('legacy','legacy description');toBusiness(f);
 f.panel.review();assert.equal(f.get('projectDraftBusinessPreview').hidden,false);assert.equal(f.get('projectDraftService2PreviewName').textContent,'Услуга 2');
 assert.equal(f.get('projectDraftService3Preview').hidden,true);assert.equal(f.blobs.length,0);
 let original=JSON.parse(f.get('projectDraftJson').value);f.panel.download();assert.equal(f.clicks[0].download,'k01-business-draft.json');
 assert.deepEqual(JSON.parse(await f.blobs[0].text()),original);
 f.get('projectDraftService2DescriptionInput').value='<script>literal</script>';f.get('projectDraftService2DescriptionInput').handlers.input();
 assert.equal(f.get('projectDraftResult').hidden,true);assert.equal(f.get('projectDraftJson').value,'');assert.equal(f.get('projectDraftService2PreviewDescription').textContent,'');assert.deepEqual(f.revoked,['blob:fixture-1']);
 f.panel.review();const changed=JSON.parse(f.get('projectDraftJson').value);original.services[1].description='<script>literal</script>';assert.deepEqual(changed,original);
 assert.equal(f.get('projectDraftService2PreviewDescription').textContent,'<script>literal</script>');
 f.get('projectDraftServiceCount').value='1';f.get('projectDraftServiceCount').handlers.change();assert.equal(f.get('projectDraftService2DescriptionInput').value,'');f.panel.review();assert.equal(JSON.parse(f.get('projectDraftJson').value).services.length,1);
 f.get('projectDraftMode').value='starter';f.get('projectDraftMode').handlers.change();
 assert.equal(f.get('projectDraftTitleInput').value,'');assert.equal(f.get('projectDraftAboutInput').value,'');assert.equal(f.get('projectDraftBusinessFields').hidden,true);
 assert.equal(f.get('projectDraftJson').value,'');f.fill();f.panel.review();assert.equal(JSON.parse(f.get('projectDraftJson').value).kind,undefined);
});
test('business stale programmatic field and inactive/closed lifecycle refuse downloads and clear all data',()=>{
 const f=fixture();f.panel.open();toBusiness(f,'3');f.panel.review();f.panel.download();
 f.get('projectDraftContactInput').value='changed';f.panel.download();assert.equal(f.clicks.length,1);
 assert.equal(f.get('projectDraftResult').hidden,true);f.panel.review();f.panel.download();
 f.hide();f.panel.close();assert.equal(f.get('projectDraftPanel').hidden,true);assert.equal(f.get('projectDraftBusinessFields').hidden,true);
 for(const id of ['projectDraftTitleInput','projectDraftDescriptionInput','projectDraftAboutInput','projectDraftContactInput','projectDraftJson',...['1','2','3'].flatMap(n=>['Name','Description'].map(k=>'projectDraftService'+n+k+'Input'))])assert.equal(f.get(id).value,'');
 assert.equal(f.get('projectDraftService3PreviewDescription').textContent,'');assert.equal(f.timers.size,0);
 f.panel.download();assert.equal(f.clicks.length,2);
});

const {prepareBusinessZip}=require('../app/project-draft-ui.js');
const {webcrypto,createHash}=require('node:crypto');
const {spawnSync}=require('node:child_process');
const path=require('node:path');
const repo=path.resolve(__dirname,'..');
function cliZip(raw){
 const r=spawnSync(process.env.PYTHON||'python3',['-c',
  'import sys;from projects.workspace import draft_from_stdin,project_assets,canonical,make_manifest,_archive_bytes; d=draft_from_stdin(sys.stdin.buffer.read()); a=project_assets(d); a["manifest.json"]=canonical(make_manifest("k01-business-site",a,business=True)); sys.stdout.buffer.write(_archive_bytes(a))'],
  {cwd:repo,input:raw,maxBuffer:120000});
 assert.equal(r.status,0,r.stderr?.toString());return r.stdout;
}
test('exact browser ZIP parity with existing Python CLI format, fixed metadata and Unicode/escape bounds',async()=>{
 const cases=[
   buildBusiness('Студия <img> 😀 K01DESCRIPTIONPLACEHOLDER',"Описание ' \" $& __K01_CARDS__",
     [{name:"Услуга & "+String.fromCharCode(92),description:"<script>alert(1)</script>"},{name:"Вторая",description:"K01TITLEPLACEHOLDER"}],
     "О проекте <test>", "Контакт позднее"),
   buildBusiness('😀'.repeat(100),'😀'.repeat(180),Array(3).fill({name:'😀'.repeat(80),description:'😀'.repeat(160)}),'😀'.repeat(180),'😀'.repeat(100))
 ];
 for(const value of cases){
   const out=await prepareBusinessZip(value,webcrypto.subtle);const expected=cliZip(value.raw);
   assert.deepEqual(Buffer.from(out.bytes),expected);
   assert.equal(out.sha256,createHash('sha256').update(expected).digest('hex'));
   assert.match(out.manifestSha256,/^[a-f0-9]{64}$/);
   const second=await prepareBusinessZip(value,webcrypto.subtle);assert.deepEqual(second.bytes,out.bytes);
 }
 await assert.rejects(prepareBusinessZip({...cases[0],raw:'{}'},webcrypto.subtle),/invalid_draft/);
 await assert.rejects(prepareBusinessZip({...cases[0],path:'../unexpected'},webcrypto.subtle),/invalid_draft/);
 await assert.rejects(prepareBusinessZip(build('x','y'),webcrypto.subtle),/invalid_draft/);
 await assert.rejects(prepareBusinessZip(cases[0],null),/zip_unavailable/);
});
test('business ZIP requires current review, separate prepare/download; one-field change preserves previous downloaded bytes',async()=>{
 const f=fixture({subtle:webcrypto.subtle});f.panel.open();toBusiness(f);f.panel.downloadZip();await f.panel.prepareZip();assert.equal(f.clicks.length,0);
 f.panel.review();assert.equal(f.get('projectDraftZipArea').hidden,false);assert.equal(f.get('projectDraftZipDownload').disabled,true);
 const raw=f.get('projectDraftJson').value;await f.panel.prepareZip();assert.equal(f.clicks.length,0);assert.equal(f.get('projectDraftZipDownload').disabled,false);
 f.panel.downloadZip();assert.equal(f.clicks[0].download,'k01-business-site.zip');assert.equal(f.blobs[0].type,'application/zip');
 const original=Buffer.from(await f.blobs[0].arrayBuffer());assert.deepEqual(original,cliZip(raw));
 f.get('projectDraftService2DescriptionInput').value='Новое описание';f.panel.changed();
 assert.equal(f.get('projectDraftZipArea').hidden,true);assert.equal(f.get('projectDraftZipDigest').textContent,'');assert.equal(f.panel.package,null);assert.deepEqual(f.revoked,['blob:fixture-1']);
 f.panel.downloadZip();assert.equal(f.clicks.length,1);f.panel.review();await f.panel.prepareZip();f.panel.downloadZip();
 assert.equal(f.clicks.length,2);const revised=Buffer.from(await f.blobs[1].arrayBuffer());assert.notDeepEqual(revised,original);
 assert.deepEqual(revised,cliZip(f.get('projectDraftJson').value));assert.deepEqual(Buffer.from(await f.blobs[0].arrayBuffer()),original);
 f.get('projectDraftContactInput').value='Без события';f.panel.downloadZip();assert.equal(f.clicks.length,2);assert.equal(f.panel.package,null);assert.equal(f.get('projectDraftJson').value,'');
});
test('stale async ZIP generation cannot populate new review after edit, hide or close; errors preserve JSON fallback',async()=>{
 let finish;const waiting={digest:(algorithm,bytes)=>finish?webcrypto.subtle.digest(algorithm,bytes):new Promise(resolve=>{finish=()=>resolve(webcrypto.subtle.digest(algorithm,bytes));})};
 const f=fixture({subtle:waiting});f.panel.open();toBusiness(f);f.panel.review();
 const pending=f.panel.prepareZip();f.get('projectDraftService2DescriptionInput').value='New';f.panel.changed();f.panel.review();
 // Release the first digest in the stale request; no package can repopulate.
 finish();
 await pending;assert.equal(f.panel.package,null);assert.equal(f.get('projectDraftZipDownload').disabled,true);
 const g=fixture({subtle:{digest:()=>Promise.reject(Error("refused"))}});g.panel.open();toBusiness(g);g.panel.review();
 const raw=g.get('projectDraftJson').value;await g.panel.prepareZip();assert.equal(g.get('projectDraftJson').value,raw);assert.match(g.get('projectDraftStatus').textContent,/JSON/);
 const h=fixture({subtle:webcrypto.subtle});h.panel.open();toBusiness(h);h.panel.review();const inFlight=h.panel.prepareZip();h.hide();h.panel.close();await inFlight;
 assert.equal(h.panel.package,null);assert.equal(h.get('projectDraftZipDigest').textContent,'');assert.equal(h.get('projectDraftZipArea').hidden,true);
});
