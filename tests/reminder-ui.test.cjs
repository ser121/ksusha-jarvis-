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
  const elements=new Map(),calls=[],timers=new Map();let tid=0,active=true,clock=NOW;
  const get=id=>{if(!elements.has(id))elements.set(id,new El());return elements.get(id);};
  const b=new ui.ReminderPanel({get,element:()=>new El(),api:async(path,options)=>{calls.push({path,options});return handler(path,options);},active:()=>active,now:()=>clock,
    timer:(fn,delay)=>{timers.set(++tid,{fn,delay});return tid;},cancelTimer:id=>timers.delete(id)});
  return {b,get,calls,timers,setNow:value=>{clock=value;},disable:()=>{active=false;}};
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

test("strict Russian relative and tomorrow grammar uses local calendar and rounds elapsed time up",()=>{
  const old=process.env.TZ;process.env.TZ="Europe/Moscow";
  try{
    const now=Date.parse("2026-12-25T20:50:30.123Z");
    assert.deepEqual(ui.parseCommand("Напомни через 15 минут: проверить отчёт",now),
      {value:"проверить отчёт",local:"2026-12-26T00:06",due:"2026-12-25T21:06:00.000Z",kind:"relative"});
    assert.deepEqual(ui.parseCommand("напомни завтра в 09:00: проверить отчёт",now),
      {value:"проверить отчёт",local:"2026-12-26T09:00",due:"2026-12-26T06:00:00.000Z",kind:"tomorrow"});
    assert.equal(ui.parseCommand("напомни через 1 час: тест",NOW).due,"2026-12-25T01:00:00.000Z");
    assert.equal(ui.parseCommand("напомни через 24 часа: тест",NOW).due,"2026-12-26T00:00:00.000Z");
    assert.equal(ui.parseCommand("напомни через 1440 минут: тест",NOW).due,"2026-12-26T00:00:00.000Z");
    for(const bad of ["напомни через 0 минут: тест","напомни через 25 часов: тест","напомни через 1441 минут: тест",
       "напомни через 01 минуту: тест","напомни через 1.5 часа: тест","напомни через час: тест","напомни через 15 секунд: тест",
       "напомни завтра в 9:00: тест","напомни завтра в 24:00: тест","напомни завтра в 09:60: тест","напомни завтра: тест",
       "напомни в понедельник: тест","напомни через 15 минут тест","напомни через 15 минут: ","напомни через 15 минут: x\ny",
       "напомни через 15 минут: "+ "😀".repeat(241),"напомни через 15 минут: "+ "x".repeat(320)])
      assert.throws(()=>ui.parseCommand(bad,now));
    assert.equal(ui.parseCommand("напомни завтра в 00:01: новый год",Date.parse("2026-12-31T12:00:00Z")).local,"2027-01-01T00:01");
  }finally{if(old===undefined)delete process.env.TZ;else process.env.TZ=old;}
});
test("DST fold and gap refuse both relative and tomorrow drafts; no implicit offset selection",()=>{
  const old=process.env.TZ;process.env.TZ="America/New_York";
  try{
    assert.throws(()=>ui.parseCommand("напомни завтра в 02:30: тест",Date.parse("2027-03-13T12:00:00Z")),/действительное/);
    assert.throws(()=>ui.parseCommand("напомни завтра в 01:30: тест",Date.parse("2027-11-06T12:00:00Z")),/Неоднозначное/);
    for(const now of ["2027-11-07T05:15:00Z","2027-11-07T06:15:00Z"])
      assert.throws(()=>ui.parseCommand("напомни через 15 минут: тест",Date.parse(now)),/Неоднозначное/);
    assert.equal(ui.parseCommand("напомни завтра в 09:00: тест",Date.parse("2027-03-13T12:00:00Z")).due,"2027-03-14T13:00:00.000Z");
    process.env.TZ="Australia/Lord_Howe";
    assert.throws(()=>ui.parseCommand("напомни завтра в 01:45: тест",Date.parse("2027-04-03T00:00:00Z")),/Неоднозначное/);
  }finally{if(old===undefined)delete process.env.TZ;else process.env.TZ=old;}
});
test("local parser only populates draft; edit revokes preview and prepare; explicit POST only after two separate steps",async()=>{
  let reminders=[];
  const f=fixture((path,opts)=>{
    if(opts.method==="POST"){const body=JSON.parse(opts.body);reminders=[{id:"fixture",text:body.text,due_at:body.due_at,status:"queued",is_due:false}];return {id:"fixture",tool:"reminder.local",arguments:{text:body.text},due_at:body.due_at,status:"queued"};}
    return listing(reminders);
  });
  f.b.open();await tick();
  const field=f.get("reminderCommand"),draft=f.get("reminderText"),due=f.get("reminderDue"),status=f.get("reminderCommandStatus");
  const command="напомни через 15 минут: проверить отчёт";
  field.value=command;field.handlers.input();f.get("reminderCommandParse").handlers.click();
  assert.equal(draft.value,"проверить отчёт");
  assert.equal(due.value,local(new Date(NOW+15*60000)));
  assert.match(status.textContent,/UTC: 2026-12-25T00:15:00.000Z/);
  assert.equal(f.calls.length,1);assert.equal(f.timers.size,0);assert.equal(f.get("reminderConfirmPanel").hidden,true);
  await f.b.confirm();assert.equal(f.calls.length,1);
  f.b.prepare();assert.equal(f.calls.length,1);assert.equal(f.get("reminderConfirmPanel").hidden,false);
  field.value="напомни через 16 минут: новая задача";field.handlers.input();
  assert.equal(draft.value,"");assert.equal(due.value,"");assert.equal(status.textContent,"");
  await f.b.confirm();assert.equal(f.calls.length,1);
  field.value=command;field.handlers.input();f.b.parseDraft();f.b.prepare();
  draft.value="ручная правка";draft.handlers.input();
  assert.equal(field.value,"");assert.equal(status.textContent,"");assert.equal(draft.value,"ручная правка");
  await f.b.confirm();assert.equal(f.calls.length,1);
  field.value=command;field.handlers.input();f.b.parseDraft();f.b.prepare();await f.b.confirm();
  assert.deepEqual(JSON.parse(f.calls[1].options.body),{text:"проверить отчёт",due_at:"2026-12-25T00:15:00.000Z",confirm:true});
  assert.equal(f.calls.length,3);assert.equal(field.value,"");assert.equal(status.textContent,"");
  f.b.close();assert.equal(draft.value,"");assert.equal(due.value,"");assert.equal(f.timers.size,0);
});
test("timezone/elapsed deadline change invalidates pending before any POST; invalid and oversized command stays local",async()=>{
  const old=process.env.TZ;process.env.TZ="Europe/Moscow";
  try{
    const f=fixture(()=>listing());f.b.open();await tick();
    const field=f.get("reminderCommand"),status=f.get("reminderCommandStatus");
    field.value="напомни через 1 минуту: тест";f.b.parseDraft();f.b.prepare();
    process.env.TZ="UTC";await f.b.confirm();assert.equal(f.calls.length,1);
    assert.match(f.get("reminderStatus").textContent,/изменились/);
    field.value="напомни через 1 минуту: тест";field.handlers.input();f.b.parseDraft();f.b.prepare();
    f.setNow(NOW+60000);await f.b.confirm();assert.equal(f.calls.length,1);
    field.value="x".repeat(321);field.handlers.input();assert.equal(field.value,"");assert.match(status.textContent,/Поле очищено/);
    field.value="завтра";f.b.parseDraft();assert.match(status.textContent,/двух указанных/);assert.equal(f.calls.length,1);
    f.b.close();assert.equal(field.value,"");assert.equal(status.textContent,"");
  }finally{if(old===undefined)delete process.env.TZ;else process.env.TZ=old;}
});

