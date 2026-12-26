const test=require("node:test");
const assert=require("node:assert/strict");
const edit=require("../app/memory-edit.js");
const row={id:"x",title:"A\r\nB",content_json:'{\r\n "n":9007199254740993\r\n}',revision:2,updated_at:"2026-12-25T00:00:00Z"};

test("exact raw fields and large integers preserved across textarea normalization",()=>{
  const item=edit.validateRecord(row,"x");
  const p=edit.draft(item,"New title",edit.normalized(row.content_json)).payload;
  assert.equal(p.content_json,row.content_json);
  assert.equal(p.title,"New title");
  assert.equal(edit.draft(item,"A\nB",edit.normalized(row.content_json)).payload.title,row.title);
  assert.equal(edit.draft(item,"A\nB",'{"n":9007199254740994}').payload.content_json,'{"n":9007199254740994}');
});
test("reject malformed fields, overlimit unicode and wrong result revision",()=>{
  for(const data of [{...row,id:"y"},{...row,revision:1.5},{...row,revision:2**53},{...row,content_json:{}},{...row,extra:1},{...row,title:"\ud800"}])
    assert.throws(()=>edit.validateRecord(data,"x"));
  const item=edit.validateRecord(row,"x");
  for(const t of ["", " ", "я".repeat(501), "\ud800"])assert.throws(()=>edit.draft(item,t,"{}"));
  assert.throws(()=>edit.draft(item,"valid","я".repeat(9000)));
  const p=edit.draft(item,"B","{}").payload;
  assert.throws(()=>edit.validateResult({...row,title:"B",content_json:"{}",revision:2,changed:true},item,p));
  assert.equal(edit.validateResult({...row,title:"B",content_json:"{}",revision:3,changed:true},item,p).revision,3);
  assert.equal(edit.validateResult({...row,changed:false},item,edit.draft(item,edit.normalized(row.title),edit.normalized(row.content_json)).payload).changed,false);
});
test("bounded response rejects actual/declared oversize, wrong MIME and invalid UTF8",async()=>{
  const response=(body,headers={})=>new Response(body,{headers:{"Content-Type":"application/json",...headers}});
  assert.equal((await edit.boundedJson(response(JSON.stringify(row)))).content_json,row.content_json);
  await assert.rejects(edit.boundedJson(response("{}",{"Content-Type":"text/plain"})));
  await assert.rejects(edit.boundedJson(response("{}",{"Content-Length":"65537"})));
  await assert.rejects(edit.boundedJson(response("x".repeat(65537))));
  await assert.rejects(edit.boundedJson(response(new Uint8Array([0xff]))));
});
