"use strict";
const $ = selector => document.querySelector(selector);
const {FOLDERS, memoryItems, textValue, russianCount, SessionGate, taskLabels, MEMORY_PAGE_LIMIT, MEMORY_PAGE_BYTES, validateMemoryPage, boundedJson, folderCount} = window.K01UI;
const gate = new SessionGate();
const loginScreen = $("#loginScreen"), mainApp = $("#mainApp"), loginForm = $("#loginForm");
const loginPassword = $("#loginPassword"), loginError = $("#loginError"), logoutButton = $("#logoutButton");
const chatHistory = [];
// Only a non-sensitive local UI lock, not a session token or server-side revocation.
const OWNER_LOGIN_REQUIRED_KEY = "k01-require-owner-login";
const OWNER_LOGIN_REQUIRED_NOTICE = "Для защиты данных необходим повторный вход. Если выход не подтвердился, серверная сессия могла сохраниться.";
function ownerLoginRequired() {
  try {
    if(window.localStorage.getItem(OWNER_LOGIN_REQUIRED_KEY)!==null||window.sessionStorage.getItem(OWNER_LOGIN_REQUIRED_KEY)!==null)return true;
    // Detect write-denied/full storage as well as read-denied storage. No token, content, or durable probe.
    const probe="k01-owner-login-storage-probe";
    window.localStorage.setItem(probe,"1");window.localStorage.removeItem(probe);
    return false;
  } catch (_) {return true;}
}
function requireOwnerLogin() {
  // The tab-scoped copy protects reload if the origin-wide store temporarily rejects writes.
  try {window.localStorage.setItem(OWNER_LOGIN_REQUIRED_KEY,"1");} catch (_) {}
  try {window.sessionStorage.setItem(OWNER_LOGIN_REQUIRED_KEY,"1");} catch (_) {}
}
function clearOwnerLoginRequired() {
  try {window.localStorage.removeItem(OWNER_LOGIN_REQUIRED_KEY);} catch (_) {}
  try {window.sessionStorage.removeItem(OWNER_LOGIN_REQUIRED_KEY);} catch (_) {}
}
const AUTH_REQUEST_MS = 15000, AUTH_RESPONSE_BYTES = 4096;
let authController=null;
const SESSION_REJECTED_NOTICE="Сервер не подтвердил сессию. Она могла истечь или браузер не передал защищённый cookie. Войди снова.";
function browserTransportAllowed(){
  const location=window.location;
  return location.protocol==="https:"||(location.protocol==="http:"&&["localhost","127.0.0.1","[::1]"].includes(location.hostname));
}
function startAuthAttempt(){
  authController?.abort();
  const controller=new AbortController();authController=controller;
  const attempt=++authAttempt;
  const timer=setTimeout(()=>controller.abort(),AUTH_REQUEST_MS);
  return {attempt,controller,timer};
}
function finishAuthAttempt({controller,timer}){clearTimeout(timer);if(authController===controller)authController=null;}
function invalidateAuth(){++authAttempt;authController?.abort();authController=null;}
async function sessionConfirmation(response,signal){
  if(!response.ok)return false;
  try {return (await boundedJson(response,AUTH_RESPONSE_BYTES,signal))?.status==="authenticated";}
  catch(_){return false;}
}
const AUTH_CONNECTION_NOTICE="Нет подтверждения связи с сервером. Проверь соединение или SSH-туннель и обнови страницу. Пароль автоматически не отправляется повторно.";
const COOKIE_NOTICE="Пароль принят, но браузер не подтвердил защищённую сессию. Возможно, он не сохранил Secure-cookie при HTTP-просмотре. Нужен доверенный HTTPS-адрес. Не отключай защиту cookie.";
let authAttempt = 0, currentView = "home", chatBusy = false, memoryRecords = [], activeFolder = null;
let chatRequest=null,chatRestorable=null;
let memoryAttempt = 0, agentAttempt = 0, agentBusy = false, loggingOut = false;
let agentCancelButtons=[],agentRead=null,workerRead=null,agentPage=null,agentFilter="all",agentLegacySchema=null,agentLegacyAllowed=false,agentReady=false;
const agentStatusAPI=window.K01AgentStatus;
let notificationFeed=null,planPreview=null,planRuntimePanel=null,coreReadinessPanel=null,platformAuthPanel=null,textStatsPanel=null,projectDraftPanel=null;
let manualMemoryDraft=null;
let memoryLoaded = false, memoryLoadStatus="unloaded", searchTimer = null, searchController = null, rankedState = null;
let memoryPage=null,memoryPageController=null;
const SEARCH_LIMIT = 20, SEARCH_DELAY = 300, REVIEW_LIMIT = 20;
let reviewOpen = false, reviewBusy = false, reviewSnapshot = null, reviewChoice = null;
let reviewController = null, reviewRenderVersion = 0;
let reviewDecisionInFlight=false, reviewDecisionInterrupted=false;
const REVIEW_INTERRUPTED_NOTICE="Предыдущая отправка решения была прервана. Сервер мог применить его; запрос повторно не отправлен. Проверь актуальный список.";

function state(selector, text, kind) {
  const el = $(selector);
  el.textContent = text;
  el.className = "state-" + kind;
}

const voiceStatus = $("#voiceStatus"), voiceStart = $("#voiceStart"), voiceStop = $("#voiceStop");
const voiceDiscard = $("#voiceDiscard"), preview = $("#voicePreview");
const voiceTranscribe = $("#voiceTranscribe"), voiceTranscribeStatus = $("#voiceTranscribeStatus");
const voiceDraft = $("#voiceDraft"), voiceDraftPanel = $("#voiceDraftPanel");
let speechCapabilities = null, sttController = null, turnPreview=null;
const speechPanel = $("#speechPanel"), speechText = $("#speechText"), speechStatus = $("#speechStatus");
const speechSend = $("#speechSend"), speechPreview = $("#speechPreview");
let ttsController = null, speechUrl = null, avatarPlayback=false;
const localSpeechVoice=$("#localSpeechVoice"),localSpeechInspect=$("#localSpeechInspect"),localSpeechSpeak=$("#localSpeechSpeak"),localSpeechStop=$("#localSpeechStop");
const localSpeechActive=()=>gate.active&&currentView==="chat"&&!document.hidden&&!speechPanel.hidden;
const localSpeech=new window.K01LocalSpeech.LocalSpeech({synthesis:window.speechSynthesis,Utterance:window.SpeechSynthesisUtterance,
  active:localSpeechActive,onStatus:text=>$("#localSpeechStatus").textContent=text,onChange:()=>{refreshSpeechButton();syncAvatarStage();}});
function voiceCaptureActive(){return ["permission","recording","stopping"].includes(voice.state);}
function refreshLocalSpeech(){
  localSpeechInspect.disabled=!localSpeechActive()||!!localSpeech.current||localSpeech.stopUnconfirmed;
  localSpeechVoice.disabled=!localSpeechActive()||!localSpeech.rows.length||!!localSpeech.current||localSpeech.stopUnconfirmed;
  localSpeechSpeak.disabled=!localSpeech.canSpeak(speechText.value)||!!ttsController||voiceCaptureActive();
  localSpeechStop.disabled=!(localSpeech.current||localSpeech.stopUnconfirmed);
}
function clearLocalSpeech(){
  localSpeech.reset();localSpeechVoice.replaceChildren();const option=document.createElement("option");option.textContent="Выбрать голос";option.value="";localSpeechVoice.append(option);localSpeechVoice.value="";refreshLocalSpeech();
}
localSpeechInspect.addEventListener("click",()=>{
  if(!localSpeechActive()||localSpeech.current||localSpeech.stopUnconfirmed)return;
  const rows=localSpeech.inspect();localSpeechVoice.replaceChildren();
  const option=document.createElement("option");option.textContent="Выбрать голос";option.value="";localSpeechVoice.append(option);
  rows.forEach((row,index)=>{const entry=document.createElement("option");entry.value=String(index);entry.textContent=row.name+" ("+row.lang+")";localSpeechVoice.append(entry);});
  localSpeechVoice.value="";refreshLocalSpeech();
});
localSpeechVoice.addEventListener("change",()=>localSpeech.choose(/^\d{1,3}$/.test(localSpeechVoice.value)?Number(localSpeechVoice.value):-1));
localSpeechSpeak.addEventListener("click",()=>{
  if(!localSpeech.canSpeak(speechText.value)||ttsController||voiceCaptureActive())return;
  clearSpeechAudio();preview.pause();localSpeech.speak(speechText.value);
});
localSpeechStop.addEventListener("click",()=>localSpeech.stop());
$("#speechOpen").addEventListener("click",()=>selectSpeech("",gate.snapshot().epoch));
function canSynthesize() {
  const c = speechCapabilities;
  return !!(c && c.synthesis === true && c.synthesis_external === true && c.locale === "ru-RU" &&
    c.synthesis_audio_type === "audio/mpeg" && c.max_synthesis_chars === 500 && window.K01VoiceOutput);
}
function speechTextValid() {
  const text = speechText.value.trim();
  return text && [...text].length <= 500 && !/[\uD800-\uDFFF]/u.test(text);
}
function refreshSpeechButton() {
  speechSend.disabled = !(gate.active && !speechPanel.hidden && canSynthesize() && speechTextValid() && !ttsController && !voiceCaptureActive() && !localSpeech.stopUnconfirmed);refreshLocalSpeech();
}
function clearSpeechAudio() {
  ttsController?.abort(); ttsController = null;
  speechPreview.pause(); speechPreview.removeAttribute("src"); speechPreview.hidden = true;
  if (speechUrl) window.URL.revokeObjectURL(speechUrl);
  speechUrl = null; avatarPlayback=false; syncAvatarStage();
}
function clearSynthesis() {
  clearSpeechAudio();clearLocalSpeech();
  speechText.value = ""; speechStatus.textContent = ""; speechPanel.hidden = true;
  refreshSpeechButton();
}
function selectSpeech(text,epoch) {
  if (!gate.valid(epoch) || currentView !== "chat" || document.hidden) return;
  clearSynthesis();
  speechText.value = text; speechPanel.hidden = false;
  updateSpeechText();
  speechPanel.scrollIntoView({behavior:"smooth",block:"nearest"});
}
function updateSpeechText() {
  if(localSpeech.current)localSpeech.stop();clearSpeechAudio();
  const count = [...speechText.value.trim()].length;
  speechStatus.textContent = !canSynthesize() ? "Серверное озвучивание недоступно." :
    !speechTextValid() ? "Для озвучивания нужен текст до 500 символов ("+count+")." :
    "Выбрано "+count+" символов. Отправка только с твоего согласия.";
  refreshSpeechButton();
}
speechText.addEventListener("input", updateSpeechText);
$("#speechClose").addEventListener("click", clearSynthesis);
speechSend.addEventListener("click", async () => {
  if (!gate.active || currentView !== "chat" || document.hidden || speechPanel.hidden ||
      !canSynthesize() || !speechTextValid() || ttsController || voiceCaptureActive() || localSpeech.stopUnconfirmed) return;
  if(!localSpeech.stop())return;clearSpeechAudio();
  const text = speechText.value.trim(), {epoch} = gate.snapshot();
  const body = JSON.stringify({text,confirm_external:true});
  if (new Blob([body]).size > 8192) {speechStatus.textContent = "Текст слишком большой."; return;}
  const controller = new AbortController();
  ttsController = controller; refreshSpeechButton(); syncAvatarStage();
  const valid = () => gate.valid(epoch) && currentView === "chat" && !document.hidden &&
    !speechPanel.hidden && speechText.value.trim() === text && ttsController === controller &&
    !controller.signal.aborted;
  speechStatus.textContent = "Запрашиваю озвучивание…";
  try {
    const response = await fetch("/voice/synthesize",{method:"POST",credentials:"same-origin",
      cache:"no-store",redirect:"error",signal:controller.signal,
      headers:{"Content-Type":"application/json",Accept:"audio/mpeg"},body});
    if (!valid()) {try {void response.body?.cancel().catch(()=>{});} catch (_) {} return;}
    if (response.status === 401) {showLogin(SESSION_REJECTED_NOTICE); return;}
    const audio = await window.K01VoiceOutput.readMp3(response,controller.signal);
    if (!valid()) return;
    speechUrl = window.URL.createObjectURL(audio);
    speechPreview.src = speechUrl; speechPreview.hidden = false;
    speechStatus.textContent = "Готово. Для прослушивания нажми Play.";
  } catch (_) {
    if (valid()) speechStatus.textContent = "Результат не получен. Запрос мог быть обработан. Автоматического повтора нет.";
  } finally {
    if (ttsController === controller) {ttsController = null; refreshSpeechButton(); syncAvatarStage();}
  }
});
preview.addEventListener("playing",()=>{if(voiceCaptureActive()||!localSpeech.stop())preview.pause();syncAvatarStage();});
for(const event of ["pause","ended","error","emptied"])preview.addEventListener(event,()=>syncAvatarStage());
const OfflineContext = window.OfflineAudioContext || window.webkitOfflineAudioContext;
function canTranscribe() {
  const c = speechCapabilities;
  return !!(c && c.transcription === true && c.transcription_external === true &&
    c.locale === "ru-RU" && c.transcription_audio_type === "audio/wav" &&
    c.transcription_sample_rate === 16000 && c.transcription_max_audio_bytes === 960044 &&
    typeof OfflineContext === "function" && window.K01VoicePCM);
}
function refreshVoiceButtons() {
  voiceTranscribe.disabled = !(gate.active && canTranscribe() && voice.state === "ready" && voice.blob && !sttController && !turnPreview?.busy);
  turnPreview?.refresh();
}
function clearVoiceDraft() {
  sttController?.abort(); sttController = null;
  voiceDraft.value = ""; voiceDraftPanel.hidden = true;
  voiceTranscribeStatus.textContent = "";
}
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
      clearVoiceDraft(); clearSynthesis();
    }
    turnPreview?.reset();refreshVoiceButtons();refreshSpeechButton(); syncAvatarStage();
  },
});
turnPreview=new window.K01VoiceTurnPreview.TurnPreview({
  get:id=>$("#"+id),element:name=>document.createElement(name),
  active:()=>gate.active&&currentView==="chat"&&!document.hidden,
  current:()=>voice.state==="ready"&&!!voice.blob&&!sttController&&typeof OfflineContext==="function"&&window.K01VoicePCM?{blob:voice.blob,generation:voice.generation,epoch:gate.snapshot().epoch}:null,
  valid:s=>gate.valid(s.epoch)&&voice.state==="ready"&&voice.generation===s.generation&&voice.blob===s.blob&&!sttController,
  convert:(blob,signal)=>window.K01VoicePCM.convertRecording(blob,OfflineContext,signal),
  stopPlayback:()=>{localSpeech.stop();for(const media of [preview,speechPreview]){if(!media.hidden){media.pause();try{media.currentTime=0;}catch(_){}}}avatarPlayback=false;syncAvatarStage();},
  onBusy:refreshVoiceButtons
});
voiceStart.addEventListener("click", () => {
  if(!gate.active||currentView!=="chat"||document.hidden||voiceCaptureActive())return;
  if(!localSpeech.stop()||localSpeech.synthesis?.speaking||localSpeech.synthesis?.pending){voiceStatus.textContent="Браузер не подтвердил остановку звука. Запись не запущена; повтори вручную после остановки.";return;}
  void voice.start();
});
voiceStop.addEventListener("click", () => voice.stop());
voiceDiscard.addEventListener("click", () => voice.reset());
voiceTranscribe.addEventListener("click", async () => {
  if (!gate.active || currentView !== "chat" || document.hidden || !canTranscribe() ||
      voice.state !== "ready" || !voice.blob || sttController || turnPreview?.busy) return;
  const {epoch} = gate.snapshot(), blob = voice.blob, generation = voice.generation;
  clearVoiceDraft();
  const controller = new AbortController();
  sttController = controller; refreshVoiceButtons(); syncAvatarStage();
  const valid = () => gate.valid(epoch) && currentView === "chat" && !document.hidden &&
    voice.generation === generation && voice.blob === blob && sttController === controller &&
    !controller.signal.aborted;
  let sent = false;
  voiceTranscribeStatus.textContent = "Локальное преобразование записи…";
  try {
    const wav = await window.K01VoicePCM.convertRecording(blob, OfflineContext, controller.signal);
    if (!valid() || !canTranscribe()) return;
    if (wav.type !== "audio/wav" || wav.size < 46 || wav.size > 960044) throw new Error("Invalid WAV");
    sent = true;
    voiceTranscribeStatus.textContent = "Распознавание через внешний сервис…";
    const data = await api("/voice/transcribe", {method:"POST",
      headers:{"Content-Type":"audio/wav","X-Voice-Confirm":"true"},
      body:wav, signal:controller.signal, redirect:"error"});
    if (!valid()) return;
    if (!data || typeof data.text !== "string" || !data.text.trim() || [...data.text].length > 2000)
      throw new Error("Invalid transcript");
    voiceDraft.value = data.text; voiceDraftPanel.hidden = false;
    voiceTranscribeStatus.textContent = "Готово. Проверь черновик; сообщение ещё не отправлено.";
  } catch (_) {
    if (valid()) voiceTranscribeStatus.textContent = sent ?
      "Результат не получен. Запрос мог быть обработан. Автоматического повтора нет." :
      "Не удалось преобразовать запись локально. Ничего не отправлено.";
  } finally {
    if (sttController === controller) { sttController = null; refreshVoiceButtons(); syncAvatarStage(); }
  }
});
$("#voiceUseDraft").addEventListener("click", () => {
  if (!gate.active || currentView !== "chat" || voiceDraftPanel.hidden) return;
  const text = voiceDraft.value.trim();
  if (!text || [...text].length > 2000) return;
  const combined = input.value ? input.value + "\n" + text : text;
  if (combined.length > 4000) {
    voiceTranscribeStatus.textContent = "В поле сообщения недостаточно места; черновик сохранён.";
    return;
  }
  input.value = combined; refreshChatRestore();
  voiceDraft.value = ""; voiceDraftPanel.hidden = true;
  voiceTranscribeStatus.textContent = "Добавлено в поле сообщения. Отправка только вручную.";
});
window.addEventListener("pagehide", event => { invalidateAuth();if(!loggingOut){const button=loginForm.querySelector("button");button.disabled=false;button.textContent="Войти в K-01";}gate.end(); resetPrivate({preserveReminderUncertainty:event?.persisted===true&&!loggingOut}); mainApp.hidden=true; loginScreen.hidden=false; });
window.addEventListener("pageshow", event => { if (event.persisted) void checkSession(); });
document.addEventListener("visibilitychange", () => {
  if(document.hidden){
    if(!gate.active&&authController&&!loggingOut){invalidateAuth();showLogin("Проверка сессии прервана. Обнови страницу или войди снова.");const button=loginForm.querySelector("button");button.disabled=false;button.textContent="Войти в K-01";}
    if(currentView==="chat")closeChatInteraction(true);
    clearSynthesis();resetNeuralCamera();closeAvatarMode();voice.reset();
    coreReadinessPanel?.close();platformAuthPanel?.close();textStatsPanel?.close();projectDraftPanel?.close();
    if(currentView==="work"){taskControls.close();reminders.close();clearAgentObservation();}if(editSelection?.saving)editRefreshOnVisible=true;closeMemoryEdit();
    if(currentView==="memory"){
      manualMemoryDraft?.close();clearSuggestionReview();realFolderBrowser.close();cancelMemoryPage();cancelMemorySearch();memoryAttempt++;memoryRecords=[];memoryPage=null;memoryLoaded=false;memoryLoadStatus="unloaded";clearNeuralSaved();renderMemory();
    }else renderNeuralMap();
  }else{
    syncAvatarStage();renderNeuralMap();coreReadinessPanel?.refresh();platformAuthPanel?.refresh();
    if(editRefreshOnVisible){editRefreshOnVisible=false;refreshMemoryAfterEdit();}
    else if(gate.active&&currentView==="memory"){void loadMemory();if(search.value.trim())scheduleMemorySearch();}
    else if(gate.active&&currentView==="work"){void openAgentWork();}
  }
});

