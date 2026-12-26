/* Explicit bounded folder-page geometry; one optional owner-selected relation read. No writes. */
(function(root){"use strict";
const validProjection=(data,source,keys)=>{
  const fields=["available","pairs","total","received","omitted","more"];
  if(!data||typeof data!=="object"||Object.keys(data).length!==fields.length||!fields.every(k=>Object.hasOwn(data,k))||
    typeof data.available!=="boolean"||typeof data.more!=="boolean"||![data.total,data.received,data.omitted].every(n=>Number.isSafeInteger(n)&&n>=0)||
    data.total>2000||data.received+data.omitted!==Math.min(20,data.total)||data.more!==(data.total>20)||
    (!data.available&&(data.total!==0||data.more))||!Array.isArray(data.pairs)||data.pairs.length>Math.min(9,data.received))throw Error("Invalid graph relations");
  const targets=new Set();
  for(const pair of data.pairs){
    if(!Array.isArray(pair)||pair.length!==2||pair[0]!==source||pair[1]===source||!keys.includes(pair[1])||!pair[1].startsWith("entry:")||targets.has(pair[1]))throw Error("Invalid graph relation");
    targets.add(pair[1]);
  }
  return data;
};
class FolderGraph{
  constructor({get,element,current,openNode,loadRelations=null,active,volume,Camera,win=root,setTimer=root.setTimeout.bind(root),clearTimer=root.clearTimeout.bind(root)}){
    Object.assign(this,{get,element,current,openNode,loadRelations,active,volume,win,setTimer,clearTimer});
    this.canvas=get("folderGraphCanvas");this.camera=new Camera({pitchLimit:85,minZoom:.65,maxZoom:2.4});
    this.enabled=false;this.inView=true;this.data=null;this.choice=null;this.tap=null;this.relations=null;this.relationController=null;this.relationTimer=null;
    this.renderer=volume?new volume.Renderer(this.canvas,{reduced:()=>true,onFailure:()=>this.fail()}):null;
    const bind=(name,fn)=>get(name).addEventListener("click",fn);
    bind("folderGraphToggle",()=>this.enabled?this.close():this.show());
    bind("folderGraphLinks",()=>void this.requestRelations());bind("folderGraphLinksClear",()=>this.invalidateRelations("Связи очищены. Новой загрузки нет."));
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
  clear(){this.resetRelations();this.data=null;this.choice=null;this.tap=null;this.camera.clearPointers();this.renderer?.stop();this.get("folderGraphChoice").replaceChildren();this.get("folderGraphChoice").disabled=true;this.get("folderGraphOpen").disabled=true;this.refreshRelationButtons();}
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
    this.refreshRelationButtons();this.draw();
  }
  select(key){
    if(!this.enabled||!this.active())return;
    const next=this.keys().some(item=>item.key===key)?key:null;if(next!==this.choice)this.resetRelations();this.choice=next;this.get("folderGraphChoice").value=this.choice||"";
    this.get("folderGraphOpen").disabled=!this.choice;this.refreshRelationButtons();this.draw();
  }
  resetRelations(){
    this.relationController?.abort();this.relationController=null;if(this.relationTimer!==null)this.clearTimer(this.relationTimer);this.relationTimer=null;
    this.relations=null;this.get("folderGraphLinkStatus").textContent="";this.get("folderGraphLinkList").replaceChildren();
  }
  refreshRelationButtons(){
    const can=this.enabled&&this.active()&&this.data&&typeof this.loadRelations==="function"&&this.choice?.startsWith("entry:");
    this.get("folderGraphLinks").disabled=!can||!!this.relationController;
    this.get("folderGraphLinksClear").disabled=!this.enabled||!(this.relationController||this.relations);
  }
  invalidateRelations(message=""){
    this.resetRelations();this.get("folderGraphLinkStatus").textContent=this.enabled?message:"";this.refreshRelationButtons();if(this.enabled)this.draw();
  }
  async requestRelations(){
    if(!this.enabled||!this.active()||!this.data||!this.choice?.startsWith("entry:")||this.relationController||typeof this.loadRelations!=="function")return;
    const key=this.choice,gen=this.data.generation;this.resetRelations();const c=new AbortController();this.relationController=c;
    const valid=()=>this.enabled&&this.active()&&this.data?.generation===gen&&this.current()?.generation===gen&&this.choice===key&&this.relationController===c&&!c.signal.aborted;
    this.get("folderGraphLinkStatus").textContent="Проверяю одну страницу активных связей выбранной записи…";this.refreshRelationButtons();this.draw();
    this.relationTimer=this.setTimer(()=>{if(this.relationController===c)this.invalidateRelations("Предел ожидания. Связи не подтверждены; автоматического повтора нет.");},12000);
    try{
      const data=await this.loadRelations(key,gen,c.signal);if(!valid())return;
      validProjection(data,key,this.keys().map(item=>item.key));
      // The folder controller has already validated exact API response and intersects with current displayed IDs.
      this.relations=data;this.relationController=null;if(this.relationTimer!==null)this.clearTimer(this.relationTimer);this.relationTimer=null;
      if(!data.available)this.get("folderGraphLinkStatus").textContent="Связи недоступны на текущей схеме. Обычная карта остаётся.";
      else {
        this.get("folderGraphLinkStatus").textContent="Активных связей записи: "+data.total+" · получено: "+data.received+" · показано между текущими узлами: "+data.pairs.length+"."+
          (data.omitted?" Часть недоступна на странице.":"")+(data.more?" Только первая страница, до 20 связей.":"")+" Остальные узлы не добавляются.";
        const list=this.get("folderGraphLinkList"),keys=this.keys();
        for(const [,target] of data.pairs){const row=this.element("p");row.textContent="Связь с: "+keys.find(item=>item.key===target).label;list.append(row);}
      }
      this.refreshRelationButtons();this.draw();
    }catch(_){if(valid())this.invalidateRelations("Не удалось подтвердить связи. Обычная карта остаётся; повтор только вручную.");}
    finally{if(this.relationController===c&&!valid())this.invalidateRelations();}
  }
  draw(){
    if(!this.visible()){this.tap=null;this.camera.clearPointers();this.renderer?.stop();return;}
    try{if(!this.renderer.active)this.renderer.orbit(this.camera.snapshot());this.renderer.setFolderGraph(this.data.folders.labels.length,this.data.entries.labels.length,this.choice,this.relations?.pairs||[]);}catch(_){this.fail();}
  }
}
const api={FolderGraph,validProjection};if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.K01FolderGraph=api;})(globalThis);
