/* First narrow local GLB renderer; bundled faceless fixture only, no user model intake. */
(function(root){
  "use strict";
  const MAX_BYTES=64*1024,MAX_VERTICES=2048,MAX_INDICES=12000;
  const exact=(obj,keys)=>obj&&typeof obj==="object"&&!Array.isArray(obj)&&Object.keys(obj).length===keys.length&&keys.every(k=>Object.hasOwn(obj,k));
  const require=(v)=>{if(!v)throw Error("Unsupported neutral GLB fixture");};
  const integer=(n,min,max)=>Number.isInteger(n)&&n>=min&&n<=max;
  function geometry(raw){
    require(raw instanceof Uint8Array&&raw.byteLength>=28&&raw.byteLength<=MAX_BYTES);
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
    require(Array.isArray(d.bufferViews)&&d.bufferViews.length===2&&d.bufferViews.every(x=>exact(x,["buffer","byteOffset","byteLength"])&&x.buffer===0));
    require(Array.isArray(d.accessors)&&d.accessors.length===2&&d.accessors.every(x=>exact(x,["bufferView","componentType","count","type"])));
    const [p,i]=d.accessors,[pv,iv]=d.bufferViews;
    require(p.bufferView===0&&p.componentType===5126&&p.type==="VEC3"&&integer(p.count,3,MAX_VERTICES));
    require(i.bufferView===1&&i.componentType===5123&&i.type==="SCALAR"&&integer(i.count,3,MAX_INDICES)&&i.count%3===0);
    require(pv.byteOffset===0&&pv.byteLength===p.count*12&&iv.byteOffset===pv.byteLength&&iv.byteLength===i.count*2&&iv.byteOffset+iv.byteLength===length);
    require(Array.isArray(d.meshes)&&d.meshes.length===1&&exact(d.meshes[0],["primitives"])&&Array.isArray(d.meshes[0].primitives)&&d.meshes[0].primitives.length===1);
    const primitive=d.meshes[0].primitives[0];
    require(exact(primitive,["attributes","indices"])&&exact(primitive.attributes,["POSITION"])&&primitive.attributes.POSITION===0&&primitive.indices===1);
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
    const mesh=new Float32Array(i.count*6);
    for(let j=0;j<i.count;j+=3){
      const ids=[0,1,2].map(k=>v.getUint16(start+iv.byteOffset+(j+k)*2,true));require(ids.every(k=>k<p.count));
      const [a,b,c]=ids.map(k=>vertices[k]);
      const u=b.map((x,k)=>x-a[k]),w=c.map((x,k)=>x-a[k]);
      const normal=[u[1]*w[2]-u[2]*w[1],u[2]*w[0]-u[0]*w[2],u[0]*w[1]-u[1]*w[0]];
      const norm=Math.hypot(...normal);require(norm>1e-8);
      for(let k=0;k<3;k++){
        mesh.set(vertices[ids[k]].map((x,z)=>(x-center[z])*1.75/extent),6*(j+k));
        mesh.set(normal.map(x=>x/norm),6*(j+k)+3);
      }
    }
    return {mesh,triangles:i.count/3,height:max[1]-min[1]};
  }
  const VS=`attribute vec3 aPos;attribute vec3 aNormal;uniform vec2 uAngle;uniform vec2 uAspect;uniform float uZoom;
varying vec3 vNormal;varying vec3 vPos;
vec3 rotate(vec3 p){float cy=cos(uAngle.x),sy=sin(uAngle.x),cx=cos(uAngle.y),sx=sin(uAngle.y);
 vec3 r=vec3(p.x*cy+p.z*sy,p.y,-p.x*sy+p.z*cy);return vec3(r.x,r.y*cx-r.z*sx,r.y*sx+r.z*cx);}
void main(){vec3 r=rotate(aPos);vNormal=rotate(aNormal);vPos=r;gl_Position=vec4(r.xy*3.9*uAspect*uZoom,-r.z,4.8-r.z);}`;
  const FS=`precision mediump float;varying vec3 vNormal;varying vec3 vPos;
void main(){vec3 n=normalize(vNormal);float l=max(0.,dot(n,normalize(vec3(-.6,.8,1.))));
float rim=pow(1.-abs(n.z),2.);vec3 c=vec3(.21,.32,.39)*(0.55+.95*l)+vec3(.04,.40,.65)*rim;
gl_FragColor=vec4(c,1.);}`;
  class Renderer{
    constructor(canvas,fixture){this.canvas=canvas;this.fixture=fixture;this.gpu=null;}
    init(){
      if(this.gpu)return;
      const gl=this.canvas.getContext?.("webgl",{alpha:true,antialias:false,powerPreference:"low-power"});
      if(!gl||gl.isContextLost?.())throw Error("WebGL unavailable");
      const data=geometry(this.fixture());
      const compile=(kind,src)=>{const s=gl.createShader(kind);gl.shaderSource(s,src);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS)){gl.deleteShader(s);throw Error("shader");}return s;};
      let vs,fs,program,buffer;
      try{
        vs=compile(gl.VERTEX_SHADER,VS);fs=compile(gl.FRAGMENT_SHADER,FS);program=gl.createProgram();gl.attachShader(program,vs);gl.attachShader(program,fs);gl.linkProgram(program);
        if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error("program");
        buffer=gl.createBuffer();if(!buffer)throw Error("buffer");gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,data.mesh,gl.STATIC_DRAW);
        const loc={};for(const n of ["aPos","aNormal"])loc[n]=gl.getAttribLocation(program,n);
        for(const n of ["uAngle","uAspect","uZoom"])loc[n]=gl.getUniformLocation(program,n);
        this.gpu={gl,program,buffer,loc,count:data.mesh.length/6};
      }catch(e){if(buffer)gl.deleteBuffer(buffer);if(program)gl.deleteProgram(program);throw e;}
      finally{if(vs)gl.deleteShader(vs);if(fs)gl.deleteShader(fs);}
    }
    draw(camera){
      const w=this.canvas.clientWidth,h=this.canvas.clientHeight;if(!w||!h)return false;
      this.init();const {gl,program,buffer,loc,count}=this.gpu;if(gl.isContextLost?.())throw Error("context lost");
      const dpr=Math.max(.5,Math.min(root.devicePixelRatio||1,1.5,720/w,720/h));
      const width=Math.max(1,Math.round(w*dpr)),height=Math.max(1,Math.round(h*dpr));
      if(this.canvas.width!==width)this.canvas.width=width;if(this.canvas.height!==height)this.canvas.height=height;
      // Reset explicit state after the drawing buffer is resized.
      gl.viewport(0,0,this.canvas.width,this.canvas.height);gl.useProgram(program);gl.enable(gl.DEPTH_TEST);
      gl.clearColor(0,0,0,0);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
      gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
      gl.enableVertexAttribArray(loc.aPos);gl.vertexAttribPointer(loc.aPos,3,gl.FLOAT,false,24,0);
      gl.enableVertexAttribArray(loc.aNormal);gl.vertexAttribPointer(loc.aNormal,3,gl.FLOAT,false,24,12);
      gl.uniform2f(loc.uAngle,camera.yaw*Math.PI/180,camera.pitch*Math.PI/180);
      gl.uniform2f(loc.uAspect,Math.min(w,h)/w,Math.min(w,h)/h);gl.uniform1f(loc.uZoom,Math.max(.7,Math.min(1.8,camera.zoom)));
      gl.drawArrays(gl.TRIANGLES,0,count);return true;
    }
    stop(){
      if(!this.gpu)return;
      const {gl,program,buffer}=this.gpu;try{gl.clearColor(0,0,0,0);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);gl.deleteBuffer(buffer);gl.deleteProgram(program);}catch(_){}
      this.gpu=null;
    }
  }
  const api={geometry,Renderer};
  if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.K01AvatarGLB=api;
})(globalThis);
