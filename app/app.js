const form=document.querySelector("#chatForm");
const input=document.querySelector("#messageInput");
const messages=document.querySelector("#messages");
const installButton=document.querySelector("#installButton");
let deferredInstall=null;

function addMessage(text,kind){
  const article=document.createElement("article");
  article.className="message "+kind;
  const label=document.createElement("div");
  label.className="message-label";
  label.textContent=kind==="user"?"ВЫ":"K-01";
  const body=document.createElement("p");
  body.textContent=text;
  article.append(label,body);
  messages.append(article);
  article.scrollIntoView({behavior:"smooth",block:"nearest"});
}

form.addEventListener("submit",event=>{
  event.preventDefault();
  const value=input.value.trim();
  if(!value)return;
  addMessage(value,"user");
  input.value="";
  addMessage("Сообщение отображено в локальном прототипе. Серверное ядро ещё не подключено, поэтому я пока не могу обработать запрос как ИИ.","assistant");
});

input.addEventListener("input",()=>{
  input.style.height="auto";
  input.style.height=Math.min(input.scrollHeight,120)+"px";
});

document.querySelector("#memoryNav").addEventListener("click",()=>{
  addMessage("Раздел памяти появится после подключения защищённого API. Сейчас реальные записи SQLite не загружаются в приложение.","assistant");
});
document.querySelector("#settingsNav").addEventListener("click",()=>{
  addMessage("Настройки подключения появятся после реализации серверной авторизации. Не вводи API-ключи провайдера в это приложение.","assistant");
});

window.addEventListener("beforeinstallprompt",event=>{
  event.preventDefault();
  deferredInstall=event;
  installButton.hidden=false;
});
installButton.addEventListener("click",async()=>{
  if(!deferredInstall)return;
  deferredInstall.prompt();
  await deferredInstall.userChoice;
  deferredInstall=null;
  installButton.hidden=true;
});

if("serviceWorker" in navigator){
  window.addEventListener("load",()=>navigator.serviceWorker.register("./sw.js").catch(()=>{}));
}