/* Private bundled 2-joint GLB subset; CPU linear-blend skinning, actual rotation track.
   No general model import, extensions, URI, arbitrary skin or untrusted asset loader. */
(function(root){"use strict";
const MAX_BYTES=64*1024,VERTICES=470,INDICES=2640,KEYS=5,MAX_DUR=2.401,PIVOT=[-.29,1.375,0];
const exact=(x,keys)=>x&&typeof x==="object"&&!Array.isArray(x)&&Object.keys(x).length===keys.length&&keys.every(k=>Object.hasOwn(x,k));
const need=ok=>{if(!ok)throw Error("Unsupported neutral skin fixture");};
const same=(a,b)=>Array.isArray(a)&&a.length===b.length&&a.every((x,i)=>x===b[i]);
const near=(a,b,e=1e-6)=>typeof a==="number"&&Number.isFinite(a)&&Math.abs(a-b)<=e;
const IDENTITY=[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1];
function parse(raw){
  need(raw instanceof Uint8Array&&raw.byteLength>=28&&raw.byteLength<=MAX_BYTES);
  const v=new DataView(raw.buffer,raw.byteOffset,raw.byteLength);
  need(v.getUint32(0,true)===0x46546c67&&v.getUint32(4,true)===2&&v.getUint32(8,true)===raw.byteLength);
  const n=v.getUint32(12,true),h=20+n;
  need(n>0&&n<=8192&&n%4===0&&h+8<=raw.byteLength&&v.getUint32(16,true)===0x4e4f534a);
  const size=v.getUint32(h,true),start=h+8;
  need(size>0&&size%4===0&&start+size===raw.byteLength&&v.getUint32(h+4,true)===0x004e4942);
  const d=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(raw.subarray(20,h)));
  need(exact(d,["asset","buffers","bufferViews","accessors","meshes","nodes","scenes","scene","skins","animations"])&&exact(d.asset,["version"])&&d.asset.version==="2.0"&&d.scene===0);
  need(Array.isArray(d.buffers)&&d.buffers.length===1&&exact(d.buffers[0],["byteLength"])&&d.buffers[0].byteLength===size);
  need(Array.isArray(d.bufferViews)&&d.bufferViews.length===7&&Array.isArray(d.accessors)&&d.accessors.length===7);
  const layout=[[5126,VERTICES,"VEC3",VERTICES*12],[5123,INDICES,"SCALAR",INDICES*2],[5121,VERTICES,"VEC4",VERTICES*4],
    [5126,VERTICES,"VEC4",VERTICES*16],[5126,2,"MAT4",128],[5126,KEYS,"SCALAR",KEYS*4],[5126,KEYS,"VEC4",KEYS*16]];
  let offset=0;
  for(let k=0;k<layout.length;k++){
    const [component,count,type,length]=layout[k],view=d.bufferViews[k],a=d.accessors[k],fields=["bufferView","componentType","count","type"];
    if(k===0||k===5)fields.push("min","max");
    need(exact(view,["buffer","byteOffset","byteLength"])&&view.buffer===0&&view.byteOffset===offset&&view.byteLength===length&&offset%4===0);
    need(exact(a,fields)&&a.bufferView===k&&a.componentType===component&&a.count===count&&a.type===type);offset+=length;
  }
  need(offset===size);
  need(Array.isArray(d.meshes)&&d.meshes.length===1&&exact(d.meshes[0],["primitives"])&&Array.isArray(d.meshes[0].primitives)&&d.meshes[0].primitives.length===1);
  const p=d.meshes[0].primitives[0];
  need(exact(p,["attributes","indices"])&&p.indices===1&&exact(p.attributes,["POSITION","JOINTS_0","WEIGHTS_0"])&&p.attributes.POSITION===0&&p.attributes.JOINTS_0===2&&p.attributes.WEIGHTS_0===3);
  need(Array.isArray(d.nodes)&&d.nodes.length===3&&exact(d.nodes[0],["mesh","skin"])&&d.nodes[0].mesh===0&&d.nodes[0].skin===0&&
    exact(d.nodes[1],["children"])&&same(d.nodes[1].children,[2])&&exact(d.nodes[2],["translation"])&&same(d.nodes[2].translation,PIVOT));
  need(Array.isArray(d.skins)&&d.skins.length===1&&exact(d.skins[0],["inverseBindMatrices","joints","skeleton"])&&d.skins[0].inverseBindMatrices===4&&same(d.skins[0].joints,[1,2])&&d.skins[0].skeleton===1);
  need(Array.isArray(d.scenes)&&d.scenes.length===1&&exact(d.scenes[0],["nodes"])&&same(d.scenes[0].nodes,[0,1]));
  need(Array.isArray(d.animations)&&d.animations.length===1&&exact(d.animations[0],["samplers","channels"]));
  const anim=d.animations[0];need(Array.isArray(anim.samplers)&&anim.samplers.length===1&&exact(anim.samplers[0],["input","output","interpolation"])&&anim.samplers[0].input===5&&anim.samplers[0].output===6&&anim.samplers[0].interpolation==="LINEAR"&&
    Array.isArray(anim.channels)&&anim.channels.length===1&&exact(anim.channels[0],["sampler","target"])&&anim.channels[0].sampler===0&&exact(anim.channels[0].target,["node","path"])&&anim.channels[0].target.node===2&&anim.channels[0].target.path==="rotation");
  const float=(k,i)=>v.getFloat32(start+d.bufferViews[k].byteOffset+i*4,true);
  const vertices=[],min=[Infinity,Infinity,Infinity],max=[-Infinity,-Infinity,-Infinity],weights=[];
  for(let j=0;j<VERTICES;j++){
    const point=[0,1,2].map(k=>float(0,j*3+k));need(point.every(x=>Number.isFinite(x)&&Math.abs(x)<=3));
    vertices.push(point);point.forEach((x,k)=>{min[k]=Math.min(min[k],x);max[k]=Math.max(max[k],x);});
    const joints=[0,1,2,3].map(k=>v.getUint8(start+d.bufferViews[2].byteOffset+j*4+k));
    need(same(joints,[0,1,0,0]));const w=[0,1,2,3].map(k=>float(3,j*4+k));
    need(w.every(x=>Number.isFinite(x)&&x>=0&&x<=1)&&w[2]===0&&w[3]===0&&near(w[0]+w[1],1));weights.push(w.slice(0,2));
  }
  need(same(d.accessors[0].min,min)&&same(d.accessors[0].max,max)&&weights.some(w=>w[0]===1)&&weights.some(w=>w[1]===1)&&weights.some(w=>w[0]>0&&w[1]>0));
  const indices=Array.from({length:INDICES},(_,j)=>v.getUint16(start+d.bufferViews[1].byteOffset+j*2,true));need(indices.every(k=>k<VERTICES));
  const matrices=[0,1].map(j=>Array.from({length:16},(_,k)=>float(4,j*16+k)));
  const expected=[IDENTITY,[...IDENTITY.slice(0,12),-PIVOT[0],-PIVOT[1],-PIVOT[2],1]];
  need(matrices.every((m,j)=>m.every((x,k)=>near(x,expected[j][k]))));
  const times=Array.from({length:KEYS},(_,i)=>float(5,i));
  need(times[0]===0&&times.every((t,i)=>Number.isFinite(t)&&t>=0&&t<=MAX_DUR&&(i===0||t>times[i-1]))&&near(times.at(-1),2.4)&&same(d.accessors[5].min,[0])&&same(d.accessors[5].max,[times.at(-1)]));
  const quaternions=times.map((_,j)=>[0,1,2,3].map(k=>float(6,j*4+k)));
  need(quaternions.every(q=>q.every(Number.isFinite)&&near(Math.hypot(...q),1)&&near(q[0],0)&&near(q[1],0)&&q[2]<=0&&q[2]>=-.574&&q[3]>=.819));
  need(same(quaternions[0],[0,0,0,1])&&same(quaternions.at(-1),[0,0,0,1])&&quaternions.some(q=>q[2]<-.2));
  return {vertices,indices,weights,matrices,times,quaternions,min,max};
}
function slerp(a,b,t){
  const first=a.map(x=>x/Math.hypot(...a)),second=b.map(x=>x/Math.hypot(...b));
  const dot=Math.max(-1,Math.min(1,first.reduce((sum,x,k)=>sum+x*second[k],0)));
  need(dot>0);
  if(dot>.9995){const r=first.map((x,k)=>x+(second[k]-x)*t),n=Math.hypot(...r);return r.map(x=>x/n);}
  const theta=Math.acos(dot),sin=Math.sin(theta);
  return first.map((x,k)=>(Math.sin((1-t)*theta)*x+Math.sin(t*theta)*second[k])/sin);
}
function geometry(raw){
  const {vertices,indices,weights,matrices,times,quaternions,min,max}=parse(raw);
  const center=min.map((x,k)=>(x+max[k])/2),extent=Math.max(...max.map((x,k)=>x-min[k]));
  need(extent>.01&&extent<=6);
  const apply=(m,p)=>[0,1,2].map(k=>m[k]*p[0]+m[4+k]*p[1]+m[8+k]*p[2]+m[12+k]);
  function flatten(points){
    const mesh=new Float32Array(indices.length*6);
    for(let j=0;j<indices.length;j+=3){
      const ids=indices.slice(j,j+3),[a,b,c]=ids.map(k=>points[k]),u=b.map((x,k)=>x-a[k]),w=c.map((x,k)=>x-a[k]);
      const normal=[u[1]*w[2]-u[2]*w[1],u[2]*w[0]-u[0]*w[2],u[0]*w[1]-u[1]*w[0]],length=Math.hypot(...normal);need(length>1e-8);
      for(let k=0;k<3;k++){
        mesh.set(points[ids[k]].map((x,z)=>(x-center[z])*1.75/extent),6*(j+k));mesh.set(normal.map(x=>x/length),6*(j+k)+3);
      }
    }
    return mesh;
  }
  const mesh=flatten(vertices),duration=times.at(-1);
  // Skin matrices are T(pivot)*R(animated quaternion)*inverseBind for the
  // shoulder, identity*inverseBind for the root. Blend actual weights.
  function pose(progress,unused=0){
    need(typeof progress==="number"&&Number.isFinite(progress)&&progress>=0&&progress<=1&&unused===0);
    if(progress===0||progress===1)return mesh;
    const time=progress*duration;let k=0;while(k<times.length-2&&time>times[k+1])k++;
    const q=slerp(quaternions[k],quaternions[k+1],(time-times[k])/(times[k+1]-times[k]));
    const cos=q[3]*q[3]-q[2]*q[2],sin=2*q[3]*q[2];
    const out=vertices.map((p,j)=>{
      const a=apply(matrices[0],p),b=apply(matrices[1],p),w=weights[j];
      const posed=[cos*b[0]-sin*b[1]+PIVOT[0],sin*b[0]+cos*b[1]+PIVOT[1],b[2]+PIVOT[2]];
      const result=a.map((x,k)=>w[0]*x+w[1]*posed[k]);need(result.every(x=>Number.isFinite(x)&&Math.abs(x)<=3));return result;
    });
    return flatten(out);
  }
  for(const progress of [.125,.25,.375,.5,.625,.75,.875])pose(progress);
  return {mesh,pose,duration,triangles:INDICES/3,height:max[1]-min[1]};
}
class SkinClock{
 constructor({raf,caf,active,reduced,onPose,onStatus,setTimer=root.setTimeout.bind(root),clearTimer=root.clearTimeout.bind(root)}){
   Object.assign(this,{raf,caf,active,reduced,onPose,onStatus,setTimer,clearTimer});this.handle=null;this.timer=null;this.generation=0;this.running=false;
 }
 stop(message="Тест остановлен. Нейтральная поза.",notify=true){
   const was=this.running;this.running=false;this.generation++;if(this.handle!==null)this.caf?.(this.handle);this.handle=null;
   if(this.timer!==null)this.clearTimer(this.timer);this.timer=null;
   if(was&&notify){this.onPose(0);this.onStatus(message);}
 }
 start(){
   if(this.running||!this.active()||this.reduced()||typeof this.raf!=="function")return false;
   this.running=true;const gen=++this.generation;let first=null,last=-Infinity,frames=0;
   const valid=()=>this.running&&this.generation===gen&&this.active()&&!this.reduced();
   const schedule=()=>{if(valid()&&this.handle===null)this.handle=this.raf(frame);};
   const frame=stamp=>{
     if(gen!==this.generation)return;this.handle=null;
     if(!valid()||!Number.isFinite(stamp)){this.stop();return;}
     if(first===null)first=stamp;
     if(stamp-first>=2400){this.stop("Клип завершён. Нейтральная поза.");return;}
     if(frames>=60||stamp<last){this.stop("Лимит кадров теста. Нейтральная поза.");return;}
     if(stamp-last>=45){last=stamp;frames++;const progress=(stamp-first)/2400;this.onPose(progress);if(valid())this.onStatus("Клип GLB · "+((stamp-first)/1000).toFixed(2)+" с");}
     schedule();
   };
   this.timer=this.setTimer(()=>{if(gen===this.generation)this.stop("Лимит времени теста. Нейтральная поза.");},3500);
   this.onStatus("Запуск локального клипа…");schedule();return true;
 }
}
const api={parse,geometry,SkinClock};if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.K01AvatarSkin=api;})(globalThis);
