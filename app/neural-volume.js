/* Local procedural 3D memory illustration. No anatomical or neural-computation claims. */
(function(root){
  "use strict";
  const PI=Math.PI, TAU=2*PI, clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
  const CENTERS=Object.freeze({
    people:[-.66,.24,.63],projects:[.65,.24,.63],tasks:[-.65,.30,-.20],
    ideas:[.65,.30,-.20],knowledge:[-.60,-.30,-.66],notes:[.60,-.30,-.66]
  });
  const KEYS=Object.keys(CENTERS);
  const MAX_PER_AREA=24;
  function random(index,offset){const v=Math.sin((index+1)*127.1+offset*311.7)*43758.5453;return v-Math.floor(v);}
  function point(center,radius,index,seed){
    const phi=TAU*random(index,seed),z=2*random(index,seed+1)-1;
    const r=radius*Math.cbrt(random(index,seed+2)),q=Math.sqrt(1-z*z);
    return [center[0]+r*q*Math.cos(phi),center[1]+r*z,center[2]+r*q*Math.sin(phi)];
  }
  function shell(){
    const triangles=[],lines=[];
    const vertex=(p,c,size=1)=>[...p,...c,size];
    function surface(center,axes,ridges){
      const lat=18,lon=32,grid=[];
      for(let j=0;j<=lat;j++){
        const t=PI*j/lat;
        const row=[];
        for(let i=0;i<lon;i++){
          const a=TAU*i/lon;
          const fold=1+ridges*(Math.sin(9*a+2.7*Math.sin(5*t))*Math.sin(7*t)+.45*Math.cos(13*a-6*t));
          row.push([center[0]+axes[0]*Math.sin(t)*Math.cos(a)*fold,
            center[1]+axes[1]*Math.cos(t)*fold,
            center[2]+axes[2]*Math.sin(t)*Math.sin(a)*fold]);
        }grid.push(row);
      }
      for(let j=0;j<lat;j++)for(let i=0;i<lon;i++){
        const k=(i+1)%lon,a=grid[j][i],b=grid[j][k],c=grid[j+1][i],d=grid[j+1][k];
        const shade=.025+.025*Math.abs(Math.sin(j*.7+i*.22));
        const tint=[.12,.62,.94,shade],rim=[.16,.65,.92,.13];
        for(const p of [a,b,c,b,d,c])triangles.push(...vertex(p,tint));
        if(j%2===0)for(const p of [a,b])lines.push(...vertex(p,rim));
        if(i%3===0)for(const p of [a,c])lines.push(...vertex(p,rim));
      }
    }
    function hemisphere(side){
      const lat=26,lon=38,grid=[];
      for(let j=0;j<=lat;j++){
        const t=PI*j/lat,row=[];
        for(let i=0;i<=lon;i++){
          const a=PI*i/lon,st=Math.sin(t),s=Math.sin(a);
          // Hemispheres meet at a narrow longitudinal fissure rather than two detached spheres.
          const ripple=1+.07*(Math.sin(11*a+3*Math.sin(5*t))*Math.sin(8*t)+.55*Math.cos(17*a-7*t));
          const width=1.02*(1-.10*Math.cos(a));
          row.push([side*(.04+width*st*s*ripple),
            .12+.84*Math.cos(t)*ripple-.06*st*Math.cos(a),
            (1.14*st*Math.cos(a)+.03)*ripple]);
        }grid.push(row);
      }
      for(let j=0;j<lat;j++)for(let i=0;i<lon;i++){
        const a=grid[j][i],b=grid[j][i+1],c=grid[j+1][i],d=grid[j+1][i+1];
        const shade=.045+.033*Math.abs(Math.sin(j*.72+i*.32)),tint=[.11,.54,.87,shade],rim=[.20,.72,.95,.15];
        for(const p of [a,b,c,b,d,c])triangles.push(...vertex(p,tint));
        if(j%2===0)for(const p of [a,b])lines.push(...vertex(p,rim));
        if(i%4===0)for(const p of [a,c])lines.push(...vertex(p,rim));
      }
    }
    hemisphere(-1);hemisphere(1);
    surface([0,-.52,-.65],[.63,.32,.49],.045);
    surface([0,-.71,-.25],[.16,.41,.19],.015);
    return {triangles:new Float32Array(triangles),lines:new Float32Array(lines)};
  }
  function countPoints(n){return Number.isSafeInteger(n)&&n>0?Math.min(MAX_PER_AREA,n):0;}
  function buildClusters(map){
    const clusters=[],edges=[];
    for(const [i,key] of KEYS.entries()){
      const node=map?.nodes?.find(n=>n.key===key),count=map?.status==="loaded"&&Number.isSafeInteger(node?.count)?Math.max(0,node.count):null;
      const center=CENTERS[key],radius=.19+.12*Math.log1p(Math.min(count||0,1500))/Math.log(1501);
      const points=Array.from({length:countPoints(count)},(_,j)=>point(center,radius,j,i*7+1));
      const color=node?.matches>0?[.5,1,.65,1]:node?.saved?[.9,1,.6,1]:node?.selected?[1,.75,.32,1]:[.22,.84,1,.88];
      const cluster={key,center,count,points,color,selected:!!node?.selected,highlight:node?.matches>0};
      clusters.push(cluster);
      for(let j=0;j<points.length;j++)edges.push({a:j===0?center:points[j-1],b:points[j],seed:i*31+j,color});
    }
    // Only decorative intra-category connections. No implied semantic relationship.
    return {clusters,edges};
  }
  const MAX_FOLDER_NODES=10;
  function buildFolderScene(folders,entries,selected=null,relations=[]){
    if(![folders,entries].every(n=>Number.isSafeInteger(n)&&n>=0&&n<=MAX_FOLDER_NODES))throw Error("Invalid folder graph");
    const center=[0,0,0],clusters=[{key:null,center,count:null,points:[],color:[.5,.7,1,1]}],edges=[];
    for(const [kind,count,side,color] of [["folder",folders,-1,[.95,.72,.24,1]],["entry",entries,1,[.22,.84,1,1]]]){
      for(let index=0;index<count;index++){
        const a=index*TAU/Math.max(1,count),key=kind+":"+index;
        const p=[side*(.66+.22*Math.cos(a)),.63*Math.sin(a),.58*Math.cos(a)];
        const c=selected===key?[.75,1,.65,1]:color;
        clusters.push({key,center:p,count:1,points:[],color:c,selected:selected===key});
        edges.push({a:center,b:p,seed:index,color:c,kind:"containment"});
      }
    }
    if(!Array.isArray(relations)||relations.length>Math.max(0,entries-1))throw Error("Invalid record relations");
    const seen=new Set(),nodes=new Map(clusters.filter(n=>n.key?.startsWith("entry:")).map(n=>[n.key,n]));
    for(const pair of relations){
      if(!Array.isArray(pair)||pair.length!==2||pair[0]!==selected||!nodes.has(pair[0])||!nodes.has(pair[1])||pair[0]===pair[1]||seen.has(pair[1]))throw Error("Invalid record relation");
      seen.add(pair[1]);edges.push({a:nodes.get(pair[0]).center,b:nodes.get(pair[1]).center,color:[.86,.42,1,1],kind:"relation",seed:0});
    }
    return {clusters,edges,folderGraph:true};
  }
  function project(p,camera,width,height){
    const y=camera.yaw*PI/180, x=camera.pitch*PI/180;
    const a=p[0]-camera.focus[0],b=p[1]-camera.focus[1],c=p[2]-camera.focus[2];
    const rx=a*Math.cos(y)+c*Math.sin(y),rz=-a*Math.sin(y)+c*Math.cos(y);
    const ry=b*Math.cos(x)-rz*Math.sin(x),z=b*Math.sin(x)+rz*Math.cos(x);
    const scale=3.9/(4.8-z)*camera.zoom*Math.min(width,height)*.36;
    return {x:width/2+rx*scale,y:height/2-ry*scale,z};
  }
  function pick(scene,camera,w,h,x,y){
    if(!scene||!Number.isFinite(x)||!Number.isFinite(y))return null;
    const hits=scene.clusters.filter(c=>c.count!==null).map(c=>{
      const p=project(c.center,camera,w,h);return {key:c.key,d:Math.hypot(p.x-x,p.y-y),z:p.z};
    }).filter(p=>p.d<=(scene.folderGraph?Math.max(12,Math.min(w,h)*.047):Math.max(20,Math.min(w,h)*.075)));
    hits.sort((a,b)=>a.d-b.d||b.z-a.z);
    return hits[0]?.key||null;
  }
  function geometry(scene,time,animate){
    const dots=[],links=[],pulses=[];
    for(const c of scene.clusters){
      const tint=c.count===null?[.26,.42,.55,.13]:c.count===0?[.25,.56,.7,.35]:c.color;
      dots.push(...c.center,...tint,c.selected||c.highlight?25:18);
      for(const p of c.points)dots.push(...p,...tint,8);
    }
    for(const e of scene.edges){
      const col=[...e.color.slice(0,3),e.kind==="relation" ? .86 : .25];
      links.push(...e.a,...col,1,...e.b,...col,1);
      if(animate&&e.kind!=="relation"){
        const t=(time*.00028+random(e.seed,7))%1;
        pulses.push(...e.a.map((v,i)=>v+(e.b[i]-v)*t),1,.95,.6,.92,9);
      }
    }
    return {dots:new Float32Array(dots),links:new Float32Array(links),pulses:new Float32Array(pulses)};
  }
  const VS=`attribute vec3 aPos; attribute vec4 aColor; attribute float aSize;
uniform vec2 uAngle; uniform vec2 uAspect; uniform vec3 uFocus; uniform float uZoom; uniform float uPixel;
varying vec4 vColor;
void main(){
 vec3 p=aPos-uFocus; float cy=cos(uAngle.x),sy=sin(uAngle.x),cx=cos(uAngle.y),sx=sin(uAngle.y);
 vec3 r=vec3(p.x*cy+p.z*sy,p.y,-p.x*sy+p.z*cy);
 r=vec3(r.x,r.y*cx-r.z*sx,r.y*sx+r.z*cx);
 float f=3.9/(4.8-r.z)*0.72*uZoom;
 gl_Position=vec4(r.xy*f*uAspect,0.0,1.0);gl_PointSize=aSize*uPixel;vColor=aColor;
}`;
  const FS=`precision mediump float; varying vec4 vColor; uniform bool uPoint;
void main(){float a=vColor.a;if(uPoint){float r=length(gl_PointCoord-vec2(.5))*2.;if(r>1.)discard;a*=pow(1.-r,1.6);a+=.18*max(0.,1.-r*4.);}gl_FragColor=vec4(vColor.rgb,a);}`;
  class Renderer {
    constructor(canvas,{raf,caf,reduced,onFailure}={}){
      this.canvas=canvas;this.raf=raf;this.caf=caf;this.reduced=reduced||(()=>true);this.onFailure=onFailure||(()=>{});
      this.handle=null;this.active=false;this.last=-Infinity;this.camera={yaw:-38,pitch:20,zoom:1,focus:[0,0,0]};
      this.target=[0,0,0];this.targetZoom=1;this.scene=null;this.animate=false;this.gpu=null;
      this.frame=t=>{this.handle=null;if(!this.active)return;try{if(t-this.last>=45){this.last=t;this.draw(t);}this.schedule();}catch(_){this.fail();}};
    }
    init(){
      if(this.gpu)return true;
      const gl=this.canvas.getContext?.("webgl",{alpha:true,antialias:false,preserveDrawingBuffer:false,powerPreference:"low-power"});
      if(!gl||gl.isContextLost?.())return false;
      const compile=(kind,src)=>{const s=gl.createShader(kind);gl.shaderSource(s,src);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS)){gl.deleteShader(s);throw Error("shader");}return s;};
      let vs,fs,program,buffer,staticBuffers=[];
      try{
        vs=compile(gl.VERTEX_SHADER,VS);fs=compile(gl.FRAGMENT_SHADER,FS);program=gl.createProgram();gl.attachShader(program,vs);gl.attachShader(program,fs);gl.linkProgram(program);
        if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error("program");
        buffer=gl.createBuffer();if(!buffer)throw Error("buffer");
        gl.useProgram(program);gl.enable(gl.BLEND);gl.blendFunc(gl.SRC_ALPHA,gl.ONE);gl.disable(gl.DEPTH_TEST);
        const loc={};for(const n of ["aPos","aColor","aSize"])loc[n]=gl.getAttribLocation(program,n);
        for(const n of ["uAngle","uAspect","uFocus","uZoom","uPixel","uPoint"])loc[n]=gl.getUniformLocation(program,n);
        const mesh=this.scene?.folderGraph?null:shell();
        for(const [vertices,mode] of mesh?[[mesh.triangles,gl.TRIANGLES],[mesh.lines,gl.LINES]]:[]){
          const b=gl.createBuffer();if(!b)throw Error("mesh buffer");
          staticBuffers.push({buffer:b,count:vertices.length/8,mode});
          gl.bindBuffer(gl.ARRAY_BUFFER,b);gl.bufferData(gl.ARRAY_BUFFER,vertices,gl.STATIC_DRAW);
        }
        this.gpu={gl,program,buffer,loc,staticBuffers};
        return true;
      }catch(e){for(const b of staticBuffers)gl.deleteBuffer(b.buffer);if(buffer)gl.deleteBuffer(buffer);if(program)gl.deleteProgram(program);throw e;}
      finally{if(vs)gl.deleteShader(vs);if(fs)gl.deleteShader(fs);}
    }
    set(map,{animate=true}={}){
      this.scene=buildClusters(map);this.animate=animate;
      const chosen=this.scene.clusters.find(c=>c.selected&&c.count!==null);
      const key=chosen?.key||null;
      if(key!==this.focusKey){this.focusKey=key;this.target=chosen?[...chosen.center]:[0,0,0];this.targetZoom=chosen?1.55:1;}
      if(!this.active){this.active=true;this.last=-Infinity;}
      this.draw(0);this.schedule();
    }
    setFolderGraph(folders,entries,selected=null,relations=[]){
      this.scene=buildFolderScene(folders,entries,selected,relations);this.animate=false;this.focusKey=null;
      this.target=[0,0,0];this.camera.focus=[0,0,0];this.targetZoom=this.camera.zoom;
      this.active=true;this.draw(0);
    }
    schedule(){
      const moving=this.target.some((v,i)=>Math.abs(v-this.camera.focus[i])>.001)||Math.abs(this.targetZoom-this.camera.zoom)>.001;
      if(this.active&&this.handle===null&&typeof this.raf==="function"&&!this.reduced()&&(moving||this.animate&&this.scene?.edges.length))this.handle=this.raf(this.frame);
    }
    orbit(camera){
      this.camera.yaw=camera.yaw;this.camera.pitch=camera.pitch;
      this.camera.zoom=clamp(camera.zoom,.65,2.4);this.targetZoom=this.camera.zoom;
      this.target=[0,0,0];this.camera.focus=[0,0,0];
      if(this.active){try{this.draw(0);this.schedule();}catch(_){this.fail();}}
    }
    draw(time){
      if(!this.active||!this.scene||!this.init())throw Error("WebGL unavailable");
      const {gl,loc,buffer,staticBuffers}=this.gpu;
      if(gl.isContextLost?.())throw Error("context lost");
      const w=this.canvas.clientWidth,h=this.canvas.clientHeight;if(!w||!h)return;
      const dpr=clamp(Math.min(root.devicePixelRatio||1,720/w,720/h),.5,1.5);
      const width=Math.max(1,Math.round(w*dpr)),height=Math.max(1,Math.round(h*dpr));
      if(this.canvas.width!==width)this.canvas.width=width;if(this.canvas.height!==height)this.canvas.height=height;
      const factor=this.reduced()?1:.20;
      this.camera.focus=this.camera.focus.map((v,i)=>Math.abs(this.target[i]-v)<.001?this.target[i]:v+(this.target[i]-v)*factor);
      this.camera.zoom=Math.abs(this.targetZoom-this.camera.zoom)<.001?this.targetZoom:this.camera.zoom+(this.targetZoom-this.camera.zoom)*factor;
      gl.viewport(0,0,width,height);gl.clearColor(0,0,0,0);gl.clear(gl.COLOR_BUFFER_BIT);
      gl.uniform2f(loc.uAngle,this.camera.yaw*PI/180,this.camera.pitch*PI/180);
      gl.uniform2f(loc.uAspect,Math.min(w,h)/w,Math.min(w,h)/h);gl.uniform3fv(loc.uFocus,this.camera.focus);
      gl.uniform1f(loc.uZoom,this.camera.zoom);gl.uniform1f(loc.uPixel,dpr);
      const bind=b=>{gl.bindBuffer(gl.ARRAY_BUFFER,b);for(const [name,size,offset] of [["aPos",3,0],["aColor",4,12],["aSize",1,28]]){gl.enableVertexAttribArray(loc[name]);gl.vertexAttribPointer(loc[name],size,gl.FLOAT,false,32,offset);}};
      for(const mesh of this.scene.folderGraph?[]:staticBuffers){bind(mesh.buffer);gl.uniform1i(loc.uPoint,0);gl.drawArrays(mesh.mode,0,mesh.count);}
      bind(buffer);
      const draw=(vertices,mode,point)=>{if(vertices.length){gl.bufferData(gl.ARRAY_BUFFER,vertices,gl.STREAM_DRAW);gl.uniform1i(loc.uPoint,point?1:0);gl.drawArrays(mode,0,vertices.length/8);}};
      const data=geometry(this.scene,time,this.animate&&!this.reduced());
      draw(data.links,gl.LINES,false);draw(data.dots,gl.POINTS,true);draw(data.pulses,gl.POINTS,true);
    }
    pick(x,y){return pick(this.scene,this.camera,this.canvas.clientWidth,this.canvas.clientHeight,x,y);}
    stop(){
      this.active=false;if(this.handle!==null)this.caf?.(this.handle);this.handle=null;this.scene=null;this.focusKey=null;
      this.target=[0,0,0];this.targetZoom=1;this.camera.focus=[0,0,0];this.camera.zoom=1;
      if(this.gpu){const {gl,buffer,program,staticBuffers}=this.gpu;try{gl.clearColor(0,0,0,0);gl.clear(gl.COLOR_BUFFER_BIT);for(const b of staticBuffers)gl.deleteBuffer(b.buffer);gl.deleteBuffer(buffer);gl.deleteProgram(program);}catch(_){}this.gpu=null;}
    }
    fail(){this.stop();this.onFailure();}
  }
  const api={CENTERS,MAX_PER_AREA,MAX_FOLDER_NODES,shell,buildClusters,buildFolderScene,geometry,project,pick,Renderer};
  if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.K01NeuralVolume=api;
})(globalThis);