function resetPrivate({preserveReminderUncertainty=false}={}) {
  taskControls.close();reminders.close({resetSession:!preserveReminderUncertainty});realFolderBrowser.close();clearAgentObservation();coreReadinessPanel?.close();platformAuthPanel?.close();textStatsPanel?.close();projectDraftPanel?.close();
  closeChatInteraction(false);
  chatHistory.length = 0; chatBusy = false; loginPassword.value = "";
  $("#chatForm button").disabled = false; $("#messageInput").value = "";
  $("#messages").replaceChildren();
  addMessage("Канал готов. Напиши Ксюше, чтобы обратиться к серверному ядру.", "assistant", false);
  cancelMemoryPage(); memoryRecords = []; memoryLoaded = false; memoryPage=null; memoryLoadStatus="unloaded"; activeFolder = null; cancelMemorySearch(); clearNeuralSaved(); resetNeuralCamera(); renderNeuralMap(); memoryAttempt++; agentAttempt++; agentBusy = false;
  setAgentButtons(false); manualMemoryDraft?.close();clearSuggestionReview();reviewDecisionInterrupted=false; closeMemoryEdit(); editRefreshOnVisible=false;
  $("#memorySearch").value = ""; $("#memoryBranches").hidden = false; $("#folderPanel").hidden = true;
  $("#folderItems").replaceChildren(); $("#folderTitle").textContent = ""; $("#folderCount").textContent = "";
  $("#memoryCount").textContent = "Не загружено"; $("#memoryStatus").textContent = ""; $("#memorySearchStatus").textContent = "";
  $("#agentTaskList").replaceChildren(); $("#agentStatus").textContent = "Не загружено";
  document.querySelectorAll(".branch small").forEach(el => {el.textContent = "Не загружено";});
  state("#coreState", "Не проверено", "warn"); $("#coreDetail").textContent = "Проверка API";
  state("#memoryState", "Не проверено", "warn"); $("#memoryDetail").textContent = "Открой раздел памяти";
  state("#voiceState", "Не проверено", "muted"); $("#voiceDetail").textContent = "Проверка возможностей";
  speechCapabilities = null;
  $("#voiceNotice").textContent = "Возможности речи не проверены.";
  closeAvatarMode(); resetAvatarStage(); voice.reset(); setGraphicsMode("economy");
}
function showLogin(message = "") {
  gate.end(); resetPrivate();
  mainApp.hidden = true; loginScreen.hidden = false;
  loginError.textContent = message; loginError.hidden = !message;
}
function showConnectionConfirmed(){
  const https=window.location.protocol==="https:";
  $("#connectionText").textContent = https?"Сессия подтверждена · HTTPS":"Сессия подтверждена · локальный HTTP";
  $(".status-right").textContent = https?"HTTPS":"LOCAL";
  $(".chat-status span").textContent = https?"HTTPS · сессия подтверждена":"Локальный HTTP-просмотр";
}
function showConnectionUnknown(){
  $("#connectionText").textContent="Связь или сессия не перепроверена";
  $(".status-right").textContent="CHECK";
  $(".chat-status span").textContent="Нет подтверждения связи";
}
function showAuthenticated() {
  gate.start();
  loginScreen.hidden = true; mainApp.hidden = false;
  showConnectionConfirmed();
  voice.reset(); showView("home"); void refreshStatus();
}
window.addEventListener("offline",()=>{if(gate.active)showConnectionUnknown();});
window.addEventListener("online",()=>{if(gate.active)void refreshStatus();});
function apiError(payload, fallback) { return typeof payload?.detail === "string" ? payload.detail : fallback; }
async function api(path, options = {}, maxBytes=null) {
  const {epoch, signal: sessionSignal} = gate.snapshot();
  const signal = options.signal || sessionSignal;
  const valid = () => gate.valid(epoch) && !signal?.aborted;
  if (!valid()) return null;
  let response;
  try {
    response = await fetch(path, {...options, credentials:"same-origin", cache:"no-store", signal,
      headers:{Accept:"application/json", ...(options.headers || {})}});
  } catch (error) {
    if (!valid()) return null;
    throw error;
  }
  if (!valid()) return null;
  if (response.status === 401) { showLogin(SESSION_REJECTED_NOTICE); return null; }
  const payload = maxBytes===null?await response.json().catch(() => null):await boundedJson(response,maxBytes,signal);
  if (!valid()) return null;
  if (!response.ok) {
    const error = new Error(apiError(payload, "Сервер не смог обработать запрос."));
    error.status = response.status;
    throw error;
  }
  if (payload === null) throw new Error("Сервер вернул непонятный ответ.");
  return payload;
}
window.addEventListener("storage",event=>{
  manualMemoryDraft?.storageChanged(event);
  if(event.key===OWNER_LOGIN_REQUIRED_KEY&&event.newValue!==null){
    try {window.sessionStorage.setItem(OWNER_LOGIN_REQUIRED_KEY,"1");} catch (_) {}
    invalidateAuth();showLogin(OWNER_LOGIN_REQUIRED_NOTICE);
    if(!loggingOut){const button=loginForm.querySelector("button");button.disabled=false;button.textContent="Войти в K-01";}
  }
});
async function checkSession() {
  if(loggingOut||loginForm.querySelector("button").disabled)return;
  const transportAllowed=browserTransportAllowed();
  if(!transportAllowed){showLogin("Вход заблокирован: открой K-01 через доверенный HTTPS или локальный SSH-просмотр.");return;}
  if(ownerLoginRequired()){showLogin(OWNER_LOGIN_REQUIRED_NOTICE);return;}
  const operation=startAuthAttempt(), {attempt,controller}=operation;
  try {
    const response = await fetch("/auth/session", {credentials:"same-origin", cache:"no-store", redirect:"error", signal:controller.signal,headers:{Accept:"application/json"}});
    if(attempt!==authAttempt)return;
    if(ownerLoginRequired()){showLogin(OWNER_LOGIN_REQUIRED_NOTICE);return;}
    if(response.status===401){showLogin();return;}
    const confirmed=await sessionConfirmation(response,controller.signal);
    if(attempt!==authAttempt)return;
    if(ownerLoginRequired()){showLogin(OWNER_LOGIN_REQUIRED_NOTICE);return;}
    if(confirmed&&!controller.signal.aborted){showAuthenticated();return;}
    showLogin(AUTH_CONNECTION_NOTICE);
  } catch (_) {if(attempt===authAttempt)showLogin(AUTH_CONNECTION_NOTICE);}
  finally{finishAuthAttempt(operation);}
}
loginForm.addEventListener("submit", async event => {
  event.preventDefault();
  const button = loginForm.querySelector("button");
  if(loggingOut||button.disabled)return;
  if(!browserTransportAllowed()){showLogin("Вход заблокирован: открой K-01 через доверенный HTTPS или локальный SSH-просмотр.");return;}
  const operation=startAuthAttempt(), {attempt,controller}=operation;
  button.disabled = true; button.textContent = "Проверка…"; loginError.hidden = true;
  try {
    const body=JSON.stringify({password:loginPassword.value});loginPassword.value="";
    const response = await fetch("/auth/session", {method:"POST", credentials:"same-origin", cache:"no-store",redirect:"error",signal:controller.signal,
      headers:{"Content-Type":"application/json", Accept:"application/json"}, body});
    if(attempt!==authAttempt)return;
    if(!response.ok){
      showLogin(response.status===401?"Неверный пароль.":response.status===429?"Слишком много попыток входа. Подожди и попробуй позже.":AUTH_CONNECTION_NOTICE);return;
    }
    const confirmed=await sessionConfirmation(response,controller.signal);
    if(attempt!==authAttempt)return;
    if(!confirmed){showLogin(controller.signal.aborted?AUTH_CONNECTION_NOTICE:"Сервер не подтвердил вход.");return;}
    // POST confirms password exchange; only a separate credentialed GET proves
    // the browser accepted and returned the HttpOnly Secure session cookie.
    const verification=await fetch("/auth/session",{credentials:"same-origin",cache:"no-store",redirect:"error",signal:controller.signal,headers:{Accept:"application/json"}});
    if(attempt!==authAttempt)return;
    if(verification.status===401){showLogin(COOKIE_NOTICE);return;}
    const valid=await sessionConfirmation(verification,controller.signal);
    if(attempt!==authAttempt)return;
    if(!valid||controller.signal.aborted){showLogin(AUTH_CONNECTION_NOTICE);return;}
    clearOwnerLoginRequired();showAuthenticated();
  } catch (_) {if(attempt===authAttempt)showLogin(AUTH_CONNECTION_NOTICE);}
  finally {finishAuthAttempt(operation);if(attempt===authAttempt){button.disabled=false;button.textContent="Войти в K-01";}}
});
logoutButton.addEventListener("click", async () => {
  logoutButton.disabled = true; loggingOut = true;
  requireOwnerLogin();
  invalidateAuth();
  showLogin("Завершение сессии…");
  const button = loginForm.querySelector("button"); button.disabled = true;
  const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),AUTH_REQUEST_MS);
  try {
    const response = await fetch("/auth/session", {method:"DELETE", credentials:"same-origin", cache:"no-store",redirect:"error",signal:controller.signal});
    loginError.textContent = response.ok ? "Сессия завершена." : "Сервер не подтвердил выход. Не оставляй устройство без присмотра.";
  } catch (_) { loginError.textContent = "Нет связи: сервер не подтвердил выход."; }
  finally {clearTimeout(timer);logoutButton.disabled = false; loggingOut = false; button.disabled = false; }
});

