"use strict";
const $ = selector => document.querySelector(selector);
const {FOLDERS, memoryItems, textValue, SessionGate, taskLabels} = window.K01UI;
const gate = new SessionGate();
const loginScreen = $("#loginScreen"), mainApp = $("#mainApp"), loginForm = $("#loginForm");
const loginPassword = $("#loginPassword"), loginError = $("#loginError"), logoutButton = $("#logoutButton");
const chatHistory = [];
let authAttempt = 0, currentView = "home", chatBusy = false, memoryRecords = [], activeFolder = null;
let memoryAttempt = 0, agentAttempt = 0, agentBusy = false, loggingOut = false;

function state(selector, text, kind) {
  const el = $(selector);
  el.textContent = text;
  el.className = "state-" + kind;
}

const voiceStatus = $("#voiceStatus"), voiceStart = $("#voiceStart"), voiceStop = $("#voiceStop");
const voiceDiscard = $("#voiceDiscard"), preview = $("#voicePreview");
const voice = new window.K01VoiceRecorder.LocalVoiceRecorder({
  mediaDevices: window.isSecureContext ? navigator.mediaDevices : null,
  Recorder: window.MediaRecorder, urls: window.URL,
  onState: event => {
    const names = {idle: "Готово к записи", permission: "Ожидаю разрешение микрофона", recording: "Идёт запись · локально", stopping: "Завершение записи", ready: "Запись готова · только на устройстве", unavailable: "Микрофон недоступен в этом браузере", error: "Запись не получилась или превышен лимит"};
    voiceStatus.textContent = names[event.state] || "";
    voiceStart.disabled = !voice.available || !["idle", "ready", "error", "unavailable"].includes(event.state);
    voiceStop.disabled = event.state !== "recording";
    voiceDiscard.disabled = !["permission", "recording", "stopping", "ready"].includes(event.state);
    if (event.state === "ready") { preview.src = event.url; preview.hidden = false; }
    else if (event.state === "idle" || event.state === "error") {
      preview.pause(); preview.removeAttribute("src"); preview.hidden = true;
    }
  },
});
voiceStart.addEventListener("click", () => { if (gate.active && currentView === "chat") void voice.start(); });
voiceStop.addEventListener("click", () => voice.stop());
voiceDiscard.addEventListener("click", () => voice.reset());
window.addEventListener("pagehide", () => { gate.end(); resetPrivate(); mainApp.hidden=true; loginScreen.hidden=false; });
window.addEventListener("pageshow", event => { if (event.persisted) void checkSession(); });
document.addEventListener("visibilitychange", () => { if (document.hidden) voice.reset(); });

