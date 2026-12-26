const test=require("node:test");
const assert=require("node:assert/strict");
const {readMp3,MAX_AUDIO_BYTES}=require("../app/voice-output.js");
const bytes=new Uint8Array([73,68,51,0,0,0,0,0,0,0,1,2]);
const response=(chunks,headers={})=>new Response(new ReadableStream({
  start(controller){for(const chunk of chunks)controller.enqueue(chunk);controller.close();}
}),{headers:{"Content-Type":"audio/mpeg",...headers}});
test("bounded MP3 read handles split headers and actual bytes",async()=>{
  const blob=await readMp3(response([bytes.slice(0,2),bytes.slice(2)],{"Content-Length":"12"}));
  assert.equal(blob.type,"audio/mpeg"); assert.deepEqual(new Uint8Array(await blob.arrayBuffer()),bytes);
});
test("reject malformed headers, fake payload, inconsistent and excessive declared/actual size",async()=>{
  const oversized=new Uint8Array(MAX_AUDIO_BYTES);
  for(const r of [
    response([bytes],{"Content-Type":"text/html"}),
    response([bytes],{"Content-Length":"0"}),
    response([bytes],{"Content-Length":String(MAX_AUDIO_BYTES+1)}),
    response([bytes],{"Content-Length":"11"}),
    response([new Uint8Array(10)]),
    response([bytes.slice(0,9)]),
    response([bytes,oversized]),
  ]) await assert.rejects(readMp3(r));
});
test("abort during stream read never returns private audio",async()=>{
  const ctl=new AbortController();
  const stream=new ReadableStream({pull(controller){ctl.abort();controller.enqueue(bytes);controller.close();}});
  await assert.rejects(readMp3(new Response(stream,{headers:{"Content-Type":"audio/mpeg"}}),ctl.signal));
});