const views = ["home","chat","memory","work","more"];
function showView(name) {
  if (!views.includes(name)) return;
  if(name!=="chat"&&avatarImmersive)closeAvatarMode();
  avatarCamera.clearPointers();
  if (name !== "chat") {if(currentView==="chat")closeChatInteraction(true);clearSynthesis();voice.reset();}
  if (currentView === "memory" && name !== "memory") {
    manualMemoryDraft?.close();realFolderBrowser.close();cancelMemorySearch(); clearSuggestionReview(); closeMemoryEdit(); cancelMemoryPage(); memoryAttempt++; memoryRecords = []; memoryLoaded = false; memoryPage=null; memoryLoadStatus="unloaded"; clearNeuralSaved(); resetNeuralCamera();
    activeFolder = null; search.value = ""; renderMemory();
  }
  if(currentView==="work"&&name!=="work"){taskControls.close();reminders.close();clearAgentObservation();textStatsPanel?.close();projectDraftPanel?.close();}
  if(currentView==="more"&&name!=="more"){coreReadinessPanel?.close();platformAuthPanel?.close();}
  currentView = name;coreReadinessPanel?.refresh();platformAuthPanel?.refresh(); syncAvatarStage(); renderNeuralMap();
  for (const view of views) { const el = $("#" + view + "View"); el.hidden = view !== name; el.classList.toggle("active", view === name); }
  document.querySelectorAll(".nav-item").forEach(button => {
    button.classList.toggle("active", button.dataset.view === name);
    if (button.dataset.view === name) button.setAttribute("aria-current", "page"); else button.removeAttribute("aria-current");
  });
  $("#"+name+"View").scrollTop=0;
  window.scrollTo({top:0, behavior:"auto"});
  if (gate.active && name === "memory") void loadMemory();
  if (gate.active && name === "work") {void openAgentWork();}
}
document.querySelectorAll("[data-view]").forEach(button => button.addEventListener("click", event => {
  const name=button.dataset.view;
  if(!gate.active||document.hidden||!views.includes(name))return;
  showView(name);
  // Keyboard/assistive-technology activation enters the destination reading order,
  // while pointer navigation retains the ordinary touch interaction.
  if(event?.detail===0)$("#"+name+"Title")?.focus({preventScroll:true});
}));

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
      showConnectionConfirmed();speechCapabilities = data; refreshVoiceButtons(); refreshSpeechButton();
      const configured = data.transcription || data.synthesis;
      state("#voiceState", configured ? "Провайдер настроен" : (voice.available ? "Локальная запись" : "Микрофон недоступен"), configured ? "ok" : "muted");
      $("#voiceDetail").textContent = configured ? "Реальная речь требует проверки" : "Серверная речь выключена";
      $("#voiceNotice").textContent = canTranscribe() ?
        "Запись остаётся на устройстве до отдельного согласия на распознавание." :
        "Распознавание не настроено или локальный декодер недоступен. Запись остаётся на устройстве.";
    }
  } catch (_) { if (gate.valid(epoch)) { showConnectionUnknown();speechCapabilities = null; refreshVoiceButtons(); refreshSpeechButton(); state("#voiceState", "Не проверено", "warn"); } }
}

const form = $("#chatForm"), input = $("#messageInput"), messages = $("#messages");
function addMessage(text, kind, scroll = true, speakable = false) {
  const article = document.createElement("article"); article.className = "message " + kind;
  const label = document.createElement("small"); label.textContent = kind === "user" ? "ВЫ" : "K-01";
  const body = document.createElement("p"); body.textContent = text; article.append(label, body); messages.append(article);
  if (speakable && kind === "assistant") {
    const {epoch} = gate.snapshot();
    const button = document.createElement("button"); button.type = "button";
    button.className = "speech-select"; button.textContent = "Выбрать для озвучивания";
    button.addEventListener("click", () => selectSpeech(text,epoch)); article.append(button);
  }
  if (scroll) article.scrollIntoView({behavior:"smooth",block:"nearest"});
}
const chatRequestState=$("#chatRequestState"),chatRequestStatus=$("#chatRequestStatus"),chatRestoreDraft=$("#chatRestoreDraft");
function refreshChatRestore(){
  chatRestoreDraft.hidden=!chatRestorable;
  chatRestoreDraft.disabled=!(chatRestorable&&!input.value&&gate.active&&currentView==="chat"&&!document.hidden&&!chatBusy);
}
function showChatNotice(text,restorable=null){
  chatRestorable=restorable;chatRequestStatus.textContent=text;chatRequestState.hidden=!text;refreshChatRestore();
}
function closeChatInteraction(interrupted){
  $("#chatNeutral").checked=false;
  const pending=chatRequest;chatRequest=null;
  pending?.controller.abort();chatBusy=false;form.querySelector("button").disabled=false;
  showChatNotice(interrupted&&pending?window.K01UI.chatFailureText("interrupted"):"");
  syncAvatarStage();
}
chatRestoreDraft.addEventListener("click",()=>{
  if(!chatRestorable||input.value||!gate.active||currentView!=="chat"||document.hidden||chatBusy)return;
  input.value=chatRestorable;chatRestorable=null;refreshChatRestore();resizeChatInput();
  chatRequestStatus.textContent+=" Текст возвращён в поле. Отправка только вручную.";
  input.focus({preventScroll:true});
});
function resizeChatInput(){input.style.height="auto";input.style.height=Math.min(input.scrollHeight,120)+"px";}
function discardChatResponse(response){try{void Promise.resolve(response.body?.cancel?.()).catch(()=>{});}catch(_) {}}
form.addEventListener("submit", async event => {
  event.preventDefault();
  const value = input.value.trim(), {epoch} = gate.snapshot();
  if (!value || chatBusy || !gate.valid(epoch)||currentView!=="chat"||document.hidden) return;
  showChatNotice("");
  let body;try{body=window.K01UI.chatPayload(value,chatHistory,$("#chatNeutral").checked===true?"neutral":"configured");}catch(_){showChatNotice(window.K01UI.chatFailureText("local"));return;}
  const controller=new AbortController(),active={controller};chatRequest=active;
  const valid=()=>chatRequest===active&&gate.valid(epoch)&&currentView==="chat"&&!document.hidden&&!controller.signal.aborted;
  chatBusy=true;syncAvatarStage();addMessage(value,"user");input.value="";resizeChatInput();
  const send=form.querySelector("button");send.disabled=true;
  showChatNotice("Ожидаю подтверждённый ответ сервера…");
  try {
    const response=await fetch("/chat",{method:"POST",credentials:"same-origin",cache:"no-store",redirect:"error",
      signal:controller.signal,headers:{Accept:"application/json","Content-Type":"application/json"},body});
    // A real 401 still ends the same owner epoch even if this screen was left.
    // Never let an old request end a newer authenticated session.
    if(response.status===401){discardChatResponse(response);if(gate.valid(epoch))showLogin(SESSION_REJECTED_NOTICE);return;}
    if(!valid()){discardChatResponse(response);return;}
    if(!response.ok){discardChatResponse(response);showChatNotice(window.K01UI.chatFailureText(response.status),value);return;}
    let answer=null;
    try{
      if(!/^application\/json(?:\s*;|$)/i.test(response.headers?.get?.("content-type")||"")){discardChatResponse(response);throw Error();}
      answer=window.K01UI.validateChatAnswer(await boundedJson(response,window.K01UI.CHAT_RESPONSE_BYTES,controller.signal));
    }catch(_){}
    if(!valid())return;
    if(answer===null){showChatNotice(window.K01UI.chatFailureText("response"),value);return;}
    chatHistory.push({role:"user",content:value},{role:"assistant",content:answer});
    while(chatHistory.length>20)chatHistory.shift();
    addMessage(answer,"assistant",true,true);showChatNotice("");
  }catch(_){if(valid())showChatNotice(window.K01UI.chatFailureText("network"),value);}
  finally{if(chatRequest===active){chatRequest=null;chatBusy=false;send.disabled=false;refreshChatRestore();syncAvatarStage();}}
});
input.addEventListener("input",()=>{resizeChatInput();refreshChatRestore();});