function resetPrivate() {
  chatHistory.length = 0; chatBusy = false; loginPassword.value = "";
  $("#chatForm button").disabled = false; $("#messageInput").value = "";
  $("#messages").replaceChildren();
  addMessage("Канал готов. Напиши Ксюше, чтобы обратиться к серверному ядру.", "assistant", false);
  memoryRecords = []; activeFolder = null; memoryAttempt++; agentAttempt++; agentBusy = false;
  setAgentButtons(false);
  $("#memorySearch").value = ""; $("#memoryBranches").hidden = false; $("#folderPanel").hidden = true;
  $("#folderItems").replaceChildren(); $("#folderTitle").textContent = ""; $("#folderCount").textContent = "";
  $("#memoryCount").textContent = "Не загружено"; $("#memoryStatus").textContent = "";
  $("#agentTaskList").replaceChildren(); $("#agentStatus").textContent = "Не загружено";
  document.querySelectorAll(".branch small").forEach(el => {el.textContent = "Не загружено";});
  state("#coreState", "Не проверено", "warn"); $("#coreDetail").textContent = "Проверка API";
  state("#memoryState", "Не проверено", "warn"); $("#memoryDetail").textContent = "Открой раздел памяти";
  state("#voiceState", "Не проверено", "muted"); $("#voiceDetail").textContent = "Проверка возможностей";
  voice.reset();
}
function showLogin(message = "") {
  gate.end(); resetPrivate();
  mainApp.hidden = true; loginScreen.hidden = false;
  loginError.textContent = message; loginError.hidden = !message;
}
function showAuthenticated() {
  gate.start();
  loginScreen.hidden = true; mainApp.hidden = false;
  $("#connectionText").textContent = "Защищённая сессия активна";
  $(".status-right").textContent = "SECURE";
  $(".chat-status span").textContent = "Защищённый канал";
  voice.reset(); showView("home"); void refreshStatus();
}
function apiError(payload, fallback) { return typeof payload?.detail === "string" ? payload.detail : fallback; }
async function api(path, options = {}) {
  const {epoch, signal} = gate.snapshot();
  if (!gate.valid(epoch)) return null;
  let response;
  try {
    response = await fetch(path, {...options, credentials:"same-origin", cache:"no-store", signal,
      headers:{Accept:"application/json", ...(options.headers || {})}});
  } catch (error) {
    if (!gate.valid(epoch)) return null;
    throw error;
  }
  if (!gate.valid(epoch)) return null;
  if (response.status === 401) { showLogin("Сессия истекла. Войди снова."); return null; }
  const payload = await response.json().catch(() => null);
  if (!gate.valid(epoch)) return null;
  if (!response.ok) throw new Error(apiError(payload, "Сервер не смог обработать запрос."));
  if (payload === null) throw new Error("Сервер вернул непонятный ответ.");
  return payload;
}
async function checkSession() {
  const attempt = ++authAttempt;
  try {
    const response = await fetch("/auth/session", {credentials:"same-origin", cache:"no-store", headers:{Accept:"application/json"}});
    if (attempt !== authAttempt) return;
    if (response.ok) { showAuthenticated(); return; }
  } catch (_) {}
  if (attempt === authAttempt) showLogin();
}
loginForm.addEventListener("submit", async event => {
  event.preventDefault();
  if (loggingOut) return;
  const attempt = ++authAttempt;
  const button = loginForm.querySelector("button");
  button.disabled = true; button.textContent = "Проверка…"; loginError.hidden = true;
  try {
    const response = await fetch("/auth/session", {method:"POST", credentials:"same-origin", cache:"no-store",
      headers:{"Content-Type":"application/json", Accept:"application/json"}, body:JSON.stringify({password:loginPassword.value})});
    if (attempt !== authAttempt) return;
    if (!response.ok) { const data = await response.json().catch(() => ({})); throw new Error(response.status === 401 ? "Неверный пароль." : apiError(data, "Не удалось войти.")); }
    if (attempt === authAttempt) { loginPassword.value = ""; showAuthenticated(); }
  } catch (error) { if (attempt === authAttempt) showLogin(error.message || "Сервер недоступен."); }
  finally { if (attempt === authAttempt) { button.disabled = false; button.textContent = "Войти в K-01"; } }
});
logoutButton.addEventListener("click", async () => {
  logoutButton.disabled = true; loggingOut = true;
  ++authAttempt;
  showLogin("Завершение сессии…");
  const button = loginForm.querySelector("button"); button.disabled = true;
  try {
    const response = await fetch("/auth/session", {method:"DELETE", credentials:"same-origin", cache:"no-store"});
    loginError.textContent = response.ok ? "Сессия завершена." : "Сервер не подтвердил выход. Не оставляй устройство без присмотра.";
  } catch (_) { loginError.textContent = "Нет связи: сервер не подтвердил выход."; }
  finally { logoutButton.disabled = false; loggingOut = false; button.disabled = false; }
});

const views = ["home","chat","memory","work","more"];
function showView(name) {
  if (!views.includes(name)) return;
  if (name !== "chat") voice.reset();
  currentView = name;
  for (const view of views) { const el = $("#" + view + "View"); el.hidden = view !== name; el.classList.toggle("active", view === name); }
  document.querySelectorAll(".nav-item").forEach(button => {
    button.classList.toggle("active", button.dataset.view === name);
    if (button.dataset.view === name) button.setAttribute("aria-current", "page"); else button.removeAttribute("aria-current");
  });
  window.scrollTo({top:0, behavior:"smooth"});
  if (gate.active && name === "memory") void loadMemory();
  if (gate.active && name === "work") void loadTasks();
}
document.querySelectorAll("[data-view]").forEach(button => button.addEventListener("click", () => showView(button.dataset.view)));

