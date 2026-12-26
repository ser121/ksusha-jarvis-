/* Private folder workspace; no automatic migration or network until explicitly opened. */
(function(root){
  "use strict";
  const LIMIT=20,MAX_OFFSET=100000,BYTES=96*1024;
  const CATEGORIES=typeof module!=="undefined"&&module.exports?require("./ui-state.js").FOLDERS:root.K01UI.FOLDERS;
  const validCategory=x=>x===null||(typeof x==="string"&&Object.hasOwn(CATEGORIES,x));
  const relationPage=typeof module!=="undefined"&&module.exports?require("./memory-links.js").validatePage:root.K01MemoryLinks.validatePage;
  const TYPES=["fact","event","preference","decision","task","project","conversation_note"];
  const TYPE_LABELS={fact:"Сведения",event:"Событие",preference:"Предпочтение",decision:"Решение",task:"Задача",project:"Проект",conversation_note:"Разговор"};
  const int=x=>Number.isSafeInteger(x)&&x>=0;
  const str=(s,max)=>typeof s==="string"&&[...s].length<=max;
  const recordId=x=>str(x,128)&&![".",".."].includes(x)&&/^[-!#$&'()*+,.:;=@_~a-zA-Z0-9]+$/.test(x);
  const folderId=x=>typeof x==="string"&&/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/.test(x);
  const nullableFolder=x=>x===null||folderId(x);
  const exact=(obj,keys)=>obj&&typeof obj==="object"&&!Array.isArray(obj)&&Object.keys(obj).length===keys.length&&keys.every(k=>Object.hasOwn(obj,k));
  const folderFields=["id","parent_id","name","status","revision","created_at","updated_at"];
  function folderView(row,counts=false){
    return exact(row,counts?[...folderFields,"folder_count","item_count"]:folderFields)&&folderId(row.id)&&nullableFolder(row.parent_id)&&
      str(row.name,80)&&row.name.trim().length>0&&["active","archived"].includes(row.status)&&int(row.revision)&&
      str(row.created_at,64)&&str(row.updated_at,64)&&(!counts||(int(row.folder_count)&&int(row.item_count)));
  }
  function page(data,kind,offset,parent,category=null){
    const fail=()=>{throw new Error("Некорректный ответ папок.");};
    const keys=["total","offset","limit","items","omitted","scanned","next_offset","pagination_limited"];
    if(!validCategory(category))fail();
    if(category!==null)keys.push("category");
    if(!exact(data,keys)||(category!==null&&data.category!==category)||
      !int(data.total)||data.offset!==offset||!int(offset)||offset>MAX_OFFSET||data.limit!==LIMIT||
      !int(data.scanned)||data.scanned!==Math.min(LIMIT,Math.max(0,data.total-offset))||!int(data.omitted)||
      !Array.isArray(data.items)||data.items.length+data.omitted!==data.scanned||typeof data.pagination_limited!=="boolean")fail();
    const next=offset+data.scanned,more=data.scanned>0&&next<data.total;
    if(data.next_offset!==(more&&next<=MAX_OFFSET?next:null)||data.pagination_limited!==(more&&next>MAX_OFFSET))fail();
    const seen=new Set();
    for(const x of data.items){
      if(kind==="folders"){
        if(!folderView(x,true)||x.status!=="active"||x.parent_id!==parent||(category!==null&&x.folder_count===0&&x.item_count===0))fail();
      }else if(!exact(x,["id","item_type","title","placement_revision"])||!recordId(x.id)||!TYPES.includes(x.item_type)||(category!==null&&!CATEGORIES[category].types.includes(x.item_type))||!str(x.title,160)||!int(x.placement_revision))fail();
      if(seen.has(x.id))fail();seen.add(x.id);
    }
    return data;
  }
  function validateMutation(p,result){
    if(p.kind==="assign"){
      return exact(result,["item_id","folder_id","revision"])&&result.item_id===p.body.item_id&&result.folder_id===p.body.folder_id&&result.revision===p.body.expected_revision+1;
    }
    if(!folderView(result)||result.status!==(p.kind==="archive"?"archived":"active"))return false;
    if(p.kind==="create")return result.name===p.body.name&&result.parent_id===p.body.parent_id&&result.revision===0;
    if(result.id!==p.id||![p.body.expected_revision,p.body.expected_revision+1].includes(result.revision))return false;
    if(p.kind==="rename")return result.name===p.body.name;
    if(p.kind==="move")return result.parent_id===p.body.parent_id;
    return result.revision===p.body.expected_revision+1;
  }
  class FolderBrowser{
    constructor({get,element,api,active,openEdit,selectedCategory=()=>null,onNavigate=()=>{},onGraph=()=>{}}){
      this.get=get;this.element=element;this.api=api;this.active=active;this.openEdit=openEdit;this.onNavigate=onNavigate;this.selectedCategory=selectedCategory;this.category=null;this.onGraph=onGraph;
      this.opened=false;this.enabled=false;this.generation=0;this.controller=null;this.mutating=false;
      this.trail=[];this.children=null;this.entries=null;this.pending=null;this.rename=null;this.move=null;
      const bind=(id,fn)=>get(id).addEventListener("click",fn);
      bind("realFoldersOpen",()=>void this.open());
      bind("realFoldersFromType",()=>void this.open(this.selectedCategory()));
      bind("realFoldersAll",()=>void this.open(null));
      bind("realFoldersClose",()=>{this.onNavigate();this.close();});
      bind("realFoldersRefresh",()=>{this.onNavigate();this.refresh();});
      bind("realFoldersBack",()=>{if(this.canBrowse()&&this.trail.length){this.onNavigate();this.trail.pop();void this.load();}});
      bind("realFolderCreate",()=>this.prepareName("create"));
      bind("realFolderRenamePrepare",()=>this.prepareName("rename"));
      get("realFolderName").addEventListener("input",()=>{if(this.pending?.kind==="create"||this.pending?.kind==="rename")this.clearPending();});
      bind("realFolderCancelRename",()=>{this.rename=null;this.get("realFolderName").value="";this.clearPending();this.render();});
      bind("realFolderMoveHere",()=>this.prepareMove());
      bind("realFolderCancelMove",()=>{this.move=null;this.clearPending();this.render();});
      bind("realFolderConfirm",()=>void this.confirm());
      bind("realFolderCancelConfirm",()=>this.clearPending());
      for(const [id,kind,dir] of [["realFoldersPrev","folders",-1],["realFoldersNext","folders",1],["realEntriesPrev","entries",-1],["realEntriesNext","entries",1]]){
        bind(id,()=>this.paginate(kind,dir));
      }
    }
    parent(){return this.trail[this.trail.length-1]?.id??null;}
    canBrowse(){return this.active()&&this.opened&&this.enabled&&!this.mutating;}
    ready(){return this.canBrowse()&&!this.controller&&!!this.children&&!!this.entries;}
    refresh(){if(this.canBrowse()&&!this.controller){this.clearSelection();void this.load();}}
    valid(c,gen){return this.opened&&this.active()&&this.controller===c&&this.generation===gen&&!c.signal.aborted;}
    setStatus(message){this.get("realFoldersStatus").textContent=message;}
    clearPending(){this.pending=null;this.get("realFolderConfirmPanel").hidden=true;this.get("realFolderConfirmText").textContent="";this.get("realFolderConfirm").disabled=true;}
    clearSelection(){this.rename=null;this.move=null;this.get("realFolderName").value="";this.clearPending();}
    close(){
      this.controller?.abort();this.controller=null;this.generation++;this.opened=false;this.enabled=false;this.mutating=false;
      this.trail=[];this.children=null;this.entries=null;this.category=null;this.clearSelection();this.setStatus("");
      this.get("realFoldersScope").textContent="";this.get("realFoldersAll").hidden=true;
      this.get("realFoldersTrail").textContent="";this.get("realFoldersList").replaceChildren();this.get("realEntriesList").replaceChildren();
      this.get("realFolderMoveStatus").textContent="";this.get("realFoldersPanel").hidden=true;this.get("realFoldersControls").hidden=true;this.onGraph(null,true);
    }
    async open(category=null){
      if(!this.active()||!validCategory(category)||this.mutating)return;
      if(this.opened&&this.category===category){this.get("realFoldersPanel").scrollIntoView?.({block:"start"});return;}
      this.onNavigate();this.close();this.opened=true;this.category=category;
      this.get("realFoldersScope").textContent=category===null
        ?"Все папки и записи. Изменения требуют подтверждения; закрытие не отменяет отправленный запрос."
        :"Область: "+CATEGORIES[category].title+". Только папки с подходящими активными записями или вложенными путями. Для управления папками открой все папки.";
      this.get("realFoldersAll").hidden=category===null;
      this.get("realFolderMutations").hidden=category!==null;
      this.get("realFoldersPanel").hidden=false;this.get("realFoldersPanel").scrollIntoView?.({block:"start"});
      this.setStatus("Проверяю доступность реальных папок…");
      const c=new AbortController(),gen=++this.generation;this.controller=c;
      try{
        const result=await this.api("/v2/memory/folders/capabilities",{signal:c.signal,redirect:"error"},4096);
        if(!this.valid(c,gen))return;
        if(!exact(result,["enabled","migration_required"])||typeof result.enabled!=="boolean"||result.migration_required!==!result.enabled)throw new Error("Некорректный ответ.");
        this.controller=null;
        if(!result.enabled){this.setStatus("Реальные папки не включены для этой базы. Нужна отдельно согласованная staging-миграция. Карта типов продолжает работать.");return;}
        this.enabled=true;this.get("realFoldersControls").hidden=false;
        await this.load();
      }catch(_){if(this.valid(c,gen)){this.controller=null;this.setStatus("Не удалось проверить папки. Закрой раздел и попробуй снова.");}}
    }
    async load(folderOffset=0,entryOffset=0){
      if(!this.opened||!this.enabled||!this.active()||this.mutating)return;
      this.controller?.abort();this.clearPending();this.rename=null;this.get("realFolderName").value="";
      const c=new AbortController(),gen=++this.generation,parent=this.parent(),category=this.category;this.controller=c;
      this.children=null;this.entries=null;this.render();this.setStatus("Загрузка папок и записей…");
      const query=(key,offset)=>"?offset="+offset+"&limit="+LIMIT+(parent===null?"":"&"+key+"="+encodeURIComponent(parent))+(category===null?"":"&category="+encodeURIComponent(category));
      try{
        const [folders,entries]=await Promise.all([
          this.api("/v2/memory/folders"+query("parent_id",folderOffset),{signal:c.signal,redirect:"error"},BYTES),
          this.api("/v2/memory/folders/entries"+query("folder_id",entryOffset),{signal:c.signal,redirect:"error"},BYTES),
        ]);
        if(!this.valid(c,gen))return;
        this.children=page(folders,"folders",folderOffset,parent,category);this.entries=page(entries,"entries",entryOffset,parent,category);
        this.controller=null;this.render();this.setStatus("Папок: "+folders.total+" · записей: "+entries.total+
          (folders.omitted+entries.omitted?" · часть недоступна на странице.":".")+
          (folders.pagination_limited||entries.pagination_limited?" Достигнут предел страниц.":""));
      }catch(_){
        if(!this.valid(c,gen))return;
        c.abort();this.controller=null;this.children=null;this.entries=null;this.render();
        this.setStatus("Не удалось загрузить папки. Обнови или вернись назад.");
      }
    }
    paginate(kind,dir){
      if(!this.ready())return;const p=kind==="folders"?this.children:this.entries;
      const offset=dir<0?(p.offset?Math.max(0,p.offset-LIMIT):null):p.next_offset;
      if(offset!==null){this.onNavigate();void this.load(kind==="folders"?offset:this.children.offset,kind==="entries"?offset:this.entries.offset);}
    }
    canMoveHere(){
      if(this.category!==null||!this.move||!this.ready()||this.move.oldParent===this.parent())return false;
      return this.move.kind!=="move"||!this.trail.some(f=>f.id===this.move.id);
    }
    render(){
      const g=this.get;if(!this.opened||!this.enabled)return;
      const ready=this.ready(),gen=this.generation,scoped=this.category!==null;
      const safe=fn=>()=>{if(this.ready()&&this.generation===gen){this.clearPending();fn();}};
      const button=(label,fn,disabled=false)=>{
        const b=this.element("button");b.type="button";b.textContent=label;b.disabled=!ready||disabled;b.addEventListener("click",safe(fn));return b;
      };
      g("realFoldersTrail").textContent=[scoped?CATEGORIES[this.category].title:"Все папки","Корень",...this.trail.map(x=>x.name)].join(" › ");
      g("realFoldersBack").disabled=!this.trail.length||this.mutating;
      g("realFoldersRefresh").disabled=!!this.controller||this.mutating;
      g("realFolderCreate").disabled=!ready||scoped;g("realFolderCreate").hidden=!!this.rename;g("realFolderName").disabled=!ready||scoped;
      g("realFolderRenamePrepare").hidden=!this.rename;g("realFolderRenamePrepare").disabled=!ready;
      g("realFolderCancelRename").hidden=!this.rename;g("realFolderCancelRename").disabled=!ready;
      g("realFolderMoveStatus").textContent=this.move?"Перемещение: "+this.move.name+". Выбери папку назначения.":"";
      g("realFolderMoveHere").hidden=!this.move;g("realFolderMoveHere").disabled=!this.canMoveHere();
      g("realFolderCancelMove").hidden=!this.move;g("realFolderCancelMove").disabled=this.mutating;
      g("realFoldersList").replaceChildren();g("realEntriesList").replaceChildren();
      for(const row of this.children?.items||[]){
        const el=this.element("article");el.className="folder-item";
        const title=this.element("b");title.textContent=row.name;
        const info=this.element("small");info.textContent=(scoped?"Подходящих папок: ":"Папок: ")+row.folder_count+(scoped?" · записей здесь: ":" · записей: ")+row.item_count;
        const actions=this.element("div");actions.className="control-row";
        actions.append(button("Открыть",()=>{this.onNavigate();this.trail.push({id:row.id,name:row.name});void this.load();}));
        if(!scoped)actions.append(button("Переименовать",()=>{this.move=null;this.rename=row;g("realFolderName").value=row.name;this.render();}),
          button("Переместить",()=>{this.rename=null;g("realFolderName").value="";this.move={kind:"move",id:row.id,revision:row.revision,name:row.name,oldParent:row.parent_id};this.render();}),
          button("Архивировать",()=>this.prepare({kind:"archive",id:row.id,path:"/v2/memory/folders/"+encodeURIComponent(row.id)+"/archive",
            body:{expected_revision:row.revision},description:"Архивировать пустую папку «"+row.name+"»?"}),row.folder_count>0||row.item_count>0));
        el.append(title,info,actions);g("realFoldersList").append(el);
      }
      for(const row of this.entries?.items||[]){
        const el=this.element("article");el.className="folder-item";
        const title=this.element("b");title.textContent=row.title||"Запись";
        const info=this.element("small");info.textContent="Запись · "+TYPE_LABELS[row.item_type];
        const actions=this.element("div");actions.className="control-row";
        actions.append(button("Открыть запись",()=>this.openEdit(row.id)));
        if(!scoped)actions.append(button("Переместить",()=>{this.rename=null;g("realFolderName").value="";this.move={kind:"assign",id:row.id,revision:row.placement_revision,name:row.title,oldParent:this.parent()};this.render();}));
        el.append(title,info,actions);g("realEntriesList").append(el);
      }
      for(const [list,snapshot,empty] of [["realFoldersList",this.children,"Вложенных папок нет."],["realEntriesList",this.entries,"Записей нет."]]){
        if(snapshot&&snapshot.items.length===0){const p=this.element("p");p.className="muted";p.textContent=snapshot.total===0?empty:"На этой странице записи не показаны.";g(list).append(p);}
      }
      for(const [prefix,snapshot] of [["realFolders",this.children],["realEntries",this.entries]]){
        g(prefix+"Pager").hidden=!snapshot||!(snapshot.offset>0||snapshot.next_offset!==null);
        g(prefix+"Prev").disabled=!ready||!snapshot?.offset;g(prefix+"Next").disabled=!ready||snapshot?.next_offset===null;
      }
      this.onGraph(this.graphSnapshot(),false);
    }
    graphSnapshot(){
      if(!this.ready())return null;
      const metadata=(page,title)=>({total:page.total,offset:page.offset,omitted:page.omitted,
        received:page.items.length,labels:page.items.slice(0,10).map(row=>row[title]||"Запись")});
      return {generation:this.generation,folders:metadata(this.children,"name"),entries:metadata(this.entries,"title")};
    }
    async graphRelations(key,generation,signal){
      const valid=()=>this.ready()&&this.generation===generation&&!signal?.aborted;
      if(!valid()||typeof key!=="string"||!/^entry:[0-9]$/.test(key))return null;
      const rows=this.entries.items.slice(0,10),index=Number(key.slice(6)),source=rows[index];
      if(!source)return null;
      const cap=await this.api("/v2/memory/links/capabilities",{signal,redirect:"error"},4096);
      if(!valid())return null;
      if(!exact(cap,["enabled","migration_required"])||typeof cap.enabled!=="boolean"||cap.migration_required!==!cap.enabled)throw Error("Invalid link capability");
      if(!cap.enabled)return {available:false,pairs:[],total:0,received:0,omitted:0,more:false};
      const data=await this.api("/v2/memory/links?item_id="+encodeURIComponent(source.id)+"&status=active&offset=0&limit=20",{signal,redirect:"error"},96*1024);
      if(!valid())return null;
      const page=relationPage(data,source.id,"active",0);
      const pairs=[];
      for(const row of page.items){
        const target=rows.findIndex(entry=>entry.id===row.related_id);
        if(target>=0&&target!==index)pairs.push([key,"entry:"+target]);
      }
      return {available:true,pairs,total:page.total,received:page.items.length,omitted:page.omitted,more:page.next_offset!==null||page.pagination_limited};
    }
    openGraphNode(key,generation){
      if(!this.ready()||generation!==this.generation||typeof key!=="string"||! /^(folder|entry):[0-9]$/.test(key))return false;
      const [kind,index]=key.split(":"),row=(kind==="folder"?this.children:this.entries).items[Number(index)];
      if(!row)return false;
      this.clearPending();
      if(kind==="folder"){this.onNavigate();this.trail.push({id:row.id,name:row.name});void this.load();}
      else this.openEdit(row.id);
      return true;
    }
    prepare(p){
      if(this.category!==null||!this.ready())return;
      this.pending={...p,generation:this.generation,parent:this.parent()};
      this.get("realFolderConfirmText").textContent=p.description;
      this.get("realFolderConfirmPanel").hidden=false;this.get("realFolderConfirm").disabled=false;
    }
    prepareName(kind){
      if(this.category!==null||!this.ready())return;this.clearPending();
      const name=this.get("realFolderName").value.trim();
      if(!name||[...name].length>80){this.setStatus("Введи название до 80 символов.");return;}
      if(kind==="rename"){
        if(!this.rename)return;
        this.prepare({kind,id:this.rename.id,path:"/v2/memory/folders/"+encodeURIComponent(this.rename.id)+"/rename",
          body:{name,expected_revision:this.rename.revision},description:"Переименовать «"+this.rename.name+"» в «"+name+"»?"});
      }else{
        this.prepare({kind:"create",path:"/v2/memory/folders",body:{name,parent_id:this.parent()},
          description:"Создать папку «"+name+"» в «"+(this.trail[this.trail.length-1]?.name||"Корень")+"»?"});
      }
    }
    prepareMove(){
      if(!this.canMoveHere())return;this.clearPending();const m=this.move,destination=this.parent();
      const description="Переместить «"+m.name+"» в «"+(this.trail[this.trail.length-1]?.name||"Корень")+"»?";
      if(m.kind==="move")this.prepare({kind:"move",id:m.id,path:"/v2/memory/folders/"+encodeURIComponent(m.id)+"/move",
        body:{parent_id:destination,expected_revision:m.revision},description});
      else this.prepare({kind:"assign",path:"/v2/memory/folders/placement",body:{item_id:m.id,folder_id:destination,expected_revision:m.revision},description});
    }
    async confirm(){
      if(this.category!==null||!this.ready()||!this.pending||this.pending.generation!==this.generation||this.pending.parent!==this.parent())return;
      const p=this.pending;this.clearPending();this.mutating=true;
      const c=new AbortController(),gen=this.generation;this.controller=c;this.render();this.setStatus("Сохраняю подтверждённое изменение…");
      try{
        const result=await this.api(p.path,{method:"POST",headers:{"Content-Type":"application/json"},
          body:JSON.stringify({...p.body,confirm:true}),signal:c.signal,redirect:"error"},BYTES);
        if(!this.valid(c,gen))return;
        if(!validateMutation(p,result))throw new Error("Invalid confirmation");
        this.controller=null;this.mutating=false;this.clearSelection();
        await this.load();
      }catch(error){
        if(!this.valid(c,gen))return;
        this.controller=null;this.mutating=false;this.clearSelection();this.children=null;this.entries=null;this.render();
        this.setStatus(error.status===409?"Изменение не выполнено: конфликт. Обнови список.":"Результат не подтверждён. Обнови список перед повторным действием.");
      }
    }
  }
  const api={LIMIT,page,folderView,validateMutation,FolderBrowser};
  if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.K01FolderBrowser=api;
})(globalThis);