const panel = $("#folderPanel"), branches = $("#memoryBranches"), search = $("#memorySearch");
function cancelMemoryPage(){memoryPageController?.abort();memoryPageController=null;}
function cancelMemorySearch() {
  clearTimeout(searchTimer); searchTimer = null;
  searchController?.abort(); searchController = null; rankedState = null;
}
function currentLocalItems(query) {
  // A fallback is only a local snapshot of the last successful list request.
  // Never show expired or unparseable validity dates as current results.
  return memoryItems(memoryRecords, null, query).filter(item => {
    if (item.valid_until == null) return true;
    if (typeof item.valid_until !== "string") return false;
    const iso = item.valid_until;
    if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(iso)) return false;
    const utc = /(?:Z|[+-]\d{2}:\d{2})$/i.test(iso) ? iso : iso + "Z";
    return Date.parse(utc) > Date.now();
  });
}
function validateRanked(data) {
  if (!data || !Array.isArray(data.items) || data.items.length > SEARCH_LIMIT ||
      !["fts5", "unicode-fallback", "none"].includes(data.engine) ||
      !Number.isSafeInteger(data.indexed_count) || data.indexed_count < 0 ||
      !(data.active_total === null || (Number.isSafeInteger(data.active_total) &&
        data.active_total >= data.indexed_count)) || typeof data.truncated !== "boolean" ||
      (data.corpus_truncated !== undefined && typeof data.corpus_truncated !== "boolean") ||
      (data.response_truncated !== undefined && typeof data.response_truncated !== "boolean") ||
      data.items.length > data.indexed_count ||
      data.items.some(item => !item || item.status !== "active")) {
    throw new Error("Некорректный ответ поиска.");
  }
  return data;
}
function scheduleMemorySearch() {
  cancelMemorySearch();
  const query = search.value.trim(), {epoch} = gate.snapshot();
  if (!query || !gate.valid(epoch) || currentView !== "memory") { renderMemory(); return; }
  const controller = new AbortController();
  searchController = controller;
  const stillCurrent = () => gate.valid(epoch) && currentView === "memory" &&
    searchController === controller && !controller.signal.aborted && search.value.trim() === query;
  rankedState = {mode:"pending", query}; renderMemory();
  searchTimer = setTimeout(async () => {
    searchTimer = null;
    if (!stillCurrent()) return;
    try {
      const data = await api("/v2/memory/search/ranked", {method:"POST",
        headers:{"Content-Type":"application/json"}, body:JSON.stringify({q:query,limit:SEARCH_LIMIT}),
        signal:controller.signal});
      if (!data || !stillCurrent()) return;
      rankedState = {mode:"ranked", query, data:validateRanked(data)};
    } catch (error) {
      if (!stillCurrent()) return;
      rankedState = {mode:error.status === 422 ? "invalid" : error.status === 403 ? "denied" : "fallback", query};
    }
    if (stillCurrent()) renderMemory();
  }, SEARCH_DELAY);
}
let memoryRenderVersion=0;
function renderMemory() {
  const version=++memoryRenderVersion, {epoch}=gate.snapshot();
  renderNeuralMap();
  const query = search.value.trim();
  $("#memoryCount").textContent = memoryLoaded&&memoryPage ? russianCount(memoryPage.total_active,"активная запись","активные записи","активных записей") : "Не загружено";
  document.querySelectorAll(".branch").forEach(button => {
    button.querySelector("small").textContent = memoryLoaded ?
      russianCount(folderCount(memoryPage,button.dataset.folder),"запись","записи","записей") : "Не загружено";
  });
  const detail = activeFolder || query;
  panel.hidden = !detail; branches.hidden = !!detail;
  $("#realFoldersFromType").hidden=!activeFolder||!!query;
  const list = $("#folderItems"), status = $("#memorySearchStatus"), count = $("#folderCount");
  list.replaceChildren(); status.textContent = ""; count.textContent = "";
  $("#memoryPager").hidden=true;$("#memoryPrev").disabled=true;$("#memoryNext").disabled=true;
  if (!detail) { $("#folderTitle").textContent = ""; return; }
  $("#folderTitle").textContent = activeFolder ? FOLDERS[activeFolder].title : "Результаты поиска";
  let items = [], emptyLabel = "Записей нет.";
  if (!query) {
    if(!memoryLoaded||!memoryPage){status.textContent=memoryLoadStatus==="loading"?"Загрузка страницы…":"Записи не загружены.";return;}
    items = memoryItems(memoryRecords, activeFolder);
    const total=folderCount(memoryPage,activeFolder);
    if(memoryPage.folder===activeFolder){
      const start=memoryPage.scanned?memoryPage.offset+1:0,end=memoryPage.offset+memoryPage.scanned;
      status.textContent="Предпросмотр · страница "+start+"–"+end+" из "+total+
        (memoryPage.omitted?". Пропущено "+memoryPage.omitted+" недоступных записей.":".")+
        (memoryPage.pagination_limited?" Предел страниц достигнут; уточни поиск.":"");
      if(memoryPage.offset>0||memoryPage.next_offset!==null){
        $("#memoryPager").hidden=false;$("#memoryPrev").disabled=memoryPage.offset===0;
        $("#memoryNext").disabled=memoryPage.next_offset===null;
      }
    }else{
      status.textContent="Предпросмотр · показано "+items.length+" из "+total+".";
    }
    if(!items.length&&total>0)emptyLabel="На этой странице записи не показаны.";
  } else if (rankedState?.query !== query || rankedState.mode === "pending") {
    status.textContent = "Поиск на сервере…"; return;
  } else if (rankedState.mode === "ranked") {
    const result = rankedState.data;
    items = result.items;
    const engine = {fts5:"FTS5", "unicode-fallback":"Unicode", none:"без индекса"}[result.engine];
    const corpusTruncated = result.corpus_truncated ?? result.truncated;
    const responseTruncated = result.response_truncated === true;
    status.textContent = "Серверный поиск · " + engine + " · проиндексировано: " + result.indexed_count +
      (result.active_total === null ? "" : " из " + result.active_total + " активных") +
      (corpusTruncated ? ". Корпус поиска ограничен, уточни запрос." : ".") +
      (responseTruncated ? " Объём ответа ограничен: часть записей не показана." : "") +
      (items.length === SEARCH_LIMIT ? " Показано до " + SEARCH_LIMIT + " результатов." : "");
    if (responseTruncated) emptyLabel = "Совпадения не показаны из-за ограничения ответа.";
    else if (corpusTruncated) emptyLabel = "В проверенной части памяти совпадений нет.";
  } else if (rankedState.mode === "denied") {
    status.textContent = "Нет доступа к серверному поиску."; return;
  } else if (rankedState.mode === "invalid") {
    status.textContent = "Запрос слишком длинный или содержит слишком много слов. Уточни его."; return;
  } else {
    if (!memoryLoaded) { status.textContent = "Серверный поиск недоступен. Нет загруженной памяти для локального поиска."; return; }
    items = currentLocalItems(query);
    status.textContent = "Серверный поиск недоступен. Локальный поиск только по коротким предпросмотрам текущей страницы; полнота и актуальность не гарантированы.";
  }
  count.textContent = russianCount(items.length,"запись","записи","записей");
  if (!items.length) { const el = document.createElement("p"); el.className = "muted"; el.textContent = emptyLabel; list.append(el); }
  for (const item of items.slice(0,100)) {
    const row = document.createElement("article"); row.className = "folder-item";
    const title = document.createElement("b"); title.textContent = item.title || "Запись";
    const content = document.createElement("small"); const value = textValue(item.content);
    content.textContent = (value.length > 2000 ? value.slice(0,2000) + "…" : value)+(item.preview_truncated?" … (предпросмотр сокращён)":"");
    row.append(title, content);
    if (typeof item.id==="string" && item.id && item.id.length<=128 && !/[\uD800-\uDFFF]/u.test(item.id) && ![".",".."].includes(item.id)) {
      const actions=document.createElement("div"); actions.className="control-row";
      const edit=document.createElement("button"); edit.type="button"; edit.textContent="Редактировать";
      edit.addEventListener("click",()=>{if(gate.valid(epoch)&&currentView==="memory"&&!document.hidden&&version===memoryRenderVersion)void openMemoryEdit(item.id);});
      actions.append(edit);row.append(actions);
    }
    list.append(row);
  }
  if (items.length > 100) { const note=document.createElement("p"); note.className="muted"; note.textContent="Показаны первые 100 записей. Уточни поиск."; list.append(note); }
}
async function loadMemory(folder=activeFolder||"all",offset=0) {
  cancelMemoryPage();const controller=new AbortController();memoryPageController=controller;
  const {epoch} = gate.snapshot(), attempt = ++memoryAttempt;
  const valid=()=>gate.valid(epoch)&&attempt===memoryAttempt&&currentView==="memory"&&!document.hidden&&memoryPageController===controller&&!controller.signal.aborted;
  memoryRecords=[];memoryPage=null;memoryLoaded=false;memoryLoadStatus="loading";renderMemory();
  $("#memoryStatus").textContent = "Загрузка…";
  try {
    const data = await api("/v2/memory/page?folder="+encodeURIComponent(folder)+"&offset="+offset+"&limit="+MEMORY_PAGE_LIMIT,
      {signal:controller.signal,redirect:"error"},MEMORY_PAGE_BYTES);
    if(!valid())return;
    memoryPage=validateMemoryPage(data,folder,offset);
    memoryRecords=memoryPage.items;memoryLoaded=true;memoryLoadStatus="loaded";renderMemory();
    $("#memoryStatus").textContent = "Актуально · ограниченный предпросмотр";
    state("#memoryState", "API доступен", "ok"); $("#memoryDetail").textContent = russianCount(memoryPage.total_active,"активная запись","активные записи","активных записей");
  } catch (error) {
    if(!valid())return;
    memoryRecords=[];memoryPage=null;memoryLoaded=false;memoryLoadStatus="error";clearNeuralSaved();renderMemory();
    $("#memoryStatus").textContent=error.message||"Память недоступна";
    state("#memoryState","Недоступна","warn");$("#memoryDetail").textContent="Проверь сервер";
  }finally{if(memoryPageController===controller)memoryPageController=null;}
}
function openMemoryCategory(key,scroll=true){
  if(!gate.active||currentView!=="memory"||document.hidden||!Object.prototype.hasOwnProperty.call(FOLDERS,key))return;
  realFolderBrowser.close();closeMemoryEdit(true);cancelMemorySearch();search.value="";activeFolder=key;
  const completeGlobal=memoryLoaded&&memoryPage?.folder==="all"&&memoryPage.offset===0&&memoryPage.scanned===memoryPage.total_active&&memoryPage.omitted===0;
  if(completeGlobal)renderMemory();else void loadMemory(key,0);
  if(scroll)panel.scrollIntoView({block:"start",behavior:"auto"});
}
document.querySelectorAll(".branch").forEach(button=>button.addEventListener("click",()=>openMemoryCategory(button.dataset.folder)));
$("#folderBack").addEventListener("click",()=>{
  realFolderBrowser.close();closeMemoryEdit(true);cancelMemorySearch();activeFolder=null;search.value="";
  if(memoryLoaded&&memoryPage?.folder==="all")renderMemory();else void loadMemory("all",0);
});
for(const [id,direction] of [["memoryPrev",-1],["memoryNext",1]])$("#"+id).addEventListener("click",()=>{
  if(!gate.active||currentView!=="memory"||document.hidden||search.value.trim()||!activeFolder||memoryPage?.folder!==activeFolder)return;
  const offset=direction<0?(memoryPage.offset>0?Math.max(0,memoryPage.offset-MEMORY_PAGE_LIMIT):null):memoryPage.next_offset;
  if(offset===null)return;
  closeMemoryEdit();void loadMemory(activeFolder,offset);panel.scrollIntoView({block:"start",behavior:"auto"});
});
search.addEventListener("input",()=>{realFolderBrowser.close();closeMemoryEdit(true);activeFolder=null;scheduleMemorySearch();});
$("#memoryRefresh").addEventListener("click",()=>{if(gate.active&&currentView==="memory"){closeMemoryEdit();void loadMemory();if(search.value.trim())scheduleMemorySearch();}});

// Edit state belongs to one selected record, view and session. A stale
// request or detached row can never select/overwrite another record.
const editApi=window.K01MemoryEdit;
const editPanel=$("#editPanel"),editFields=$("#editFields"),editName=$("#editName"),editContent=$("#editContent"),
  editStatus=$("#editStatus"),editPrepare=$("#editPrepare"),editConfirm=$("#editConfirm"),
  editConfirmPanel=$("#editConfirmPanel"),editConfirmText=$("#editConfirmText"),editReload=$("#editReload");
let editSelection=null, editRefreshOnVisible=false;
function refreshMemoryAfterEdit() {
  if(gate.active&&currentView==="memory"&&!document.hidden){void loadMemory();if(search.value.trim())scheduleMemorySearch();realFolderBrowser.refresh();}
}
function clearEditConfirmation() {
  if(editSelection)editSelection.prepared=null;
  editConfirmPanel.hidden=true;editConfirm.disabled=true;editConfirmText.textContent="";
}
function closeMemoryEdit(refresh=false) {
  const prior=editSelection;editSelection=null;prior?.controller?.abort();memoryLinks.close();memoryAttachments.close();$("#linksOpen").disabled=true;$("#attachmentsOpen").disabled=true;
  editPanel.hidden=true;editFields.hidden=true;editName.value="";editContent.value="";
  editName.disabled=true;editContent.disabled=true;editPrepare.disabled=true;editReload.disabled=true;
  editStatus.textContent="";clearEditConfirmation();
  if(refresh&&prior?.saving)refreshMemoryAfterEdit();
}
function editCurrent(selection) {
  return editSelection===selection && gate.valid(selection.epoch)&&currentView==="memory"&&!document.hidden;
}
function editControls() {
  const s=editSelection;
  editName.disabled=editContent.disabled=!(s?.record&&!s.busy&&!s.blocked);
  editPrepare.disabled=editName.disabled;
  editReload.disabled=!s||s.busy;$("#linksOpen").disabled=$("#attachmentsOpen").disabled=!(s?.record&&!s.busy&&!s.blocked);
}
async function requestEdit(selection,method,body) {
  const controller=selection.controller=new AbortController();
  const valid=()=>editCurrent(selection)&&selection.controller===controller&&!controller.signal.aborted;
  const response=await fetch("/v2/memory/items/"+encodeURIComponent(selection.id)+"/edit",{
    method,credentials:"same-origin",cache:"no-store",redirect:"error",signal:controller.signal,
    headers:{Accept:"application/json",...(body!==undefined?{"Content-Type":"application/json"}:{})},...(body!==undefined?{body}:{})});
  if(!valid()){try{void response.body?.cancel().catch(()=>{});}catch(_){}return null;}
  if(response.status===401){showLogin(SESSION_REJECTED_NOTICE);return null;}
  if(!response.ok){try{void response.body?.cancel().catch(()=>{});}catch(_){}
    const error=new Error("Edit rejected");error.status=response.status;throw error;}
  const data=await editApi.boundedJson(response,controller.signal);
  return valid()?data:null;
}
async function openMemoryEdit(id) {
  if(!gate.active||currentView!=="memory"||document.hidden)return;
  folderGraph.invalidateRelations();
  closeMemoryEdit(true);
  const s={id,epoch:gate.snapshot().epoch,record:null,controller:null,busy:true,blocked:false,saving:false,prepared:null};
  editSelection=s;editPanel.hidden=false;editFields.hidden=true;editStatus.textContent="Загружаю полную запись…";editControls();
  editPanel.scrollIntoView({behavior:"smooth",block:"nearest"});
  try {
    const data=await requestEdit(s,"GET");
    if(!editCurrent(s))return;
    s.record=editApi.validateRecord(data,id);
    editName.value=editApi.normalized(s.record.title);editContent.value=editApi.normalized(s.record.content_json);
    editFields.hidden=false;editStatus.textContent="Версия "+s.record.revision+". Изменения ещё не отправлены.";
  }catch(error){
    if(editCurrent(s))editStatus.textContent=error.status===409?"Запись изменилась, архивирована или недоступна для редактирования.":error.status===404?"Запись не найдена или нет доступа.":"Полная запись недоступна. Повторная загрузка только вручную.";
  }finally{if(editCurrent(s)){s.busy=false;editControls();}}
}
function prepareMemoryEdit() {
  const s=editSelection;
  if(!s||!editCurrent(s)||s.busy||s.blocked||!s.record)return;
  clearEditConfirmation();
  try{
    s.prepared=editApi.draft(s.record,editName.value,editContent.value);
    const p=s.prepared.payload;
    editConfirmText.textContent="Версия: "+p.expected_revision+"\nНазвание:\n"+p.title+"\nJSON:\n"+p.content_json;
    editConfirmPanel.hidden=false;editConfirm.disabled=false;
    editStatus.textContent="Проверь черновик и подтверди сохранение.";
  }catch(_){editStatus.textContent="Название должно быть непустым (до 500 символов), JSON до 16 КиБ, запрос до 64 КиБ. Формат JSON проверит сервер.";}
}
async function saveMemoryEdit() {
  const s=editSelection;
  if(!s||!editCurrent(s)||s.busy||s.blocked||!s.record||!s.prepared)return;
  const prepared=s.prepared;
  try{if(editApi.draft(s.record,editName.value,editContent.value).body!==prepared.body){clearEditConfirmation();return;}}
  catch(_){clearEditConfirmation();return;}
  clearEditConfirmation();memoryLinks.close();memoryAttachments.close();clearNeuralSaved();renderNeuralMap();s.busy=true;s.saving=true;editControls();editStatus.textContent="Сохраняю выбранную версию…";
  try{
    const data=await requestEdit(s,"PATCH",prepared.body);
    if(!editCurrent(s))return;
    s.record=editApi.validateResult(data,s.record,prepared.payload);
    editName.value=editApi.normalized(s.record.title);editContent.value=editApi.normalized(s.record.content_json);
    if(data.changed)markNeuralSaved(s.record.id);
    editStatus.textContent=data.changed?"Сохранено. Версия "+data.revision+".":"Запись уже совпадает. Версия "+data.revision+".";
  }catch(error){
    if(!editCurrent(s))return;
    if(error.status===422||error.status===413){editStatus.textContent="Сервер отклонил формат или размер. Исправь черновик и подтверди заново.";}
    else {
      s.blocked=true;
      editStatus.textContent=error.status===409||error.status===404?
        "Запись изменилась или недоступна. Сохранять эту версию нельзя. Загрузи заново.":
        "Сервер не подтвердил результат. Запрос мог быть обработан. Повторять нельзя; загрузи актуальную запись.";
    }
  }finally{
    if(editCurrent(s)){s.busy=false;s.saving=false;editControls();refreshMemoryAfterEdit();}
  }
}
editName.addEventListener("input",clearEditConfirmation);
editContent.addEventListener("input",clearEditConfirmation);
editPrepare.addEventListener("click",prepareMemoryEdit);
editConfirm.addEventListener("click",()=>void saveMemoryEdit());
$("#editCancelConfirm").addEventListener("click",clearEditConfirmation);
editReload.addEventListener("click",()=>{if(editSelection&&!editSelection.busy)void openMemoryEdit(editSelection.id);});
$("#editClose").addEventListener("click",()=>closeMemoryEdit(true));

