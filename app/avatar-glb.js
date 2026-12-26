/* First narrow local GLB renderer; bundled faceless fixture only, no user model intake. */
(function(root){
  "use strict";
  const MAX_BYTES=64*1024,MAX_VERTICES=2048,MAX_INDICES=12000;
  const exact=(obj,keys)=>obj&&typeof obj==="object"&&!Array.isArray(obj)&&Object.keys(obj).length===keys.length&&keys.every(k=>Object.hasOwn(obj,k));
  const require=(v)=>{if(!v)throw Error("Unsupported neutral GLB fixture");};
  const integer=(n,min,max)=>Number.isInteger(n)&&n>=min&&n<=max;
  function geometry(raw,morph=false){
    require(typeof morph==="boolean"&&raw instanceof Uint8Array&&raw.byteLength>=28&&raw.byteLength<=MAX_BYTES);
    const v=new DataView(raw.buffer,raw.byteOffset,raw.byteLength);
    require(v.getUint32(0,true)===0x46546c67&&v.getUint32(4,true)===2&&v.getUint32(8,true)===raw.byteLength);
    const n=v.getUint32(12,true),binHeader=20+n;
    require(n>0&&n<=8192&&n%4===0&&binHeader+8<=raw.byteLength&&v.getUint32(16,true)===0x4e4f534a);
    const m=v.getUint32(binHeader,true),start=binHeader+8;
    require(m>0&&m%4===0&&start+m===raw.byteLength&&v.getUint32(binHeader+4,true)===0x004e4942);
    const d=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(raw.subarray(20,binHeader)));
    require(exact(d,["asset","buffers","bufferViews","accessors","meshes","nodes","scenes","scene"]));
    require(exact(d.asset,["version"])&&d.asset.version==="2.0"&&d.scene===0);
    require(Array.isArray(d.buffers)&&d.buffers.length===1&&exact(d.buffers[0],["byteLength"])&&integer(d.buffers[0].byteLength,m-3,m));
    const length=d.buffers[0].byteLength;
    for(let i=length;i<m;i++)require(raw[start+i]===0);
    require(Array.isArray(d.bufferViews)&&d.bufferViews.length===(morph?4:2)&&d.bufferViews.every(x=>exact(x,["buffer","byteOffset","byteLength"])&&x.buffer===0));
    require(Array.isArray(d.accessors)&&d.accessors.length===(morph?4:2)&&d.accessors.every(x=>exact(x,["bufferView","componentType","count","type"])));
    const [p,i]=d.accessors,[pv,iv]=d.bufferViews;
    require(p.bufferView===0&&p.componentType===5126&&p.type==="VEC3"&&integer(p.count,3,MAX_VERTICES));
    require(i.bufferView===1&&i.componentType===5123&&i.type==="SCALAR"&&integer(i.count,3,MAX_INDICES)&&i.count%3===0);
    require(pv.byteOffset===0&&pv.byteLength===p.count*12&&iv.byteOffset===pv.byteLength&&iv.byteLength===i.count*2);
    let offset=iv.byteOffset+iv.byteLength;
    if(morph)for(let k=2;k<4;k++){
      const a=d.accessors[k],view=d.bufferViews[k];
      require(a.bufferView===k&&a.componentType===5126&&a.type==="VEC3"&&a.count===p.count&&
        view.byteOffset===offset&&view.byteLength===p.count*12&&offset%4===0);
      offset+=view.byteLength;
    }
    require(offset===length);
    require(Array.isArray(d.meshes)&&d.meshes.length===1&&exact(d.meshes[0],morph?["primitives","weights","extras"]:["primitives"])&&Array.isArray(d.meshes[0].primitives)&&d.meshes[0].primitives.length===1);
    const primitive=d.meshes[0].primitives[0];
    require(exact(primitive,morph?["attributes","indices","targets"]:["attributes","indices"])&&exact(primitive.attributes,["POSITION"])&&primitive.attributes.POSITION===0&&primitive.indices===1);
    if(morph){
      const mesh=d.meshes[0];
      require(Array.isArray(mesh.weights)&&mesh.weights.length===2&&mesh.weights.every(w=>w===0)&&
        exact(mesh.extras,["targetNames"])&&Array.isArray(mesh.extras.targetNames)&&mesh.extras.targetNames.length===2&&
        mesh.extras.targetNames[0]==="testArm"&&mesh.extras.targetNames[1]==="testJaw"&&
        Array.isArray(primitive.targets)&&primitive.targets.length===2&&primitive.targets.every((t,k)=>exact(t,["POSITION"])&&t.POSITION===k+2));
    }
    require(Array.isArray(d.nodes)&&d.nodes.length===1&&exact(d.nodes[0],["mesh"])&&d.nodes[0].mesh===0);
    require(Array.isArray(d.scenes)&&d.scenes.length===1&&exact(d.scenes[0],["nodes"])&&Array.isArray(d.scenes[0].nodes)&&d.scenes[0].nodes.length===1&&d.scenes[0].nodes[0]===0);
    const vertices=[],min=[Infinity,Infinity,Infinity],max=[-Infinity,-Infinity,-Infinity];
    for(let j=0;j<p.count;j++){
      const point=[0,1,2].map(k=>v.getFloat32(start+j*12+k*4,true));
      require(point.every(x=>Number.isFinite(x)&&Math.abs(x)<=3));
      vertices.push(point);
      point.forEach((x,k)=>{min[k]=Math.min(min[k],x);max[k]=Math.max(max[k],x);});
    }
    const center=min.map((x,k)=>(x+max[k])/2),extent=Math.max(...max.map((x,k)=>x-min[k]));
    require(extent>.01&&extent<=6);
    const indices=Array.from({length:i.count},(_,j)=>v.getUint16(start+iv.byteOffset+j*2,true));
    require(indices.every(k=>k<p.count));
    const targets=morph?[2,3].map(k=>Array.from({length:p.count},(_,j)=>{
      const point=[0,1,2].map(z=>v.getFloat32(start+d.bufferViews[k].byteOffset+j*12+z*4,true));
      require(point.every(x=>Number.isFinite(x)&&Math.abs(x)<=.8));return point;
    })):[];
    if(morph){
      require(targets.every(t=>t.some(p=>p.some(x=>x!==0))));
      for(let j=0;j<p.count;j++)for(let k=0;k<3;k++)
        require(Math.abs(vertices[j][k])+Math.abs(targets[0][j][k])+Math.abs(targets[1][j][k])<=3);
    }
    function flatten(points){
      const mesh=new Float32Array(i.count*6);
      for(let j=0;j<i.count;j+=3){
        const ids=indices.slice(j,j+3),[a,b,c]=ids.map(k=>points[k]);
        const u=b.map((x,k)=>x-a[k]),w=c.map((x,k)=>x-a[k]);
        const normal=[u[1]*w[2]-u[2]*w[1],u[2]*w[0]-u[0]*w[2],u[0]*w[1]-u[1]*w[0]];
        const norm=Math.hypot(...normal);require(norm>1e-8);
        for(let k=0;k<3;k++){
          mesh.set(points[ids[k]].map((x,z)=>(x-center[z])*1.75/extent),6*(j+k));
          mesh.set(normal.map(x=>x/norm),6*(j+k)+3);
        }
      }
      return mesh;
    }
    const mesh=flatten(vertices);
    function pose(arm,jaw){
      require(morph&&[arm,jaw].every(w=>typeof w==="number"&&Number.isFinite(w)&&w>=0&&w<=1));
      if(arm===0&&jaw===0)return mesh;
      const points=vertices.map((point,j)=>point.map((x,k)=>x+targets[0][j][k]*arm+targets[1][j][k]*jaw));
      return flatten(points);
    }
    if(morph){pose(1,0);pose(0,1);pose(1,1);}
    return {mesh,triangles:i.count/3,height:max[1]-min[1],...(morph?{pose}:{} )};
  }

  // Small offline room set; geometry only, no screen content or external assets.
  function roomGeometry(){
    const buffer=[],groups=[];
    const quad=(a,b,c,d,normal)=>{for(const p of [a,b,c,a,c,d])buffer.push(...p,...normal);};
    const box=(x,y,z,sx,sy,sz)=>{
      const [a,b,c]=[x-sx/2,y-sy/2,z-sz/2],[d,e,f]=[x+sx/2,y+sy/2,z+sz/2];
      quad([a,b,f],[d,b,f],[d,e,f],[a,e,f],[0,0,1]);
      quad([d,b,c],[a,b,c],[a,e,c],[d,e,c],[0,0,-1]);
      quad([d,b,f],[d,b,c],[d,e,c],[d,e,f],[1,0,0]);
      quad([a,b,c],[a,b,f],[a,e,f],[a,e,c],[-1,0,0]);
      quad([a,e,f],[d,e,f],[d,e,c],[a,e,c],[0,1,0]);
      quad([a,b,c],[d,b,c],[d,b,f],[a,b,f],[0,-1,0]);
    };
    const group=(name,tint,glow,face,build)=>{
      const first=buffer.length/6;build();
      groups.push({name,tint,glow,face,first,count:buffer.length/6-first});
    };
    group("floor",[.065,.105,.15],0,null,()=>box(0,-.965,0,3.10,.14,2.50));
    group("deck",[.10,.17,.22],0,null,()=>box(0,-.882,0,2.95,.025,2.35));
    group("floor-light",[.10,.63,.94],.88,null,()=>{
      box(0,-.858,1.10,2.91,.013,.028);box(1.43,-.858,0,.026,.013,2.22);box(-1.43,-.858,0,.026,.013,2.22);
    });
    group("back-wall",[.08,.14,.21],0,[0,0,1],()=>quad([-1.53,-.87,-1.18],[1.53,-.87,-1.18],[1.53,1.18,-1.18],[-1.53,1.18,-1.18],[0,0,1]));
    group("back-light",[.055,.46,.74],.8,[0,0,1],()=>{
      box(0,1.04,-1.155,3.03,.024,.035);
      box(1.30,.12,-1.154,.025,1.82,.035);box(-1.30,.12,-1.154,.025,1.82,.035);
    });
    group("side-wall",[.075,.115,.17],0,[1,0,0],()=>quad([-1.53,-.87,1.10],[-1.53,-.87,-1.18],[-1.53,1.18,-1.18],[-1.53,1.18,1.10],[1,0,0]));
    group("side-light",[.055,.42,.70],.75,[1,0,0],()=>box(-1.51,1.04,-.04,.024,.024,2.24));
    group("desk",[.13,.19,.25],0,null,()=>{
      box(.63,-.17,-.76,1.58,.09,.66);
      for(const x of [-.04,1.29])for(const z of [-1.0,-.52])box(x,-.54,z,.075,.65,.075);
    });
    group("desk-light",[.10,.55,.88],.82,null,()=>box(.63,-.18,-.425,1.44,.024,.021));
    group("screen-frame",[.035,.065,.09],0,null,()=>{
      for(const x of [.20,1.02]){box(x,.26,-.98,.70,.48,.075);box(x,-.015,-.98,.07,.22,.07);box(x,-.11,-.94,.26,.04,.22);}
    });
    group("screen-glow",[.055,.40,.66],.78,[0,0,1],()=>{
      for(const x of [.20,1.02])box(x,.26,-.934,.63,.40,.009);
    });
    group("screen-line",[.17,.77,.94],.9,[0,0,1],()=>{
      // Abstract, fixed trim bands, not simulated telemetry or live data.
      for(const x of [.20,1.02])for(const y of [.12,.22,.32,.40])box(x,y,-.927,.54,.009,.006);
    });
    return {mesh:new Float32Array(buffer),groups,triangles:buffer.length/18};
  }
  function roomGroupVisible(group,camera){
    if(!group.face)return true;
    const yaw=camera.yaw*Math.PI/180,pitch=camera.pitch*Math.PI/180;
    const [x,y,z]=group.face,depth=(-x*Math.sin(yaw)+z*Math.cos(yaw))*Math.cos(pitch)+y*Math.sin(pitch);
    return depth>.04;
  }

  const VS=`attribute vec3 aPos;attribute vec3 aNormal;uniform vec2 uAngle;uniform vec2 uAspect;uniform float uZoom;
varying vec3 vNormal;varying vec3 vPos;
vec3 rotate(vec3 p){float cy=cos(uAngle.x),sy=sin(uAngle.x),cx=cos(uAngle.y),sx=sin(uAngle.y);
 vec3 r=vec3(p.x*cy+p.z*sy,p.y,-p.x*sy+p.z*cy);return vec3(r.x,r.y*cx-r.z*sx,r.y*sx+r.z*cx);}
void main(){vec3 r=rotate(aPos);vNormal=rotate(aNormal);vPos=r;gl_Position=vec4(r.xy*3.9*uAspect*uZoom,-r.z,4.8-r.z);}`;
  const FS=`precision mediump float;varying vec3 vNormal;varying vec3 vPos;uniform vec3 uTint;uniform float uGlow;uniform float uRim;
void main(){vec3 n=normalize(vNormal);float l=max(0.,dot(n,normalize(vec3(-.6,.8,1.))));
float rim=pow(1.-abs(n.z),2.);vec3 c=mix(uTint*(0.55+.95*l)+vec3(.04,.40,.65)*rim*uRim,uTint,uGlow);
gl_FragColor=vec4(c,1.);}`;
  class Renderer{
    constructor(canvas,fixture,morph=false,skin=false){this.canvas=canvas;this.fixture=fixture;this.morph=morph;this.skin=skin;this.gpu=null;}
    setFixture(fixture,morph=false,skin=false){this.stop();this.fixture=fixture;this.morph=morph;this.skin=skin;}
    init(){
      if(this.gpu)return;
      const gl=this.canvas.getContext?.("webgl",{alpha:true,antialias:false,powerPreference:"low-power"});
      if(!gl||gl.isContextLost?.())throw Error("WebGL unavailable");
      require(typeof this.skin==="boolean"&&typeof this.morph==="boolean"&&!(this.skin&&this.morph));
      const data=this.skin?root.K01AvatarSkin.geometry(this.fixture()):geometry(this.fixture(),this.morph);
      const compile=(kind,src)=>{const s=gl.createShader(kind);gl.shaderSource(s,src);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS)){gl.deleteShader(s);throw Error("shader");}return s;};
      let vs,fs,program,buffer;
      try{
        vs=compile(gl.VERTEX_SHADER,VS);fs=compile(gl.FRAGMENT_SHADER,FS);program=gl.createProgram();gl.attachShader(program,vs);gl.attachShader(program,fs);gl.linkProgram(program);
        if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error("program");
        buffer=gl.createBuffer();if(!buffer)throw Error("buffer");gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,data.mesh,this.morph||this.skin?gl.DYNAMIC_DRAW:gl.STATIC_DRAW);
        const loc={};for(const n of ["aPos","aNormal"])loc[n]=gl.getAttribLocation(program,n);
        for(const n of ["uAngle","uAspect","uZoom","uTint","uGlow","uRim"])loc[n]=gl.getUniformLocation(program,n);
        this.gpu={gl,program,buffer,loc,count:data.mesh.length/6,data,lastPose:[0,0],room:null};
      }catch(e){if(buffer)gl.deleteBuffer(buffer);if(program)gl.deleteProgram(program);throw e;}
      finally{if(vs)gl.deleteShader(vs);if(fs)gl.deleteShader(fs);}
    }
    roomBuffer(){
      const gpu=this.gpu;if(gpu.room)return gpu.room;
      const {gl}=gpu,data=roomGeometry(),buffer=gl.createBuffer();if(!buffer)throw Error("room buffer");
      try{gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,data.mesh,gl.STATIC_DRAW);}
      catch(error){gl.deleteBuffer(buffer);throw error;}
      gpu.room={buffer,groups:data.groups};return gpu.room;
    }
    dropRoom(){
      if(this.gpu?.room){this.gpu.gl.deleteBuffer(this.gpu.room.buffer);this.gpu.room=null;}
    }
    draw(camera,pose=[0,0],room=false){
      const w=this.canvas.clientWidth,h=this.canvas.clientHeight;if(!w||!h)return false;
      this.init();const {gl,program,buffer,loc,count,data,lastPose}=this.gpu;if(gl.isContextLost?.())throw Error("context lost");
      const dpr=Math.max(.5,Math.min(root.devicePixelRatio||1,1.5,720/w,720/h));
      const width=Math.max(1,Math.round(w*dpr)),height=Math.max(1,Math.round(h*dpr));
      if(this.canvas.width!==width)this.canvas.width=width;if(this.canvas.height!==height)this.canvas.height=height;
      // Reset explicit state after the drawing buffer is resized.
      gl.viewport(0,0,this.canvas.width,this.canvas.height);gl.useProgram(program);gl.enable(gl.DEPTH_TEST);
      gl.clearColor(0,0,0,0);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
      const bind=b=>{
        gl.bindBuffer(gl.ARRAY_BUFFER,b);
        gl.enableVertexAttribArray(loc.aPos);gl.vertexAttribPointer(loc.aPos,3,gl.FLOAT,false,24,0);
        gl.enableVertexAttribArray(loc.aNormal);gl.vertexAttribPointer(loc.aNormal,3,gl.FLOAT,false,24,12);
      };
      const material=(tint,glow,rim)=>{gl.uniform3fv(loc.uTint,tint);gl.uniform1f(loc.uGlow,glow);gl.uniform1f(loc.uRim,rim);};
      gl.uniform2f(loc.uAngle,camera.yaw*Math.PI/180,camera.pitch*Math.PI/180);
      gl.uniform2f(loc.uAspect,Math.min(w,h)/w,Math.min(w,h)/h);
      gl.uniform1f(loc.uZoom,Math.max(.7,Math.min(1.8,camera.zoom))*(room ? .64 : 1));
      if(room){const studio=this.roomBuffer();bind(studio.buffer);
        for(const group of studio.groups)if(roomGroupVisible(group,camera)){material(group.tint,group.glow,.12);gl.drawArrays(gl.TRIANGLES,group.first,group.count);}
      }else this.dropRoom();
      bind(buffer);
      if(this.morph||this.skin){
        require(Array.isArray(pose)&&pose.length===2&&pose.every(w=>typeof w==="number"&&Number.isFinite(w)&&w>=0&&w<=1)&&(!this.skin||pose[1]===0));
        if(pose[0]!==lastPose[0]||pose[1]!==lastPose[1]){
          gl.bufferSubData(gl.ARRAY_BUFFER,0,data.pose(...pose));this.gpu.lastPose=pose.slice();
        }
      }
      material([.21,.32,.39],0,1);
      gl.drawArrays(gl.TRIANGLES,0,count);return true;
    }
    stop(){
      if(!this.gpu)return;
      const {gl,program,buffer}=this.gpu;try{gl.clearColor(0,0,0,0);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);this.dropRoom();gl.deleteBuffer(buffer);gl.deleteProgram(program);}catch(_){}
      this.gpu=null;
    }
  }
  const api={geometry,roomGeometry,roomGroupVisible,Renderer};
  if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.K01AvatarGLB=api;
})(globalThis);