test("uncertain reminder creation clears old draft, preserves warning through truncated refresh and never replays",async()=>{
  const shown=Array.from({length:20},(_,i)=>({id:"fixture-"+i,text:"Synthetic item",due_at:future.toISOString(),status:"queued",is_due:false}));
  let committed=0;
  const f=fixture((path,opts)=>{
    if(opts.method==="POST"){committed++;throw Error("synthetic response lost");}
    return {...listing(shown),total:20+committed,upcoming:20+committed,truncated:committed>0};
  });
  f.b.open();await tick();f.get("reminderText").value="Exact previous draft";f.get("reminderDue").value=local(future);f.b.prepare();await f.b.confirm();
  assert.equal(committed,1);assert.equal(f.get("reminderText").value,"");assert.equal(f.get("reminderDue").value,"");
  f.b.refresh();await tick();assert.match(f.get("reminderStatus").textContent,/мог выполнить.*не доказывает/);
  assert.match(f.get("reminderStatus").textContent,/показаны до 20/);
  f.b.prepare();await f.b.confirm();assert.equal(committed,1);
  f.b.close();assert.equal(f.get("reminderStatus").textContent,"");f.b.open();await tick();
  assert.match(f.get("reminderStatus").textContent,/мог выполнить/);assert.equal(f.get("reminderText").value,"");assert.equal(committed,1);
  // New independently entered draft is still possible, with an explicit warning.
  f.get("reminderText").value="Different task";f.get("reminderDue").value=local(future);f.b.prepare();
  assert.match(f.get("reminderConfirmText").textContent,/Предыдущий результат не подтверждён.*отдельное действие/);
  f.b.close({resetSession:true});f.b.open();await tick();assert.doesNotMatch(f.get("reminderStatus").textContent,/мог выполнить/);
});

test("hide while explicit reminder mutation is in flight leaves only session uncertainty, ignores late response",async()=>{
  for(const kind of ["create","cancel"]){
    const row={id:"fixture",text:"Synthetic reminder",due_at:future.toISOString(),status:"queued",is_due:false};
    let pending,committed=0;
    const f=fixture((path,opts)=>{
      if(opts.method==="POST"||opts.method==="DELETE"){committed++;return new Promise(resolve=>{pending=resolve;});}
      return listing([row]);
    });
    f.b.open();await tick();
    if(kind==="create"){f.get("reminderText").value="Synthetic creation";f.get("reminderDue").value=local(future);f.b.prepare();}
    else f.b.prepareCancel(row);
    const sent=f.b.confirm();assert.equal(committed,1);const signal=f.calls[1].options.signal;
    f.b.close();assert.ok(signal.aborted);assert.equal(f.get("reminderStatus").textContent,"");
    pending(kind==="create"?{id:"created",tool:"reminder.local",arguments:{text:"Synthetic creation"},due_at:future.toISOString(),status:"queued"}:{id:row.id,status:"cancelled"});
    await sent;assert.equal(f.calls.length,2);f.b.open();await tick();
    assert.match(f.get("reminderStatus").textContent,/мог выполнить.*повторно не отправлен/);
    assert.equal(f.get("reminderText").value,"");assert.equal(f.get("reminderDue").value,"");
    await f.b.confirm();assert.equal(committed,1);
  }
});