// A review snapshot is view- and session-local. No decision is sent while
// merely loading, displaying or selecting a suggestion.
function clearSuggestionReview() {
  // Aborting a local wait cannot undo a confirmed POST already sent to the server.
  if(reviewDecisionInFlight)reviewDecisionInterrupted=true;
  reviewDecisionInFlight=false;
  reviewController?.abort(); reviewController = null; reviewOpen = false; reviewBusy = false;
  reviewSnapshot = null; reviewChoice = null; reviewRenderVersion++;
  $("#reviewPanel").hidden = true; $("#reviewOpen").hidden = false;
  $("#reviewOpen").setAttribute("aria-expanded", "false");
  $("#reviewRefresh").disabled = false; $("#reviewStatus").textContent = "";
  $("#reviewItems").replaceChildren(); manualMemoryDraft?.refresh();
}
function reviewIsActive() { return gate.active && currentView === "memory" && reviewOpen && !document.hidden; }
function beginReviewRequest(message) {
  reviewController?.abort(); const controller = new AbortController();
  reviewController = controller; reviewSnapshot = null; reviewChoice = null;
  reviewRenderVersion++; reviewBusy = true;
  $("#reviewRefresh").disabled = true; $("#reviewItems").replaceChildren();
  $("#reviewStatus").textContent = message;manualMemoryDraft?.refresh();
  const {epoch} = gate.snapshot();
  return {controller, valid:() => reviewIsActive() && gate.valid(epoch) &&
    reviewController === controller && !controller.signal.aborted};
}
function validateReview(data) {
  const count = value => Number.isSafeInteger(value) && value >= 0;
  if (!data || !Array.isArray(data.items) || data.items.length > REVIEW_LIMIT ||
      !count(data.total_pending) || !count(data.omitted_oversized) || !count(data.omitted_invalid) ||
      data.items.length + data.omitted_oversized + data.omitted_invalid > data.total_pending ||
      typeof data.truncated !== "boolean" || data.truncated !== (data.items.length < data.total_pending) ||
      new Set(data.items.map(item => item?.id)).size !== data.items.length ||
      data.items.some(item => !item || item.status !== "pending" || typeof item.id !== "string" ||
        !item.id || item.id.length > 128 || typeof item.title !== "string" ||
        typeof item.item_type !== "string" || typeof item.source_type !== "string" ||
        !Object.prototype.hasOwnProperty.call(item,"content"))) {
    throw new Error("Некорректный ответ списка предложений.");
  }
  return data;
}
function reviewButton(label, action) {
  const button = document.createElement("button"); button.type = "button";
  button.textContent = label; button.addEventListener("click", action); return button;
}
function renderReview(message = "") {
  const snapshot = reviewSnapshot, version = ++reviewRenderVersion;
  const list = $("#reviewItems"); list.replaceChildren();
  if (!snapshot) { $("#reviewStatus").textContent = message; return; }
  const current = () => reviewIsActive() && !reviewBusy && reviewSnapshot === snapshot &&
    reviewRenderVersion === version;
  $("#reviewStatus").textContent = (message ? message + " " : "") +
    "Показано: " + snapshot.items.length + " из " + snapshot.total_pending + " ожидающих." +
    (snapshot.truncated ? " Список неполный." : "") +
    (snapshot.omitted_oversized ? " Слишком большие записи: " + snapshot.omitted_oversized + "." : "") +
    (snapshot.omitted_invalid ? " Неразбираемые записи: " + snapshot.omitted_invalid + "." : "");
  if (!snapshot.items.length) {
    const p = document.createElement("p"); p.className="muted";
    p.textContent = snapshot.total_pending ? "Нет предложений, доступных для полного просмотра." : "Нет ожидающих предложений.";
    list.append(p);
  }
  for (const item of snapshot.items) {
    const row = document.createElement("article"); row.className="review-item";
    const title = document.createElement("b"); title.textContent=item.title;
    const source = document.createElement("small");
    source.textContent = "Тип: " + item.item_type + " · Источник: " + item.source_type +
      (item.source_ref != null ? "\nСсылка источника: " + textValue(item.source_ref) : "") +
      (item.item_key != null ? "\nКлюч: " + textValue(item.item_key) : "") +
      (item.confidence != null ? "\nУверенность: " + textValue(item.confidence) : "") +
      (item.created_at ? "\nСоздано: " + item.created_at : "");
    const content = document.createElement("pre"); content.className="review-content";
    content.setAttribute("tabindex","0"); content.setAttribute("aria-label","Полное содержимое предложения");
    content.textContent = typeof item.content === "string" ? item.content : JSON.stringify(item.content,null,2);
    const actions = document.createElement("div"); actions.className="control-row";
    row.append(title,source,content,actions);
    const choice = reviewChoice;
    if (choice?.item === item) {
      const prompt = document.createElement("p"); prompt.className="review-confirm";
      prompt.textContent = choice.approve ? "Подтвердить добавление этой записи в память?" : "Подтвердить отклонение этой записи?";
      actions.append(prompt,
        reviewButton(choice.approve ? "Подтвердить одобрение" : "Подтвердить отклонение", () => {
          if (current() && reviewChoice === choice) void submitReviewDecision(choice);
        }),
        reviewButton("Не менять", () => { if (current()) { reviewChoice=null; renderReview(); } }));
    } else {
      for (const approve of [true,false]) {
        actions.append(reviewButton(approve ? "Одобрить" : "Отклонить", () => {
          if (current()) { reviewChoice={item,approve}; renderReview(); }
        }));
      }
    }
    list.append(row);
  }
}
async function loadReview(message = "") {
  if (!reviewIsActive() || reviewBusy) return;
  if(reviewDecisionInterrupted)message=(message?message+" ":"")+REVIEW_INTERRUPTED_NOTICE;
  const {controller,valid} = beginReviewRequest((message ? message + " " : "") + "Загрузка предложений…");
  try {
    const data = await api("/v2/memory/suggestions/review?limit=" + REVIEW_LIMIT, {signal:controller.signal});
    if (!data || !valid()) return;
    reviewSnapshot = validateReview(data); reviewDecisionInterrupted=false; renderReview(message);
  } catch (_) {
    if (valid()) renderReview((message ? message + " " : "") + "Не удалось получить предложения. Обнови список.");
  } finally {
    if (valid()) { reviewBusy=false; $("#reviewRefresh").disabled=false;manualMemoryDraft?.refresh(); }
  }
}
async function submitReviewDecision(choice) {
  if (!reviewIsActive() || reviewBusy || reviewChoice !== choice || !reviewSnapshot?.items.includes(choice.item)) return;
  clearNeuralSaved();renderNeuralMap();
  const {controller,valid} = beginReviewRequest("Отправка решения…");
  reviewDecisionInFlight=true;
  let message = "";
  try {
    const data = await api("/v2/memory/suggestions/" + encodeURIComponent(choice.item.id) + "/decision",
      {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({approve:choice.approve}),
        signal:controller.signal});
    if (!data || !valid()) return;
    if (data.status !== (choice.approve ? "approved" : "rejected") ||
        (choice.approve ? typeof data.memory_item_id !== "string" || !data.memory_item_id : data.memory_item_id !== null)) {
      throw new Error("Unconfirmed decision response");
    }
    if(choice.approve)markNeuralSaved(data.memory_item_id);
    message = choice.approve ? "Одобрено сервером." : "Отклонено сервером.";
  } catch (error) {
    if (!valid()) return;
    message = error.status === 409 ? "Предложение изменилось или уже рассмотрено. Решение не подтверждено." :
      "Сервер не подтвердил результат решения. Проверяю актуальный список; повторно не отправляю.";
  } finally {
    if (valid()) {
      reviewDecisionInFlight=false;
      reviewBusy=false; $("#reviewRefresh").disabled=false;
      // Re-read after success, conflict or an uncertain network result;
      // do not retry the side-effecting request.
      void loadMemory(); if (search.value.trim()) scheduleMemorySearch();
      void loadReview(message);
    }
  }
}
function openSuggestionReview(){
  if(!gate.active||currentView!=="memory"||document.hidden||reviewBusy)return false;
  if(reviewOpen){void loadReview();return true;}
  reviewOpen=true; $("#reviewPanel").hidden=false; $("#reviewOpen").hidden=true;
  $("#reviewOpen").setAttribute("aria-expanded","true"); void loadReview();return true;
}
$("#reviewOpen").addEventListener("click", openSuggestionReview);
$("#reviewRefresh").addEventListener("click", () => { if (reviewIsActive() && !reviewBusy) void loadReview(); });
$("#reviewClose").addEventListener("click", clearSuggestionReview);
manualMemoryDraft=new window.K01ManualMemoryDraft.ManualMemoryDraft({
  get:id=>$("#"+id),api,active:()=>gate.active&&currentView==="memory"&&!document.hidden,
  openReview:()=>{const started=openSuggestionReview();$("#reviewPanel").scrollIntoView({block:"start",behavior:"auto"});return started;},
  reviewReady:()=>reviewIsActive()&&!reviewBusy&&reviewSnapshot!==null,storage:()=>window.localStorage
});