async function refreshStatus() {
  const {epoch} = gate.snapshot();
  try {
    const data = await api("/health");
    if (data && gate.valid(epoch)) {
      state("#coreState", data.status === "healthy" ? "API доступен" : "Требует проверки", data.status === "healthy" ? "ok" : "warn");
      $("#coreDetail").textContent = data.ai_configured ? "Модель настроена (не проверена)" : "Модель не настроена";
    }
  } catch (_) { if (gate.valid(epoch)) state("#coreState", "Недоступен", "warn"); }
  try {
    const data = await api("/voice/capabilities");
    if (data && gate.valid(epoch)) {
      const configured = data.transcription || data.synthesis;
      state("#voiceState", configured ? "Провайдер настроен" : (voice.available ? "Локальная запись" : "Микрофон недоступен"), configured ? "ok" : "muted");
      $("#voiceDetail").textContent = configured ? "Реальная речь требует проверки" : "Серверная речь выключена";
      $("#voiceNotice").textContent = "Запись остаётся на устройстве. Серверное распознавание не используется этим интерфейсом.";
    }
  } catch (_) { if (gate.valid(epoch)) state("#voiceState", "Не проверено", "warn"); }
}

const form = $("#chatForm"), input = $("#messageInput"), messages = $("#messages");
function addMessage(text, kind, scroll = true) {
  const article = document.createElement("article"); article.className = "message " + kind;
  const label = document.createElement("small"); label.textContent = kind === "user" ? "ВЫ" : "K-01";
  const body = document.createElement("p"); body.textContent = text; article.append(label, body); messages.append(article);
  if (scroll) article.scrollIntoView({behavior:"smooth",block:"nearest"});
}
form.addEventListener("submit", async event => {
  event.preventDefault();
  const value = input.value.trim(), {epoch} = gate.snapshot();
  if (!value || chatBusy || !gate.valid(epoch)) return;
  chatBusy = true; addMessage(value,"user"); input.value = "";
  const send = form.querySelector("button"); send.disabled = true;
  try {
    const data = await api("/chat", {method:"POST", headers:{"Content-Type":"application/json"},
      body:JSON.stringify({message:value, history:chatHistory})});
    if (!data || !gate.valid(epoch)) return;
    const answer = typeof data.answer === "string" ? data.answer : "Сервер вернул пустой ответ.";
    chatHistory.push({role:"user",content:value},{role:"assistant",content:answer});
    while (chatHistory.length > 20) chatHistory.shift();
    addMessage(answer,"assistant");
  } catch (error) { if (gate.valid(epoch)) addMessage("Не удалось получить ответ: " + error.message,"assistant"); }
  finally { if (gate.valid(epoch)) { chatBusy = false; send.disabled = false; } }
});
input.addEventListener("input", () => { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight,120)+"px"; });

const panel = $("#folderPanel"), branches = $("#memoryBranches"), search = $("#memorySearch");
function renderMemory() {
  const query = search.value.trim();
  $("#memoryCount").textContent = memoryRecords.length + " активных записей";
  document.querySelectorAll(".branch").forEach(button => {
    button.querySelector("small").textContent = memoryItems(memoryRecords, button.dataset.folder).length + " записей";
  });
  const detail = activeFolder || query;
  panel.hidden = !detail; branches.hidden = !!detail;
  if (!detail) return;
  const items = memoryItems(memoryRecords, activeFolder, query);
  $("#folderTitle").textContent = activeFolder ? FOLDERS[activeFolder].title : "Результаты поиска";
  $("#folderCount").textContent = items.length + " записей";
  const list = $("#folderItems"); list.replaceChildren();
  if (!items.length) { const el = document.createElement("p"); el.className = "muted"; el.textContent = "Записей нет."; list.append(el); }
  for (const item of items.slice(0,100)) {
    const row = document.createElement("article"); row.className = "folder-item";
    const title = document.createElement("b"); title.textContent = item.title || "Запись";
    const content = document.createElement("small"); const value = textValue(item.content);
    content.textContent = value.length > 2000 ? value.slice(0,2000) + "…" : value;
    row.append(title, content); list.append(row);
  }
  if (items.length > 100) { const note=document.createElement("p"); note.className="muted"; note.textContent="Показаны первые 100 записей. Уточни поиск."; list.append(note); }
}
async function loadMemory() {
  const {epoch} = gate.snapshot(), attempt = ++memoryAttempt;
  $("#memoryStatus").textContent = "Загрузка…";
  try {
    const data = await api("/v2/memory");
    if (!gate.valid(epoch) || attempt !== memoryAttempt) return;
    if (!Array.isArray(data)) throw new Error("Некорректный ответ памяти.");
    memoryRecords = memoryItems(data); renderMemory();
    $("#memoryStatus").textContent = "Актуально";
    state("#memoryState", "API доступен", "ok"); $("#memoryDetail").textContent = memoryRecords.length + " активных записей";
  } catch (error) {
    if (!gate.valid(epoch) || attempt !== memoryAttempt) return;
    memoryRecords = []; renderMemory(); $("#memoryStatus").textContent = error.message || "Память недоступна";
    state("#memoryState", "Недоступна", "warn"); $("#memoryDetail").textContent = "Проверь сервер";
  }
}
document.querySelectorAll(".branch").forEach(button => button.addEventListener("click", () => { activeFolder = button.dataset.folder; renderMemory(); }));
$("#folderBack").addEventListener("click", () => { activeFolder = null; search.value = ""; renderMemory(); });
search.addEventListener("input", () => { activeFolder = null; renderMemory(); });
$("#memoryRefresh").addEventListener("click", () => { if (gate.active) void loadMemory(); });

