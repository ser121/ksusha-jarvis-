const test=require("node:test");
const assert=require("node:assert/strict");
const ui=require("../app/reminder-ui.js");
const NOW=Date.parse("2026-12-25T00:00:00Z");
const future=new Date(NOW+3600000);
const pad=n=>String(n).padStart(2,"0");
const local=d=>d.getFullYear()+"-"+pad(d.getMonth()+1)+"-"+pad(d.getDate())+"T"+pad(d.getHours())+":"+pad(d.getMinutes());
const listing=(items=[])=>({items,total:items.length,due_queued:items.filter(x=>x.status==="queued"&&x.is_due).length,
  upcoming:items.filter(x=>x.status==="queued"&&!x.is_due).length,omitted:0,truncated:false,server_now:new Date(NOW).toISOString(),delivery:"in_app_only"});
class El{constructor(){this.handlers={};this.children=[];this.value="";this.textContent="";this.hidden=false;this.disabled=false;}
  addEventListener(k,f){this.handlers[k]=f;}append(...x){this.children.push(...x);}replaceChildren(...x){this.children=x;}}
const tick=()=>new Promise(r=>setImmediate(r));
function fixture(handler){
  const elements=new Map(),calls=[],timers=new Map();let tid=0,active=true;
  const get=id=>{if(!elements.has(id))elements.set(id,new El());return elements.get(id);};
  const b=new ui.ReminderPanel({get,element:()=>new El(),api:async(path,options)=>{calls.push({path,options});return handler(path,options);},active:()=>active,now:()=>NOW,
    timer:(fn,delay)=>{timers.set(++tid,{fn,delay});return tid;},cancelTimer:id=>timers.delete(id)});
  return {b,get,calls,timers,disable:()=>{active=false;}};
}
test("explicit valid local date maps to UTC and rejects past, invalid calendar or empty text",()=>{
  assert.equal(ui.parseLocal(local(future),NOW),future.toISOString());
  for(const s of ["2026-02-31T12:00","2026-12-25T99:00","",local(new Date(NOW-60000))])assert.throws(()=>ui.parseLocal(s,NOW));
  assert.equal(ui.text(" Ксюша 😀 "),"Ксюша 😀");assert.throws(()=>ui.text("x".repeat(241)));assert.throws(()=>ui.text("x\ny"));
});
test("strict reminder list never claims external delivery and rejects forged status/counts",()=>{
  const reminder={id:"fixture",text:"Test",due_at:future.toISOString(),status:"queued",is_due:false},good=listing([reminder]);
  assert.equal(ui.validateList(good),good);
  for(const bad of [{...good,delivery:"push"},{...good,total:8},{...good,items:[{...reminder,is_due:true}]},
                    {...good,items:[{...reminder,status:"delivered"}]}])assert.throws(()=>ui.validateList(bad));
});
test("create is not sent until deliberate confirmation, then reads persistent list",async()=>{
  let reminders=[];
  const f=fixture((path,opts)=>{
    if(opts.method==="POST"){const body=JSON.parse(opts.body);reminders=[{id:"fixture",text:body.text,due_at:body.due_at,status:"queued",is_due:false}];return {id:"fixture",tool:"reminder.local",arguments:{text:body.text},due_at:body.due_at,status:"queued"};}
    return listing(reminders);
  });
  f.b.open();await tick();f.get("reminderText").value="Проверить проект";f.get("reminderDue").value=local(future);f.b.prepare();
  assert.equal(f.calls.length,1);assert.equal(f.get("reminderConfirmPanel").hidden,false);
  await f.b.confirm();
  assert.equal(f.calls.length,3);assert.deepEqual(JSON.parse(f.calls[1].options.body),{text:"Проверить проект",due_at:future.toISOString(),confirm:true});
  assert.equal(f.get("reminderList").children.length,1);
  assert.equal(f.timers.size,1);f.b.close();assert.equal(f.timers.size,0);assert.equal(f.get("reminderList").children.length,0);
});
test("editing confirmation invalidates pending and ambiguous create is not retried",async()=>{
  const f=fixture((path,opts)=>opts.method==="POST"?null:listing());
  f.b.open();await tick();f.get("reminderText").value="Test";f.get("reminderDue").value=local(future);f.b.prepare();
  f.get("reminderText").value="New";f.get("reminderText").handlers.input();await f.b.confirm();assert.equal(f.calls.length,1);
  f.b.prepare();await f.b.confirm();assert.equal(f.calls.length,2);
  assert.match(f.get("reminderStatus").textContent,/Результат не подтверждён/);
  await f.b.confirm();assert.equal(f.calls.length,2);
});
test("cancel is confirmed explicitly and does not erase the task",async()=>{
  let row={id:"fixture",text:"Test",due_at:future.toISOString(),status:"queued",is_due:false};
  const f=fixture((path,opts)=>{
    if(opts.method==="DELETE"){row={...row,status:"cancelled"};return {id:row.id,status:"cancelled"};}
    return listing([row]);
  });
  f.b.open();await tick();f.b.prepareCancel(row);assert.equal(f.calls.length,1);await f.b.confirm();
  assert.equal(f.calls[1].options.method,"DELETE");assert.equal(f.calls.length,3);
  assert.equal(f.b.snapshot.items[0].status,"cancelled");
});
test("due refresh happens once only while open, with no background timer after close",async()=>{
  const row={id:"fixture",text:"Test",due_at:future.toISOString(),status:"queued",is_due:false};
  let calls=0;
  const f=fixture(()=>{calls++;return calls===1?listing([row]):{...listing([{...row,is_due:true}]),server_now:future.toISOString()};});
  f.b.open();await tick();
  const t=[...f.timers.values()][0];assert.ok(t.delay>=3600000);
  f.timers.clear();t.fn();await tick();
  assert.equal(f.calls.length,2);assert.equal(f.timers.size,0);
  f.b.close();assert.equal(f.b.snapshot,null);
});