function agentVisible(){return gate.active&&currentView==="work"&&!document.hidden;}
async function openAgentWork(){
  const {epoch}=gate.snapshot(),attempt=agentAttempt;
  await loadWorkerObservation();
  if(gate.valid(epoch)&&agentVisible()&&attempt===agentAttempt)await loadTasks();
}
function setAgentButtons(disabled) {
  const feedBusy=!!notificationFeed?.busy,locked=disabled||taskControls.opened||!!agentRead||!!workerRead||feedBusy;
  ["#agentAdd","#agentRun"].forEach(sel=>{$(sel).disabled=locked||!agentReady;});
  $("#agentRefresh").disabled=disabled||!!workerRead||feedBusy;
  $("#agentFilter").disabled=disabled||taskControls.opened||!!workerRead||feedBusy||(!agentPage?.available&&!agentRead);
  $("#agentPageFirst").disabled=locked||!agentPage?.available||agentPage.after===null;
  $("#agentPageNext").disabled=locked||!agentPage?.available||!agentPage.next_after;
  $("#agentLegacyOpen").disabled=locked||agentLegacySchema===null;
  $("#agentWorkerRefresh").disabled=!!workerRead||!!agentRead||disabled||taskControls.opened||feedBusy;
  for(const button of agentCancelButtons)button.disabled=locked||!agentReady;
  notificationFeed?.syncAvailability();
}
function clearAgentObservation(){
  notificationFeed?.close();planPreview?.close();planRuntimePanel?.close();
  agentRead?.abort();agentRead=null; workerRead?.abort();workerRead=null; agentAttempt++;
  agentPage=null;agentFilter="all";agentLegacySchema=null;agentLegacyAllowed=false;agentReady=false;agentCancelButtons=[];
  $("#agentTaskList").replaceChildren();$("#agentStatus").textContent="Не загружено";
  $("#agentQueueObserved").textContent="";$("#agentTotals").replaceChildren();$("#agentTotals").hidden=true;
  $("#agentPageFields").hidden=true;$("#agentPageControls").hidden=true;$("#agentFilter").value="all";$("#agentLegacyPanel").hidden=true;
  $("#agentWorkerStatus").textContent="Не проверено";$("#agentWorkerDetails").textContent="";
}
function localAgentTime(stamp){return new Date(stamp).toLocaleString("ru-RU");}
async function loadWorkerObservation(){
  if(!agentVisible()||notificationFeed?.busy)return;
  workerRead?.abort();const controller=new AbortController();workerRead=controller;
  const {epoch}=gate.snapshot();const valid=()=>workerRead===controller&&!controller.signal.aborted&&gate.valid(epoch)&&agentVisible();
  $("#agentWorkerStatus").textContent="Проверка…";$("#agentWorkerDetails").textContent="";setAgentButtons(agentBusy);
  try{
    const data=await api("/agent/worker/status",{signal:controller.signal,redirect:"error"},agentStatusAPI.MAX_STATUS_BYTES);
    if(!valid())return;
    const obs=agentStatusAPI.validateObservation(data);
    $("#agentWorkerStatus").textContent=agentStatusAPI.OBSERVATION_LABELS[obs.observation];
    const parts=["Наблюдение: "+localAgentTime(obs.observed_at)];
    if(!obs.available)parts.push("Схема v"+obs.schema_version+". Требуется отдельно согласованная копия v3.");
    if(obs.heartbeat){
      const h=obs.heartbeat;
      parts.push("Heartbeat: "+localAgentTime(h.heartbeat_at),"Начало запуска: "+localAgentTime(h.started_at),
        "Тики: "+h.ticks+" · успехов: "+h.succeeded+" · ошибок: "+h.failed+" · без задач: "+h.idle,
        "Последний итог: "+agentStatusAPI.OUTCOME_LABELS[h.last_outcome]);
    }
    $("#agentWorkerDetails").textContent=parts.join("\n");
  }catch(_){if(valid()){$("#agentWorkerStatus").textContent="Наблюдение недоступно";$("#agentWorkerDetails").textContent="Нет подтверждённых сведений о состоянии исполнителя.";}}
  finally{if(workerRead===controller){workerRead=null;setAgentButtons(agentBusy);}}
}
function renderTasks(tasks) {
  const list=$("#agentTaskList");list.replaceChildren();agentCancelButtons=[];
  if(!tasks.length){const el=document.createElement("p");el.className="muted";el.textContent="Нет задач на этой странице.";list.append(el);}
  for(const task of tasks){
    const row=document.createElement("article");row.className="task-row";
    const title=document.createElement("b");title.textContent=task.tool==="clock.now"?"Текущее время":task.tool==="reminder.local"?"Локальное напоминание":task.tool;
    const status=document.createElement("small");status.textContent=taskLabels[task.status]||"Неизвестный статус";
    row.append(title,status);
    const detail=document.createElement("small");
    const notes=["Срок: "+localAgentTime(task.due_at)];
    if(task.is_due===true)notes.push("Срок наступил");
    if(task.priority!==undefined)notes.push(["Обычный","Повышенный","Высокий"][task.priority]+" приоритет");
    if(task.paused)notes.push("На паузе");
    if(task.dependency_state==="waiting")notes.push("Ждёт предшественников");
    if(task.dependency_state==="blocked")notes.push("Заблокирована");
    if(task.dependency_state==="ready")notes.push("Зависимости готовы");
    detail.textContent=notes.join(" · ");
    const id=document.createElement("small");id.textContent="ID: "+task.id;
    row.append(detail,id);
    if(task.status==="queued"){
      const rowActions=document.createElement("div");rowActions.className="control-row";
      const {epoch}=gate.snapshot(),attempt=agentAttempt;
      const valid=()=>agentReady&&!agentRead&&!workerRead&&!notificationFeed?.busy&&!agentBusy&&!taskControls.opened&&gate.valid(epoch)&&attempt===agentAttempt&&agentVisible();
      if(window.K01AgentControls.uuid(task.id)&&window.K01AgentControls.tool(task.tool)){
        const control=document.createElement("button");control.type="button";control.textContent="Управлять";
        control.addEventListener("click",()=>{if(valid())void taskControls.open({id:task.id,tool:task.tool,epoch});});
        agentCancelButtons.push(control);rowActions.append(control);
      }
      if(task.tool!=="reminder.local"){
        const cancel=document.createElement("button");cancel.type="button";cancel.textContent="Отменить";
        cancel.addEventListener("click",()=>{if(valid())void agentAction("/agent/tasks/"+encodeURIComponent(task.id),{method:"DELETE"});});
        agentCancelButtons.push(cancel);rowActions.append(cancel);
      }else{
        const reminderNotice=document.createElement("small");reminderNotice.textContent="Отмена — в разделе напоминаний, с подтверждением.";row.append(reminderNotice);
      }
      if(rowActions.children.length)row.append(rowActions);
    }
    list.append(row);
  }
}
function renderQueueTotals(totals){
  const grid=$("#agentTotals");grid.replaceChildren();
  for(const key of agentStatusAPI.FILTERS){
    const card=document.createElement("article"),label=document.createElement("small"),count=document.createElement("b");
    label.textContent=agentStatusAPI.FILTER_LABELS[key];count.textContent=String(totals[key]);card.append(label,count);grid.append(card);
  }
  grid.hidden=false;
}
async function loadTasks(after=null){
  if(!agentVisible()||workerRead||notificationFeed?.busy)return;
  taskControls.close();agentRead?.abort();
  const controller=new AbortController();agentRead=controller;
  const {epoch}=gate.snapshot(),attempt=++agentAttempt,scope=agentFilter;
  const valid=()=>agentRead===controller&&!controller.signal.aborted&&attempt===agentAttempt&&gate.valid(epoch)&&agentVisible();
  agentPage=null;agentReady=false;agentLegacySchema=null;
  $("#agentTaskList").replaceChildren();agentCancelButtons=[];$("#agentTotals").replaceChildren();$("#agentTotals").hidden=true;
  $("#agentQueueObserved").textContent="";$("#agentLegacyPanel").hidden=true;$("#agentPageControls").hidden=true;
  $("#agentStatus").textContent="Загрузка…";setAgentButtons(agentBusy);
  try{
    const url="/agent/queue/page?filter="+encodeURIComponent(scope)+(after===null?"":"&after="+encodeURIComponent(after));
    const data=await api(url,{signal:controller.signal,redirect:"error"},agentStatusAPI.MAX_PAGE_BYTES);
    if(!valid())return;
    agentPage=agentStatusAPI.validateQueuePage(data,scope,after);
    $("#agentQueueObserved").textContent="Наблюдение: "+localAgentTime(agentPage.observed_at);
    if(!agentPage.available){
      agentLegacySchema=agentPage.schema_version;
      $("#agentPageFields").hidden=true;$("#agentLegacyPanel").hidden=false;
      $("#agentStatus").textContent="Нужна схема v3; текущая v"+agentLegacySchema;
      if(!agentLegacyAllowed){reminders.close();return;}
      const legacy=await api("/agent/tasks",{signal:controller.signal,redirect:"error"},agentStatusAPI.MAX_LEGACY_BYTES);
      if(!valid())return;
      renderTasks(agentStatusAPI.projectLegacy(legacy,agentLegacySchema));
      $("#agentStatus").textContent="Старый ручной список: "+legacy.length+" (до 50 последних)";
      agentReady=true;reminders.open();return;
    }
    agentLegacyAllowed=false;$("#agentPageFields").hidden=false;$("#agentPageControls").hidden=false;
    renderQueueTotals(agentPage.totals);
    renderTasks(agentPage.items);
    $("#agentStatus").textContent="На странице: "+agentPage.items.length+" · по фильтру: "+agentPage.totals[scope];
    agentReady=true;reminders.open();
  }catch(_){
    if(!valid())return;
    agentPage=null;agentReady=false;agentLegacySchema=null;agentLegacyAllowed=false;agentCancelButtons=[];reminders.close();
    $("#agentTaskList").replaceChildren();$("#agentTotals").replaceChildren();$("#agentTotals").hidden=true;
    $("#agentPageControls").hidden=true;$("#agentPageFields").hidden=true;$("#agentLegacyPanel").hidden=true;
    $("#agentQueueObserved").textContent="";$("#agentStatus").textContent="Наблюдение очереди недоступно. Нет подтверждённых данных.";
  }finally{if(agentRead===controller){agentRead=null;setAgentButtons(agentBusy);}}
}
async function agentAction(path, options) {
  const {epoch}=gate.snapshot(),attempt=agentAttempt;
  if(agentBusy||agentRead||workerRead||notificationFeed?.busy||!agentReady||taskControls.opened||!gate.valid(epoch)||!agentVisible())return;
  const valid=()=>gate.valid(epoch)&&agentVisible()&&attempt===agentAttempt;
  agentBusy=true;setAgentButtons(true);
  try {const result=await api(path,{...options,redirect:"error"},agentStatusAPI.MAX_LEGACY_BYTES);if(result&&valid()){await loadTasks();if(path==="/agent/tasks/run-one"||options.method==="DELETE")reminders.refresh();}}
  catch(_){if(valid()){agentReady=false;$("#agentStatus").textContent="Результат действия не подтверждён. Проверь очередь вручную.";}}
  finally{if(gate.valid(epoch)){agentBusy=false;setAgentButtons(false);}}
}
$("#agentAdd").addEventListener("click",()=>void agentAction("/agent/tasks",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({tool:"clock.now",arguments:{}})}));
$("#agentRun").addEventListener("click",()=>void agentAction("/agent/tasks/run-one",{method:"POST"}));
$("#agentRefresh").addEventListener("click",()=>{if(agentVisible()&&!agentBusy&&!workerRead&&!notificationFeed?.busy)void loadTasks();});
$("#agentWorkerRefresh").addEventListener("click",()=>{if(agentVisible()&&!agentBusy&&!agentRead&&!workerRead&&!notificationFeed?.busy&&!taskControls.opened)void loadWorkerObservation();});
$("#agentFilter").addEventListener("change",()=>{
  if(agentVisible()&&!agentBusy&&!workerRead&&!notificationFeed?.busy&&!taskControls.opened&&agentStatusAPI.FILTERS.includes($("#agentFilter").value)){agentFilter=$("#agentFilter").value;void loadTasks();}
});
$("#agentPageFirst").addEventListener("click",()=>{if(agentVisible()&&!agentBusy&&!agentRead&&!workerRead&&!notificationFeed?.busy&&!taskControls.opened&&agentPage?.available)void loadTasks();});
$("#agentPageNext").addEventListener("click",()=>{if(agentVisible()&&!agentBusy&&!agentRead&&!workerRead&&!notificationFeed?.busy&&!taskControls.opened&&agentPage?.available&&agentPage.next_after)void loadTasks(agentPage.next_after);});
$("#agentLegacyOpen").addEventListener("click",()=>{
  if(agentVisible()&&!agentBusy&&!agentRead&&!workerRead&&!notificationFeed?.busy&&!taskControls.opened&&[0,2].includes(agentLegacySchema)){
    agentLegacyAllowed=true;agentFilter="all";$("#agentFilter").value="all";void loadTasks();
  }
});


const neuralApi=window.K01NeuralMap, neuralCamera=new window.K01AvatarStage.OrbitCamera();
const neuralSurface=$("#neuralSurface"),volumePanel=$("#neuralVolumePanel"),volumeCanvas=$("#neuralVolume");
const volumeApi=window.K01NeuralVolume,volumeCamera=new window.K01AvatarStage.OrbitCamera({pitchLimit:85,minZoom:.65,maxZoom:2.4});
let neuralSavedId=null,neuralMode="simple",volumeInView=true,volumeMap=null,volumeTap=null;
const reducedMotion=window.matchMedia?.("(prefers-reduced-motion: reduce)");
const volumeRenderer=volumeApi?new volumeApi.Renderer(volumeCanvas,{
  raf:window.requestAnimationFrame?.bind(window),caf:window.cancelAnimationFrame?.bind(window),
  reduced:()=>!!reducedMotion?.matches,
  onFailure:()=>setNeuralMode("simple","WebGL недоступен. Использую экономичную карту.")
}):null;
function resetVolumeCamera(){volumeCamera.reset();volumeCamera.rotate(-38,20);}
resetVolumeCamera();
function volumeVisible(){return neuralVisible()&&neuralMode==="volume"&&volumeInView;}
function syncVolume(){
  if(!volumeVisible()||!volumeMap){volumeRenderer?.stop();return;}
  if(!volumeRenderer){setNeuralMode("simple","WebGL недоступен. Использую экономичную карту.");return;}
  if(!volumeRenderer.active)volumeRenderer.orbit(volumeCamera.snapshot());
  try{volumeRenderer.set(volumeMap,{animate:true});}catch(_){volumeRenderer.fail();}
}
function setNeuralMode(mode,message){
  neuralMode=mode==="volume"?"volume":"simple";
  neuralSurface.hidden=neuralMode==="volume";volumePanel.hidden=neuralMode!=="volume";
  $("#neuralModeBadge").textContent=neuralMode==="volume"?"3D":"2D";
  $("#neuralVolumeMode").setAttribute("aria-pressed",String(neuralMode==="volume"));
  $("#neuralSimpleMode").setAttribute("aria-pressed",String(neuralMode==="simple"));
  $("#neuralModeStatus").textContent=message||(neuralMode==="volume"?"Объёмный режим · локальный WebGL":"Экономичная карта · без WebGL");
  if(neuralMode==="simple"){volumeRenderer?.stop();volumeCamera.clearPointers();volumeTap=null;}
  else syncVolume();
  drawNeuralCamera();
}
$("#neuralVolumeMode").addEventListener("click",()=>{if(neuralVisible())setNeuralMode("volume");});
$("#neuralSimpleMode").addEventListener("click",()=>{if(neuralVisible())setNeuralMode("simple");});
volumeCanvas.addEventListener("webglcontextlost",event=>{event.preventDefault();volumeRenderer?.fail();});
if(typeof window.IntersectionObserver==="function"){
  const observer=new window.IntersectionObserver(entries=>{
    volumeInView=!!entries[0]?.isIntersecting;syncVolume();
  },{threshold:0.01});
  observer.observe(volumeCanvas);
}
window.addEventListener("resize",()=>{if(volumeVisible())syncVolume();});
reducedMotion?.addEventListener?.("change",()=>{if(volumeVisible())syncVolume();});
function selectVolumeCluster(key){
  if(neuralVisible()&&neuralMode==="volume"&&memoryLoadStatus==="loaded")openMemoryCategory(key,false);
}
volumeCanvas.addEventListener("pointerdown",e=>{
  if(!volumeVisible()||!volumeCamera.down(e.pointerId,e.clientX,e.clientY))return;
  volumeTap=volumeCamera.pointers.size===1?{id:e.pointerId,x:e.clientX,y:e.clientY}:null;
  try{volumeCanvas.setPointerCapture?.(e.pointerId);}catch(_){}
});
volumeCanvas.addEventListener("pointermove",e=>{
  if(!volumeVisible()||!volumeCamera.pointers.has(e.pointerId))return;
  if(volumeTap&&Math.hypot(e.clientX-volumeTap.x,e.clientY-volumeTap.y)>6)volumeTap=null;
  volumeCamera.move(e.pointerId,e.clientX,e.clientY);volumeRenderer?.orbit(volumeCamera.snapshot());drawNeuralCamera();
});
volumeCanvas.addEventListener("pointerup",e=>{
  const tap=volumeTap?.id===e.pointerId;volumeCamera.up(e.pointerId);volumeTap=null;
  if(tap&&volumeVisible()){
    const rect=volumeCanvas.getBoundingClientRect();const key=volumeRenderer?.pick(e.clientX-rect.left,e.clientY-rect.top);
    if(key)selectVolumeCluster(key);
  }
});
for(const event of ["pointercancel","lostpointercapture"])volumeCanvas.addEventListener(event,e=>{volumeTap=null;volumeCamera.up(e.pointerId);});
for(const {key} of neuralApi.AREAS)$("#neuralCluster-"+key).addEventListener("click",()=>selectVolumeCluster(key));
function neuralVisible(){return gate.active&&currentView==="memory"&&!document.hidden;}
function resetNeuralCamera(){neuralCamera.reset();resetVolumeCamera();volumeTap=null;volumeRenderer?.stop();drawNeuralCamera();}
function clearNeuralSaved(){neuralSavedId=null;}
function markNeuralSaved(id){if(neuralVisible())neuralSavedId=id;}
function clampNeuralZoom(){neuralCamera.zoom=Math.max(.85,Math.min(1.12,neuralCamera.zoom));}
function drawNeuralCamera(){
  clampNeuralZoom();const {yaw,pitch,zoom}=neuralCamera.snapshot();
  for(const point of neuralApi.projection(yaw,pitch,zoom)){
    const node=$("#neuralNode-"+point.key),line=$("#neuralLine-"+point.key);
    node.style.left=point.x+"%";node.style.top=point.y+"%";
    line.setAttribute("x2",String(point.x));line.setAttribute("y2",String(point.y));
  }
  const current=neuralMode==="volume"?volumeCamera.snapshot():{yaw,zoom};
  $("#neuralCameraStatus").textContent="Поворот "+Math.round(current.yaw)%360+"° · Масштаб "+Math.round(current.zoom*100)+"%";
}
function renderNeuralMap(){
  const visible=neuralVisible(), query=search.value.trim();
  const ranked=visible&&rankedState?.query===query&&rankedState.mode==="ranked";
  const map=neuralApi.model({status:visible?memoryLoadStatus:"unloaded",records:visible?memoryRecords:[],aggregate:visible?memoryPage:null,
    searchMode:ranked?"ranked":null,searchItems:ranked?rankedState.data.items:[],
    selected:visible?activeFolder:null,savedId:visible?neuralSavedId:null});
  const summary=map.status==="loaded"?
    (map.source==="server_counts"?"Активных на сервере "+map.counted+" · получено предпросмотров "+map.received+
      (map.skipped?" · пропущено "+map.skipped+" записей.":"")+
      " · карта по фактическим счётчикам типов.":"Получено "+map.received+" · на карте "+map.counted+" · не полный размер хранилища."):
    map.status==="loading"?"Загружаю записи…":map.status==="error"?"Не удалось загрузить память.":"Память ещё не загружена.";
  $("#neuralSummary").textContent=summary;$("#neuralCoreCount").textContent=map.counted===null?"—":String(map.counted);
  const saved=map.nodes.find(n=>n.saved);
  $("#neuralHighlights").textContent=(map.matched!==null?"Подсветка: "+map.matched+" полученных совпадений серверного поиска. ":
    query&&visible?"Подсветка ожидает подтверждённый серверный ответ. ":"")+
    (saved?"Сервер подтвердил сохранение в области «"+saved.label+"».":"");
  for(const n of map.nodes){
    const node=$("#neuralNode-"+n.key),line=$("#neuralLine-"+n.key);
    $("#neuralCount-"+n.key).textContent=n.count===null?"—":String(n.count);
    node.disabled=!visible||map.status!=="loaded";
    node.dataset.highlight=n.matches>0?"yes":"no";node.dataset.saved=n.saved?"yes":"no";
    node.dataset.selected=n.selected?"yes":"no";node.dataset.loaded=n.count===null?"no":"yes";
    node.dataset.nonempty=n.count>0?"yes":"no";
    line.dataset.highlight=n.matches>0?"yes":"no";line.dataset.nonempty=n.count>0?"yes":"no";
    node.setAttribute("aria-label",FOLDERS[n.key].title+", "+(n.count===null?"не загружено":n.count+" активных")+
      (n.matches!==null?", совпадений "+n.matches:""));
    node.setAttribute("aria-pressed",String(n.selected));
    const cluster=$("#neuralCluster-"+n.key);
    cluster.querySelector("span").textContent=n.count===null?"—":String(n.count);
    cluster.disabled=node.disabled;Object.assign(cluster.dataset,node.dataset);
    cluster.setAttribute("aria-label",FOLDERS[n.key].title+", "+(n.count===null?"не загружено":n.count+" активных")+(n.matches!==null?", совпадений "+n.matches:""));
    cluster.setAttribute("aria-pressed",String(n.selected));
  }
  volumeMap=visible?map:null;syncVolume();
}
for(const {key} of neuralApi.AREAS)$("#neuralNode-"+key).addEventListener("click",()=>{
  if(neuralVisible()&&memoryLoadStatus==="loaded")openMemoryCategory(key);
});
neuralSurface.addEventListener("pointerdown",event=>{
  if(neuralVisible()&&!event.target?.closest?.("button")&&neuralCamera.down(event.pointerId,event.clientX,event.clientY)){
    try{neuralSurface.setPointerCapture?.(event.pointerId);}catch(_){}
  }
});
neuralSurface.addEventListener("pointermove",event=>{
  if(neuralVisible()&&neuralCamera.pointers.has(event.pointerId)){
    neuralCamera.move(event.pointerId,event.clientX,event.clientY);drawNeuralCamera();
  }
});
for(const event of ["pointerup","pointercancel","lostpointercapture"])neuralSurface.addEventListener(event,e=>neuralCamera.up(e.pointerId));
for(const [id,action] of Object.entries({neuralLeft:c=>c.rotate(-30),neuralRight:c=>c.rotate(30),
  neuralZoomOut:c=>c.scale(1/1.1),neuralZoomIn:c=>c.scale(1.1),neuralReset:c=>c.reset()}))
  $("#"+id).addEventListener("click",()=>{if(neuralVisible()){
    const camera=neuralMode==="volume"?volumeCamera:neuralCamera;action(camera);
    if(neuralMode==="volume")volumeRenderer?.orbit(camera.snapshot());drawNeuralCamera();
  }});