function setAgentButtons(disabled) { ["#agentAdd","#agentRun","#agentRefresh"].forEach(sel => { $(sel).disabled = disabled; }); }
function renderTasks(tasks) {
  const list = $("#agentTaskList"); list.replaceChildren();
  if (!tasks.length) { const el=document.createElement("p"); el.className="muted"; el.textContent="Очередь пуста."; list.append(el); }
  for (const task of tasks) {
    const row=document.createElement("article"); row.className="task-row";
    const title=document.createElement("b"); title.textContent=task.tool === "clock.now" ? "Текущее время" : task.tool;
    const status=document.createElement("small"); status.textContent=taskLabels[task.status] || "Неизвестный статус";
    row.append(title,status);
    if (task.result) { const result=document.createElement("small"); result.textContent=textValue(task.result); row.append(result); }
    if (task.status === "queued") { const cancel=document.createElement("button"); cancel.type="button"; cancel.textContent="Отменить"; cancel.addEventListener("click", () => void agentAction("/agent/tasks/"+encodeURIComponent(task.id), {method:"DELETE"})); row.append(cancel); }
    list.append(row);
  }
}
async function loadTasks() {
  const {epoch}=gate.snapshot(), attempt=++agentAttempt;
  $("#agentStatus").textContent="Загрузка…";
  try {
    const data=await api("/agent/tasks");
    if (!gate.valid(epoch)||attempt!==agentAttempt) return;
    if (!Array.isArray(data)) throw new Error("Некорректный ответ очереди.");
    renderTasks(data); $("#agentStatus").textContent=data.length+" задач";
  } catch (error) {
    if (!gate.valid(epoch)||attempt!==agentAttempt) return;
    $("#agentTaskList").replaceChildren(); $("#agentStatus").textContent=error.message||"Очередь недоступна";
  }
}
async function agentAction(path, options) {
  const {epoch}=gate.snapshot();
  if (agentBusy||!gate.valid(epoch)) return;
  agentBusy=true; setAgentButtons(true);
  try { const result=await api(path,options); if (result&&gate.valid(epoch)) await loadTasks(); }
  catch (error) { if (gate.valid(epoch)) $("#agentStatus").textContent=error.message; }
  finally { if (gate.valid(epoch)) { agentBusy=false; setAgentButtons(false); } }
}
$("#agentAdd").addEventListener("click", () => void agentAction("/agent/tasks", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({tool:"clock.now",arguments:{}})}));
$("#agentRun").addEventListener("click", () => void agentAction("/agent/tasks/run-one",{method:"POST"}));
$("#agentRefresh").addEventListener("click", () => void loadTasks());

const installButton=$("#installButton"); let deferredInstall=null;
window.addEventListener("beforeinstallprompt",event=>{event.preventDefault();deferredInstall=event;installButton.hidden=false;});
installButton.addEventListener("click",async()=>{if(!deferredInstall)return;deferredInstall.prompt();await deferredInstall.userChoice;deferredInstall=null;installButton.hidden=true;});
if("serviceWorker" in navigator) window.addEventListener("load",()=>navigator.serviceWorker.register("./sw.js").catch(()=>{}));
window.addEventListener("load",checkSession);
