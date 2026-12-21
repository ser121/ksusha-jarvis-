const views=["home","chat","memory","work","more"];
const navButtons=[...document.querySelectorAll("[data-view]")];
function showView(name){
  if(!views.includes(name))return;
  for(const view of views){const el=document.querySelector("#"+view+"View");el.hidden=view!==name;el.classList.toggle("active",view===name)}
  document.querySelectorAll(".nav-item").forEach(button=>button.classList.toggle("active",button.dataset.view===name));
  window.scrollTo({top:0,behavior:"smooth"});
}
navButtons.forEach(button=>button.addEventListener("click",()=>showView(button.dataset.view)));
const form=document.querySelector("#chatForm"),input=document.querySelector("#messageInput"),messages=document.querySelector("#messages");
function addMessage(text,kind){
  const article=document.createElement("article");article.className="message "+kind;
  const label=document.createElement("small");label.textContent=kind==="user"?"ВЫ":"K-01";
  const body=document.createElement("p");body.textContent=text;article.append(label,body);messages.append(article);
  article.scrollIntoView({behavior:"smooth",block:"nearest"});
}
form.addEventListener("submit",event=>{
  event.preventDefault();const value=input.value.trim();if(!value)return;
  addMessage(value,"user");input.value="";
  addMessage("Это локальный макет. Серверная модель ещё не подключена, поэтому сообщение не отправлено и не обработано ИИ.","assistant");
});
input.addEventListener("input",()=>{input.style.height="auto";input.style.height=Math.min(input.scrollHeight,120)+"px"});
const demoFolders={
  people:{title:"Люди и отношения",items:[["Профили","Личные карточки и связи людей."],["События","Важные даты и совместная история."],["Контакты","Связанные записи и заметки."]]},
  projects:{title:"Проекты",items:[["K-01 — Джарвис","Архитектура, интерфейс, память и голос."],["Рабочие проекты","Клиентские задачи и цифровые продукты."],["Идеи продуктов","Концепции для будущей разработки."]]},
  tasks:{title:"Задачи и планы",items:[["Текущие задачи","Активные действия и ближайшие шаги."],["План разработки","Этапы и контрольные точки K-01."],["Архив","Завершённые задачи и результаты."]]},
  ideas:{title:"Мысли и идеи",items:[["Концепции","Наброски и новые направления."],["Наблюдения","Заметки для последующего анализа."],["На проверку","Идеи, требующие уточнения."]]},
  knowledge:{title:"Знания",items:[["Техническая база","Документация и архитектурные решения."],["Справочные материалы","Сохранённые источники и выдержки."],["Обучение","Темы и материалы для изучения."]]},
  notes:{title:"Заметки",items:[["Личные заметки","Отдельные записи и напоминания."],["Рабочие заметки","Черновики и протоколы."],["Документы","Файлы, связанные с проектами."]]}
};
const panel=document.querySelector("#folderPanel"),branches=document.querySelector("#memoryBranches");
function openFolder(key){
  const folder=demoFolders[key];if(!folder)return;
  document.querySelector("#folderTitle").textContent=folder.title;
  document.querySelector("#folderCount").textContent=folder.items.length+" демо-папки";
  const list=document.querySelector("#folderItems");list.replaceChildren();
  for(const [title,description] of folder.items){const row=document.createElement("article");row.className="folder-item";const name=document.createElement("b");name.textContent=title;const detail=document.createElement("small");detail.textContent=description;row.append(name,detail);list.append(row)}
  panel.hidden=false;branches.hidden=true;panel.scrollIntoView({behavior:"smooth",block:"nearest"});
}
document.querySelectorAll(".branch").forEach(button=>button.addEventListener("click",()=>openFolder(button.dataset.folder)));
document.querySelector("#folderBack").addEventListener("click",()=>{panel.hidden=true;branches.hidden=false});
document.querySelector("#memorySearch").addEventListener("input",event=>{
  const query=event.target.value.trim().toLocaleLowerCase("ru");
  document.querySelectorAll(".branch").forEach(button=>button.hidden=!button.textContent.toLocaleLowerCase("ru").includes(query));
});
const installButton=document.querySelector("#installButton");let deferredInstall=null;
window.addEventListener("beforeinstallprompt",event=>{event.preventDefault();deferredInstall=event;installButton.hidden=false});
installButton.addEventListener("click",async()=>{if(!deferredInstall)return;deferredInstall.prompt();await deferredInstall.userChoice;deferredInstall=null;installButton.hidden=true});
if("serviceWorker" in navigator)window.addEventListener("load",()=>navigator.serviceWorker.register("./sw.js").catch(()=>{}));