$("#neuralList").addEventListener("click",()=>{if(neuralVisible())(activeFolder||search.value.trim()?panel:branches).scrollIntoView({block:"start",behavior:"auto"});});
drawNeuralCamera();renderNeuralMap();

const avatarApi=window.K01AvatarStage, avatarCamera=new avatarApi.OrbitCamera();
const avatarStage=$("#avatarStage"),avatarTouch=$("#avatarTouch"),avatarCube=$("#avatarCube");
const avatarHomeMount=$("#avatarHomeMount"),avatarChatMount=$("#avatarChatMount");
let avatarImmersive=false, avatarRoom=false;
let avatarAppearanceManual="neutral",avatarAppearanceAuto=false;
const avatarAppearanceButtons={neutral:"avatarNeutral",studio:"avatarRoom",focus:"avatarFocus",dialogue:"avatarDialogue"};
const avatarAppearanceLabels={neutral:"нейтральное оформление",studio:"тестовая комната",focus:"фокус",dialogue:"диалог"};
const avatarCanvas=$("#avatarGlbCanvas"),avatarCubePanel=$("#avatarCubePanel");
let avatarModel="cube",avatarInView=true,avatarMorphPose=[0,0],avatarSkinPose=[0,0];
const avatarRenderer=window.K01AvatarGLB&&window.K01AvatarFixture?
  new window.K01AvatarGLB.Renderer(avatarCanvas,window.K01AvatarFixture.bytes):null;
const morphMotion=window.matchMedia?.("(prefers-reduced-motion: reduce)");
const morphReduced=()=>!!morphMotion?.matches;
const morphVisible=()=>avatarVisible()&&avatarInView&&avatarModel==="morph";
const morphClock=window.K01AvatarMorph?new window.K01AvatarMorph.MorphClock({
  audio:$("#avatarTestAudio"),urls:window.URL,raf:window.requestAnimationFrame?.bind(window),caf:window.cancelAnimationFrame?.bind(window),
  active:morphVisible,reduced:morphReduced,onPose:state=>{avatarMorphPose=state.pose;renderAvatarGLB();},
  onStatus:message=>{$("#avatarTimelineStatus").textContent=message;refreshMorphButtons();}
}):null;
const skinVisible=()=>avatarVisible()&&avatarInView&&avatarModel==="skin";
const skinClock=window.K01AvatarSkin?new window.K01AvatarSkin.SkinClock({
  raf:window.requestAnimationFrame?.bind(window),caf:window.cancelAnimationFrame?.bind(window),
  active:()=>skinVisible()&&avatarStage.dataset.state==="idle",reduced:morphReduced,
  onPose:progress=>{avatarSkinPose=[progress,0];renderAvatarGLB();},
  onStatus:message=>{$("#avatarSkinStatus").textContent=message;refreshSkinButtons();}
}):null;
function refreshSkinButtons(){
  const ready=skinVisible(),running=!!skinClock?.running;
  for(const id of ["avatarSkinNeutral","avatarSkinPose"])$("#"+id).disabled=!ready;
  $("#avatarSkinStart").disabled=!ready||running||avatarStage.dataset.state!=="idle"||!skinClock||typeof window.requestAnimationFrame!=="function"||morphReduced();
  $("#avatarSkinStop").disabled=!ready||!running;
}
function resetAvatarSkin(message="Нейтральная поза."){
  skinClock?.stop(message,false);avatarSkinPose=[0,0];$("#avatarSkinStatus").textContent=message;refreshSkinButtons();
}
function refreshMorphButtons(){
  const ready=morphVisible(),running=!!morphClock?.running;
  for(const id of ["avatarPoseNeutral","avatarPoseArm","avatarPoseJaw"])$("#"+id).disabled=!ready;
  $("#avatarTimelineStart").disabled=!ready||running||avatarStage.dataset.state!=="idle"||!morphClock||typeof window.requestAnimationFrame!=="function"||morphReduced();
  $("#avatarTimelineStop").disabled=!ready||!running;
}
function resetAvatarMorph(message="Нейтральная поза."){
  morphClock?.stop(message,false);avatarMorphPose=[0,0];$("#avatarTimelineStatus").textContent=message;refreshMorphButtons();
}
function syncAvatarRoom(mode=avatarStage.dataset.state){
  const scene=avatarApi.appearanceScene({manual:avatarAppearanceManual,automatic:avatarAppearanceAuto,state:mode});
  const changed=avatarStage.dataset.appearance!==scene;
  avatarRoom=scene==="studio";avatarStage.dataset.appearance=scene;
  avatarStage.dataset.room=avatarRoom?"test-room":"neutral";
  for(const [key,id] of Object.entries(avatarAppearanceButtons))$("#"+id).setAttribute("aria-pressed",String(!avatarAppearanceAuto&&avatarAppearanceManual===key));
  $("#avatarAutoAppearance").setAttribute("aria-pressed",String(avatarAppearanceAuto));
  const status=(avatarAppearanceAuto?"Авто по состоянию":"Вручную")+" · "+avatarAppearanceLabels[scene]+".";
  if($("#avatarAppearanceStatus").textContent!==status)$("#avatarAppearanceStatus").textContent=status;
  const roomStatus=avatarRoom?(avatarModel==="cube"?"Экономичная CSS-декорация · без WebGL":"Локальная 3D-комната · тестовая геометрия; экраны декоративные"):"Нейтральная геометрия · локальный фон";
  if($("#avatarRoomStatus").textContent!==roomStatus)$("#avatarRoomStatus").textContent=roomStatus;
  return changed;
}
function setAvatarModel(mode,message){
  resetAvatarMorph();resetAvatarSkin();
  avatarModel=mode==="fixture"?"fixture":mode==="morph"&&window.K01AvatarMorphFixture?"morph":mode==="skin"&&window.K01AvatarSkinFixture&&window.K01AvatarSkin?"skin":"cube";avatarStage.dataset.model=avatarModel;
  avatarCubePanel.hidden=avatarModel!=="cube";avatarCanvas.hidden=avatarModel==="cube";
  for(const [id,value] of [["avatarGlbMode","fixture"],["avatarMorphMode","morph"],["avatarSkinMode","skin"],["avatarCubeMode","cube"]])$("#"+id).setAttribute("aria-pressed",String(avatarModel===value));
  $("#avatarMorphControls").hidden=avatarModel!=="morph";$("#avatarSkinControls").hidden=avatarModel!=="skin";
  if(morphReduced()&&avatarModel==="morph")$("#avatarTimelineStatus").textContent="Анимация отключена настройкой уменьшения движения.";
  if(morphReduced()&&avatarModel==="skin")$("#avatarSkinStatus").textContent="Анимация отключена настройкой уменьшения движения.";
  $("#avatarModelStatus").textContent=message||(avatarModel==="fixture"?"Локальный GLB · нейтральный манекен":avatarModel==="morph"?"Локальный GLB · два тестовых морфа":avatarModel==="skin"?"Локальный GLB · 2 тестовых сустава и 1 клип":"Нейтральный CSS-куб · без WebGL");
  avatarTouch.setAttribute("aria-label",avatarModel!=="cube"?"Нейтральный GLB-манекен; вращение пальцем и масштабирование двумя пальцами":"Нейтральный тестовый куб; вращение пальцем и масштабирование двумя пальцами");
  if(avatarModel==="cube")avatarRenderer?.stop();else {
    avatarRenderer?.setFixture(avatarModel==="morph"?window.K01AvatarMorphFixture.bytes:avatarModel==="skin"?window.K01AvatarSkinFixture.bytes:window.K01AvatarFixture.bytes,avatarModel==="morph",avatarModel==="skin");renderAvatarGLB();
  }
  syncAvatarRoom();refreshMorphButtons();refreshSkinButtons();
}
function renderAvatarGLB(){
  if(avatarModel==="cube"||!avatarVisible()||!avatarInView){if(avatarModel==="morph")resetAvatarMorph("Тест вне видимой сцены. Нейтральная поза.");if(avatarModel==="skin")resetAvatarSkin("Тест вне видимой сцены. Нейтральная поза.");avatarRenderer?.stop();return;}
  if(!avatarRenderer){setAvatarModel("cube","GLB недоступен. Использую экономичный куб.");return;}
  try{avatarRenderer.draw(avatarCamera.snapshot(),avatarModel==="morph"?avatarMorphPose:avatarModel==="skin"?avatarSkinPose:[0,0],avatarRoom);}catch(_){setAvatarModel("cube","WebGL недоступен. Использую экономичный куб.");}
  refreshMorphButtons();refreshSkinButtons();
}
$("#avatarGlbMode").addEventListener("click",()=>{if(avatarVisible())setAvatarModel("fixture");});
$("#avatarMorphMode").addEventListener("click",()=>{if(avatarVisible())setAvatarModel("morph");});
$("#avatarSkinMode").addEventListener("click",()=>{if(avatarVisible())setAvatarModel("skin");});
$("#avatarCubeMode").addEventListener("click",()=>{if(avatarVisible())setAvatarModel("cube");});
for(const [id,pose] of [["avatarPoseNeutral",[0,0]],["avatarPoseArm",[1,0]],["avatarPoseJaw",[0,1]]])$("#"+id).addEventListener("click",()=>{
  if(morphVisible()){resetAvatarMorph();avatarMorphPose=pose;renderAvatarGLB();$("#avatarTimelineStatus").textContent=pose[0]?"Ручная поза: рука.":pose[1]?"Ручная поза: челюсть.":"Нейтральная поза.";}
});
$("#avatarTimelineStart").addEventListener("click",()=>{if(morphVisible()&&!morphReduced()&&avatarStage.dataset.state==="idle"){resetAvatarMorph();renderAvatarGLB();void morphClock?.start();}});
$("#avatarTimelineStop").addEventListener("click",()=>{resetAvatarMorph("Тест остановлен. Нейтральная поза.");renderAvatarGLB();});
$("#avatarSkinNeutral").addEventListener("click",()=>{if(skinVisible()){resetAvatarSkin();renderAvatarGLB();}});
$("#avatarSkinPose").addEventListener("click",()=>{if(skinVisible()){resetAvatarSkin();avatarSkinPose=[.5,0];renderAvatarGLB();$("#avatarSkinStatus").textContent="Ручная поза сустава из клипа GLB.";}});
$("#avatarSkinStart").addEventListener("click",()=>{if(skinVisible()&&!morphReduced()&&avatarStage.dataset.state==="idle"){resetAvatarSkin();renderAvatarGLB();skinClock?.start();}});
$("#avatarSkinStop").addEventListener("click",()=>{resetAvatarSkin("Тест остановлен. Нейтральная поза.");renderAvatarGLB();});
morphMotion?.addEventListener?.("change",()=>{if(morphReduced()){resetAvatarMorph("Анимация отключена настройкой уменьшения движения.");resetAvatarSkin("Анимация отключена настройкой уменьшения движения.");renderAvatarGLB();}refreshMorphButtons();refreshSkinButtons();});
avatarCanvas.addEventListener("webglcontextlost",event=>{event.preventDefault();setAvatarModel("cube","WebGL недоступен. Использую экономичный куб.");});
if(typeof window.IntersectionObserver==="function"){
  const observer=new window.IntersectionObserver(entries=>{avatarInView=!!entries[0]?.isIntersecting;renderAvatarGLB();},{threshold:.01});observer.observe(avatarCanvas);
}
window.addEventListener("resize",renderAvatarGLB);

