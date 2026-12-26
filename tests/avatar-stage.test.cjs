const test=require("node:test");
const assert=require("node:assert/strict");
const {OrbitCamera,stageState,appearanceScene}=require("../app/avatar-stage.js");

test("orbit camera wraps 360 degrees, clamps pitch and zoom",()=>{
  const c=new OrbitCamera();c.rotate(400,200);
  assert.deepEqual(c.snapshot(),{yaw:40,pitch:45,zoom:1});
  c.rotate(-80,-200);c.scale(9);
  assert.deepEqual(c.snapshot(),{yaw:320,pitch:-45,zoom:1.8});
  c.scale(0.01);c.rotate(NaN,0);assert.equal(c.snapshot().zoom,0.8);
  c.reset();assert.deepEqual(c.snapshot(),{yaw:0,pitch:0,zoom:1});
});
test("one finger rotates, two fingers pinch, cancelled and extra pointers cannot change state",()=>{
  const c=new OrbitCamera();assert.equal(c.down(1,0,0),true);c.move(1,100,10);
  assert.equal(c.snapshot().yaw,120);
  assert.equal(c.down(2,200,10),true);assert.equal(c.down(3,10,10),false);
  c.move(2,250,10);assert.equal(c.snapshot().zoom,1.5);
  c.clearPointers();c.move(1,1000,1000);assert.equal(c.snapshot().yaw,120);
  assert.equal(c.down(2,0,0),true);c.up(2);c.move(2,10,10);assert.equal(c.snapshot().yaw,120);
});
test("display state reflects actual activity only, hidden stage paused",()=>{
  assert.equal(stageState({visible:false,recording:true,playing:true,pending:true}),"paused");
  assert.equal(stageState({visible:true,recording:true,playing:true,pending:true}),"listening");
  assert.equal(stageState({visible:true,playing:true,pending:true}),"speaking");
  assert.equal(stageState({visible:true,pending:true}),"thinking");
  assert.equal(stageState({visible:true}),"idle");
});

test("appearance resolves only allowlisted scenery and exact opt-in activity",()=>{
  assert.equal(appearanceScene({manual:"studio",automatic:false,state:"thinking"}),"studio");
  assert.equal(appearanceScene({manual:"studio",automatic:true,state:"thinking"}),"focus");
  for(const state of ["listening","speaking"])assert.equal(appearanceScene({manual:"studio",automatic:true,state}),"dialogue");
  for(const state of ["paused","idle","made-up-emotion"])assert.equal(appearanceScene({manual:"studio",automatic:true,state}),"studio");
  assert.equal(appearanceScene({manual:"__proto__",automatic:"true",state:"speaking"}),"neutral");
});
