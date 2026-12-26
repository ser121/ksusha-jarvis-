/* Explicit local WebAuthn platform capability check only. No credential ceremony or network. */
(function(root){"use strict";
const TIMEOUT_MS=5000;
const STATUS=Object.freeze({
  initial:"Не проверено. Проверка только вручную.",
  insecure:"Браузер не считает этот контекст защищённым. Проверка WebAuthn не выполнялась.",
  unsupported:"В этом браузере API проверки платформенного аутентификатора недоступен.",
  pending:"Проверяю локальный API браузера…",
  available:"Браузер сообщил о доступности платформенного аутентификатора с проверкой пользователя. Face ID и ключ доступа K-01 не проверены и не настроены.",
  unavailable:"Браузер не сообщил о доступном платформенном аутентификаторе с проверкой пользователя. Это не доказывает отсутствие Face ID.",
  unverified:"Локальная проверка не дала подтверждённого результата. Автоматического повтора нет.",
  timeout:"Локальная проверка не завершилась за 5 секунд. Автоматического повтора нет."
});
class PlatformAuthPanel{
  constructor({get,active,secure,credential,setTimer=root.setTimeout.bind(root),clearTimer=root.clearTimeout.bind(root)}){
    Object.assign(this,{get,active,secure,credential,setTimer,clearTimer});this.current=null;this.timer=null;
    get("platformAuthCheck").addEventListener("click",()=>void this.check());this.close();
  }
  refresh(){this.get("platformAuthCheck").disabled=!this.active()||!!this.current;}
  status(key){this.get("platformAuthStatus").textContent=STATUS[key];}
  invalidate(){this.current=null;if(this.timer!==null)this.clearTimer(this.timer);this.timer=null;}
  close(){this.invalidate();this.status("initial");this.refresh();}
  finish(run,key){
    if(this.current!==run)return;
    if(!this.active()){this.close();return;}
    this.invalidate();this.status(key);this.refresh();
  }
  async check(){
    if(!this.active()||this.current)return;
    // Do not access a device capability at all before explicit click/secure-context check.
    let candidate,method;
    try{
      if(this.secure()!==true){this.status("insecure");return;}
      candidate=this.credential();method=candidate?.isUserVerifyingPlatformAuthenticatorAvailable;
      if(typeof method!=="function"){this.status("unsupported");return;}
    }catch(_){this.status("unverified");return;}
    const run={};this.current=run;this.status("pending");this.refresh();
    try{
      this.timer=this.setTimer(()=>this.finish(run,"timeout"),TIMEOUT_MS);
      const result=method.call(candidate);
      if(!result||typeof result.then!=="function"){this.finish(run,"unverified");return;}
      const available=await result;
      this.finish(run,available===true?"available":available===false?"unavailable":"unverified");
    }catch(_){this.finish(run,"unverified");}
  }
}
const api={PlatformAuthPanel,STATUS,TIMEOUT_MS};if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.K01PlatformAuthUI=api;
})(globalThis);