const avatarStateLabels={idle:"Ожидание",listening:"Локальная запись",thinking:"Обработка запроса",speaking:"Воспроизведение речи",paused:"Пауза"};
function avatarVisible(){return gate.active&&!document.hidden&&(currentView==="home"||(currentView==="chat"&&avatarImmersive));}
function syncAvatarStage(){
  const mode=avatarApi.stageState({visible:avatarVisible(),recording:voice.state==="recording",
    playing:localSpeech.current?.started===true||(avatarPlayback&&!!speechUrl&&!speechPreview.hidden&&speechPreview.paused===false&&!speechPreview.ended),
    pending:chatBusy||!!sttController||!!ttsController});
  avatarStage.dataset.state=mode;$("#avatarStageStatus").textContent=avatarVisible()&&localSpeech.stopUnconfirmed?"Остановка звука не подтверждена":mode==="speaking"&&localSpeech.current?.started===true?"Локальная речь · браузер":avatarStateLabels[mode];
  const appearanceChanged=syncAvatarRoom(mode);
  $("#avatarStopSpeech").disabled=!(avatarImmersive&&avatarVisible()&&(localSpeech.current||localSpeech.stopUnconfirmed||["permission","recording"].includes(voice.state)||(!preview.hidden&&preview.paused===false)||!!speechUrl&&!speechPreview.hidden));
  if(!avatarVisible()||!avatarInView){if(avatarModel==="morph")resetAvatarMorph();if(avatarModel==="skin")resetAvatarSkin();avatarRenderer?.stop();}
  else if(avatarModel!=="cube"){if(avatarModel==="morph"&&morphClock?.running&&mode!=="idle"){resetAvatarMorph("Остановлено реальным голосовым состоянием.");renderAvatarGLB();}else if(avatarModel==="skin"&&skinClock?.running&&mode!=="idle"){resetAvatarSkin("Остановлено реальным голосовым состоянием.");renderAvatarGLB();}else if(appearanceChanged||!avatarRenderer?.gpu)renderAvatarGLB();}
  refreshMorphButtons();refreshSkinButtons();
}
function drawAvatarCamera(){
  const {yaw,pitch,zoom}=avatarCamera.snapshot();
  avatarCube.style.transform="scale("+zoom+") rotateX("+pitch+"deg) rotateY("+yaw+"deg)";
  if(avatarModel!=="cube")renderAvatarGLB();
  $("#avatarCameraStatus").textContent="Поворот "+Math.round(yaw)%360+"° · Масштаб "+Math.round(zoom*100)+"%";
}
function resetAvatarStage(){
  avatarAppearanceManual="neutral";avatarAppearanceAuto=false;syncAvatarRoom();setAvatarModel("cube");avatarCamera.reset();drawAvatarCamera();
}
function closeAvatarMode(){
  avatarCamera.clearPointers();
  if(!avatarImmersive){syncAvatarStage();return;}
  avatarImmersive=false;delete mainApp.dataset.avatarMode;
  avatarHomeMount.append(avatarStage);avatarChatMount.hidden=true;
  $("#avatarOpenHome").hidden=false;$("#avatarExit").hidden=true;$("#avatarExitNotice").hidden=true;$("#avatarJumpChat").hidden=true;$("#avatarStopSpeech").hidden=true;$("#avatarBackStageRow").hidden=true;$("#avatarChatLaunch").hidden=false;
  syncAvatarStage();
}
function openAvatarMode(){
  if(!gate.active||document.hidden||avatarImmersive||!["home","chat"].includes(currentView))return;
  showView("chat");
  avatarImmersive=true;mainApp.dataset.avatarMode="immersive";
  avatarChatMount.hidden=false;avatarChatMount.append(avatarStage);
  $("#avatarOpenHome").hidden=true;$("#avatarExit").hidden=false;$("#avatarExitNotice").hidden=false;$("#avatarJumpChat").hidden=false;$("#avatarStopSpeech").hidden=false;$("#avatarBackStageRow").hidden=false;$("#avatarChatLaunch").hidden=true;
  $("#chatView").scrollTop=0;$("#avatarExit").focus?.();syncAvatarStage();
}
function exitAvatarMode(){
  if(!avatarImmersive)return;
  closeAvatarMode();voice.reset();$("#avatarOpenChat").focus?.();
}
$("#avatarOpenHome").addEventListener("click",openAvatarMode);
$("#avatarOpenChat").addEventListener("click",openAvatarMode);
$("#avatarExit").addEventListener("click",exitAvatarMode);
$("#avatarJumpChat").addEventListener("click",()=>{if(avatarImmersive&&avatarVisible())form.scrollIntoView({block:"start",behavior:"auto"});});
$("#avatarBackStage").addEventListener("click",()=>{if(avatarImmersive&&avatarVisible())avatarStage.scrollIntoView({block:"start",behavior:"auto"});});
$("#avatarStopSpeech").addEventListener("click",()=>{
  if(!avatarImmersive||!avatarVisible())return;
  localSpeech.stop();
  for(const media of [preview,speechPreview])if(!media.hidden){media.pause();try{media.currentTime=0;}catch(_){}}
  if(voice.state==="permission")voice.reset();else if(voice.state==="recording")voice.stop();
  avatarPlayback=false;syncAvatarStage();
});
document.addEventListener("keydown",event=>{if(event.key==="Escape"&&avatarImmersive){event.preventDefault();exitAvatarMode();}});
speechPreview.addEventListener("playing",()=>{if(voiceCaptureActive()||!localSpeech.stop()){speechPreview.pause();avatarPlayback=false;syncAvatarStage();return;}avatarPlayback=!!speechUrl&&!speechPreview.hidden&&speechPreview.paused===false;syncAvatarStage();});
for(const event of ["play","pause","ended","error","emptied","waiting","stalled","seeking"])
  speechPreview.addEventListener(event,()=>{avatarPlayback=false;syncAvatarStage();});
avatarTouch.addEventListener("pointerdown",event=>{
  if(avatarVisible()&&avatarCamera.down(event.pointerId,event.clientX,event.clientY)){
    try{avatarTouch.setPointerCapture?.(event.pointerId);}catch(_){}
  }
});
avatarTouch.addEventListener("pointermove",event=>{
  if(avatarVisible()&&avatarCamera.pointers.has(event.pointerId)){avatarCamera.move(event.pointerId,event.clientX,event.clientY);drawAvatarCamera();}
});
for(const event of ["pointerup","pointercancel","lostpointercapture"])
  avatarTouch.addEventListener(event,e=>avatarCamera.up(e.pointerId));
for(const [id,action] of Object.entries({
  avatarLeft:()=>avatarCamera.rotate(-30),avatarRight:()=>avatarCamera.rotate(30),
  avatarZoomOut:()=>avatarCamera.scale(1/1.15),avatarZoomIn:()=>avatarCamera.scale(1.15),
  avatarReset:()=>avatarCamera.reset()
}))$("#"+id).addEventListener("click",()=>{if(avatarVisible()){action();drawAvatarCamera();}});
for(const [scene,id] of Object.entries(avatarAppearanceButtons))$("#"+id).addEventListener("click",()=>{
  if(!avatarVisible())return;
  // Preserve the original room-toggle interaction when manually selected.
  avatarAppearanceManual=scene==="studio"&&!avatarAppearanceAuto&&avatarAppearanceManual==="studio"?"neutral":scene;
  avatarAppearanceAuto=false;syncAvatarStage();
});
$("#avatarAutoAppearance").addEventListener("click",()=>{
  if(avatarVisible()){avatarAppearanceAuto=!avatarAppearanceAuto;syncAvatarStage();}
});
drawAvatarCamera();syncAvatarStage();

const graphicsModes={
  economy:{button:"#graphicsEconomy",label:"Экономичный · без декоративной анимации"},
  balanced:{button:"#graphicsBalanced",label:"Стандартный · обычные декоративные эффекты"},
  quality:{button:"#graphicsQuality",label:"Максимальный · усиленное оформление, объёмная память"}
};
function setGraphicsMode(mode) {
  if(!Object.prototype.hasOwnProperty.call(graphicsModes,mode))return;
  mainApp.dataset.graphics=mode;
  Object.entries(graphicsModes).forEach(([key,value])=>$(value.button).setAttribute("aria-pressed",String(key===mode)));
  $("#graphicsStatus").textContent=graphicsModes[mode].label;
  setNeuralMode(mode==="economy"?"simple":"volume");
  if(mode==="economy")setAvatarModel("cube");
}
for(const [mode,config] of Object.entries(graphicsModes))
  $(config.button).addEventListener("click",()=>{if(gate.active&&currentView==="more")setGraphicsMode(mode);});
setGraphicsMode("economy");

const memoryLinks=new window.K01MemoryLinks.LinksPanel({
  get:id=>$("#"+id),element:name=>document.createElement(name),api,
  active:s=>editCurrent(s)&&!!s.record&&!s.busy&&!s.blocked,
  openEdit:id=>void openMemoryEdit(id),onMutating:()=>folderGraph.invalidateRelations("Связи могли измениться. Проверь вручную.")
});
$("#linksOpen").addEventListener("click",()=>{if(editSelection&&!editSelection.busy&&!editSelection.blocked){memoryAttachments.close();void memoryLinks.open(editSelection);}});

const attachmentDownloads=new Map();
function clearAttachmentDownloads(){
  for(const [url,timer] of attachmentDownloads){clearTimeout(timer);window.URL.revokeObjectURL(url);}
  attachmentDownloads.clear();
}
function deliverAttachment(bytes,filename){
  const url=window.URL.createObjectURL(new Blob([bytes],{type:"application/octet-stream"}));
  const timer=setTimeout(()=>{if(attachmentDownloads.delete(url))window.URL.revokeObjectURL(url);},10000);
  attachmentDownloads.set(url,timer);
  const a=document.createElement("a");a.href=url;a.download=filename;a.hidden=true;
  try{document.body.append(a);a.click();}finally{a.remove();}
}
async function fetchAttachment(path,signal){
  const {epoch}=gate.snapshot();
  if(!gate.valid(epoch)||signal.aborted)return null;
  const response=await fetch(path,{credentials:"same-origin",cache:"no-store",redirect:"error",signal,headers:{Accept:"application/octet-stream"}});
  if(!gate.valid(epoch)||signal.aborted||response.status===401){
    try{void response.body?.cancel().catch(()=>{});}catch(_){}
    if(gate.valid(epoch)&&response.status===401)showLogin(SESSION_REJECTED_NOTICE);
    return null;
  }
  return response;
}
const memoryAttachments=new window.K01MemoryAttachments.AttachmentPanel({
  get:id=>$("#"+id),element:name=>document.createElement(name),api,download:fetchAttachment,
  deliver:deliverAttachment,clearDownloads:clearAttachmentDownloads,
  active:s=>editCurrent(s)&&!!s.record&&!s.busy&&!s.blocked,
  subtle:window.isSecureContext?window.crypto?.subtle:null
});
$("#attachmentsOpen").addEventListener("click",()=>{if(editSelection&&!editSelection.busy&&!editSelection.blocked){memoryLinks.close();void memoryAttachments.open(editSelection);}});
const folderGraph=new window.K01FolderGraph.FolderGraph({
  get:id=>$("#"+id),element:name=>document.createElement(name),
  current:()=>realFolderBrowser.graphSnapshot(),openNode:(key,gen)=>realFolderBrowser.openGraphNode(key,gen),
  loadRelations:(key,gen,signal)=>memoryLinks.controller||editSelection?.saving?null:realFolderBrowser.graphRelations(key,gen,signal),
  active:neuralVisible,volume:volumeApi,Camera:avatarApi.OrbitCamera,win:window
});
const realFolderBrowser=new window.K01FolderBrowser.FolderBrowser({
  get:id=>$("#"+id),element:name=>document.createElement(name),api,
  active:()=>gate.active&&currentView==="memory"&&!document.hidden,
  openEdit:id=>void openMemoryEdit(id),selectedCategory:()=>activeFolder,onNavigate:()=>{memoryLinks.close();memoryAttachments.close();},onGraph:(data,closed)=>folderGraph.update(data,closed)
});
const taskControls=new window.K01AgentControls.TaskControlPanel({
  get:id=>$("#"+id),element:name=>document.createElement(name),api,
  active:selection=>gate.valid(selection.epoch)&&currentView==="work"&&!document.hidden,
  onLock:()=>setAgentButtons(agentBusy),onClose:()=>{if(gate.active&&currentView==="work"&&!document.hidden)void loadTasks();}
});
notificationFeed=new window.K01AgentNotifications.NotificationFeed({
  get:id=>$("#"+id),element:name=>document.createElement(name),api,
  active:agentVisible,canRequest:()=>!agentBusy&&!agentRead&&!workerRead&&!taskControls.opened,
  onBusy:()=>setAgentButtons(agentBusy)
});
planPreview=new window.K01PlanPreview.PlanPreview({
  get:id=>$("#"+id),element:name=>document.createElement(name),api,active:agentVisible,
  crypto:window.isSecureContext?window.crypto:null
});
planRuntimePanel=new window.K01PlanRuntimeUI.RuntimePanel({
  get:id=>$("#"+id),element:name=>document.createElement(name),api,active:agentVisible
});
coreReadinessPanel=new window.K01CoreReadinessUI.CoreReadinessPanel({
  get:id=>$("#"+id),element:name=>document.createElement(name),api,
  active:()=>gate.active&&currentView==="more"&&!document.hidden
});
platformAuthPanel=new window.K01PlatformAuthUI.PlatformAuthPanel({
  get:id=>$("#"+id),active:()=>gate.active&&currentView==="more"&&!document.hidden,
  secure:()=>window.isSecureContext,credential:()=>window.PublicKeyCredential
});
textStatsPanel=new window.K01TextStats.TextStatsPanel({
  get:id=>$("#"+id),element:name=>document.createElement(name),active:agentVisible
});
projectDraftPanel=new window.K01ProjectDraftUI.ProjectDraftPanel({
  get:id=>$("#"+id),element:name=>document.createElement(name),active:agentVisible
});
const reminders=new window.K01ReminderUI.ReminderPanel({
  get:id=>$("#"+id),element:name=>document.createElement(name),api,
  active:()=>gate.active&&currentView==="work"&&!document.hidden,
  timer:setTimeout,cancelTimer:clearTimeout,onChanged:()=>void loadTasks()
});
const installButton=$("#installButton"); let deferredInstall=null;
window.addEventListener("beforeinstallprompt",event=>{event.preventDefault();deferredInstall=event;installButton.hidden=false;});
installButton.addEventListener("click",async()=>{if(!deferredInstall)return;deferredInstall.prompt();await deferredInstall.userChoice;deferredInstall=null;installButton.hidden=true;});
if("serviceWorker" in navigator) window.addEventListener("load",()=>navigator.serviceWorker.register("./sw.js").catch(()=>{}));
window.addEventListener("load",checkSession);
