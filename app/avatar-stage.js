/* Local synthetic stage input: no renderer, microphone, assets or network. */
(function(root){
  "use strict";
  const clamp=(n,min,max)=>Math.max(min,Math.min(max,n));
  class OrbitCamera {
    constructor({pitchLimit=45,minZoom=.8,maxZoom=1.8}={}){this.pitchLimit=pitchLimit;this.minZoom=minZoom;this.maxZoom=maxZoom;this.reset();}
    reset(){this.yaw=0;this.pitch=0;this.zoom=1;this.pointers=new Map();}
    clearPointers(){this.pointers.clear();}
    snapshot(){return {yaw:this.yaw,pitch:this.pitch,zoom:this.zoom};}
    rotate(yaw,pitch=0){
      if(!Number.isFinite(yaw)||!Number.isFinite(pitch))return;
      this.yaw=((this.yaw+yaw)%360+360)%360;this.pitch=clamp(this.pitch+pitch,-this.pitchLimit,this.pitchLimit);
    }
    scale(ratio){
      if(Number.isFinite(ratio)&&ratio>0)this.zoom=clamp(this.zoom*ratio,this.minZoom,this.maxZoom);
    }
    down(id,x,y){
      if(!Number.isFinite(x)||!Number.isFinite(y)||this.pointers.has(id)||this.pointers.size>=2)return false;
      this.pointers.set(id,{x,y});return true;
    }
    move(id,x,y){
      if(!this.pointers.has(id)||!Number.isFinite(x)||!Number.isFinite(y))return;
      const previous=this.pointers.get(id);
      if(this.pointers.size===1){this.pointers.set(id,{x,y});this.rotate((x-previous.x)*1.2,(y-previous.y)*0.4);return;}
      const other=[...this.pointers.entries()].find(([key])=>key!==id)[1];
      const before=Math.hypot(previous.x-other.x,previous.y-other.y),after=Math.hypot(x-other.x,y-other.y);
      this.pointers.set(id,{x,y});if(before>=1&&after>=1)this.scale(after/before);
    }
    up(id){this.pointers.delete(id);}
  }
  function stageState({visible,recording,playing,pending}){
    if(!visible)return "paused";
    if(recording)return "listening";
    if(playing)return "speaking";
    if(pending)return "thinking";
    return "idle";
  }
  // Appearance is an explicit, session-only choice. These are scenery presets,
  // not inferred emotions, character traits, or model/wardrobe identities.
  const sceneryPresets=Object.freeze(["neutral","studio","focus","dialogue"]);
  function appearanceScene({manual,automatic,state}={}){
    const base=sceneryPresets.includes(manual)?manual:"neutral";
    if(automatic===true){
      if(state==="thinking")return "focus";
      if(state==="listening"||state==="speaking")return "dialogue";
    }
    return base;
  }
  const api={OrbitCamera,stageState,appearanceScene};
  if(typeof module!=="undefined"&&module.exports)module.exports=api;
  else root.K01AvatarStage=api;
})(globalThis);
