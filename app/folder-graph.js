/* Explicit, local, bounded folder-page visualization. No API calls or writes. */
(function(root){"use strict";
class FolderGraph{
  constructor({get,element,current,openNode,active,volume,Camera,win=root}){
    Object.assign(this,{get,element,current,openNode,active,volume,win});
    this.canvas=get("folderGraphCanvas");this.camera=new Camera({pitchLimit:85,minZoom:.65,maxZoom:2.4});
    this.enabled=false;this.inView=true;this.data=null;this.choice=null;this.tap=null;
    this.renderer=volume?new volume.Renderer(this.canvas,{reduced:()=>true,onFailure:()=>this.fail()}):null;
    const bind=(name,fn)=>get(name).addEventListener("click",fn);
    bind("folderGraphToggle",()=>this.enabled?this.close():this.show());
    bind("folderGraphOpen",()=>{const key=this.choice,gen=this.data?.generation;if(!this.enabled||!this.active()||!key)return;this.select(null);this.openNode(key,gen);});
    get("folderGraphChoice").addEventListener("change",()=>this.select(get("folderGraphChoice").value||null));
    for(const [id,action] of [["folderGraphLeft",()=>this.camera.rotate(-30)],["folderGraphRight",()=>this.camera.rotate(30)],["folderGraphIn",()=>this.camera.scale(1.15)],["folderGraphOut",()=>this.camera.scale(1/1.15)],["folderGraphReset",()=>this.resetCamera()]])bind(id,()=>{if(this.visible()){action();this.renderer?.orbit(this.camera.snapshot());}});
    this.canvas.addEventListener("pointerdown",e=>{
      if(!this.visible()||!this.camera.down(e.pointerId,e.clientX,e.clientY))return;
      this.tap=this.camera.pointers.size===1?{id:e.pointerId,x:e.clientX,y:e.clientY,generation:this.data?.generation}:null;
      try{this.canvas.setPointerCapture?.(e.pointerId);}catch(_){}
    });
    this.canvas.addEventListener("pointermove",e=>{
      if(!this.visible()||!this.camera.pointers.has(e.pointerId))return;
      if(this.tap&&Math.hypot(e.clientX-this.tap.x,e.clientY-this.tap.y)>6)this.tap=null;
      this.camera.move(e.pointerId,e.clientX,e.clientY);this.renderer?.orbit(this.camera.snapshot());
    });
    this.canvas.addEventListener("pointerup",e=>{
      const tap=this.tap;this.tap=null;this.camera.up(e.pointerId);
      if(tap?.id===e.pointerId&&tap.generation===this.data?.generation&&this.visible()){
        const rect=this.canvas.getBoundingClientRect();this.select(this.renderer?.pick(e.clientX-rect.left,e.clientY-rect.top)||null);
      }
    });
    for(const name of ["pointercancel","lostpointercapture"])this.canvas.addEventListener(name,e=>{this.tap=null;this.camera.up(e.pointerId);});
    this.canvas.addEventListener("webglcontextlost",e=>{e.preventDefault();this.fail();});
    if(typeof win.IntersectionObserver==="function"){const observer=new win.IntersectionObserver(entries=>{this.inView=!!entries[0]?.isIntersecting;this.draw();},{threshold:.01});observer.observe(this.canvas);}
    win.addEventListener?.("resize",()=>this.draw());
  }
  resetCamera(){this.camera.reset();this.camera.rotate(-20,12);}
  visible(){return this.enabled&&this.active()&&this.inView&&!!this.data&&!!this.renderer;}
  keys(){
    if(!this.data)return [];
    return [["folder",this.data.folders],["entry",this.data.entries]].flatMap(([kind,page])=>page.labels.map((label,i)=>({key:kind+":"+i,label:(kind==="folder"?"Папка ":"Запись ")+(i+1)+" · "+label})));
  }
  show(){if(!this.active()||this.enabled)return;if(!this.renderer){this.fail();return;}this.get("folderGraphToggle").textContent="3D узлы папок";this.enabled=true;this.get("folderGraphPanel").hidden=false;this.get("folderGraphToggle").setAttribute("aria-expanded","true");this.resetCamera();this.update(this.current(),false);}
  clear(){this.data=null;this.choice=null;this.tap=null;this.camera.clearPointers();this.renderer?.stop();this.get("folderGraphChoice").replaceChildren();this.get("folderGraphChoice").disabled=true;this.get("folderGraphOpen").disabled=true;}
  close(){this.enabled=false;this.clear();this.get("folderGraphPanel").hidden=true;this.get("folderGraphToggle").setAttribute("aria-expanded","false");this.get("folderGraphStatus").textContent="";}
  fail(){this.close();this.get("folderGraphToggle").textContent="3D узлы папок · WebGL недоступен"; }
  update(data,closed){
    if(closed||!this.active()){this.close();return;}
    if(!this.enabled)return;
    this.clear();this.data=data;
    if(!data){this.get("folderGraphStatus").textContent="Страница не загружена; нет подтверждённых узлов.";return;}
    const choice=this.get("folderGraphChoice"),placeholder=this.element("option");placeholder.value="";placeholder.textContent="Выбери узел";choice.append(placeholder);
    for(const item of this.keys()){const el=this.element("option");el.value=item.key;el.textContent=item.label;choice.append(el);}
    choice.value="";choice.disabled=!this.keys().length;
    const f=data.folders,e=data.entries,limited=f.received>f.labels.length||e.received>e.labels.length;
    this.get("folderGraphStatus").textContent="Показано папок: "+f.labels.length+" из "+f.received+" полученных (всего "+f.total+"), записей: "+e.labels.length+" из "+e.received+" (всего "+e.total+")."+
      (limited?" Лимит 10 каждого типа.":"")+(f.omitted+e.omitted?" Некоторые позиции недоступны на текущей странице.":"")+(f.offset||e.offset?" Позиции страниц: "+f.offset+" / "+e.offset+".":"");
    this.draw();
  }
  select(key){
    if(!this.enabled||!this.active())return;
    this.choice=this.keys().some(item=>item.key===key)?key:null;this.get("folderGraphChoice").value=this.choice||"";
    this.get("folderGraphOpen").disabled=!this.choice;this.draw();
  }
  draw(){
    if(!this.visible()){this.tap=null;this.camera.clearPointers();this.renderer?.stop();return;}
    try{if(!this.renderer.active)this.renderer.orbit(this.camera.snapshot());this.renderer.setFolderGraph(this.data.folders.labels.length,this.data.entries.labels.length,this.choice);}catch(_){this.fail();}
  }
}
const api={FolderGraph};if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.K01FolderGraph=api;})(globalThis);
