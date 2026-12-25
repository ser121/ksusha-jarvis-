(function(root) {
  "use strict";
  const FOLDERS = {
    people: {title: "Сведения и люди", types: ["fact"]},
    projects: {title: "Проекты", types: ["project"]},
    tasks: {title: "Задачи и планы", types: ["task"]},
    ideas: {title: "Решения", types: ["decision"]},
    knowledge: {title: "Предпочтения", types: ["preference"]},
    notes: {title: "Разговоры и события", types: ["conversation_note", "event"]},
  };
  function textValue(value) { return typeof value === "string" ? value : JSON.stringify(value) ?? ""; }
  function memoryItems(records, folder = null, query = "") {
    const terms = query.trim().toLocaleLowerCase("ru").split(/\s+/).filter(Boolean);
    return records.filter(item => {
      if (!item || item.status !== "active" || (folder && !FOLDERS[folder]?.types.includes(item.item_type))) return false;
      const text = [item.title, item.item_key, textValue(item.content)].join(" ").toLocaleLowerCase("ru");
      return terms.every(term => text.includes(term));
    });
  }
  function russianCount(count,one,few,many) {
    if(!Number.isSafeInteger(count)||count<0)return "—";
    const tail=count%100, last=count%10;
    return count+" "+(tail>=11&&tail<=14?many:last===1?one:last>=2&&last<=4?few:many);
  }
  class SessionGate {
    constructor() { this.epoch = 0; this.active = false; this.controller = null; }
    start() { this.end(); this.active = true; this.controller = new AbortController(); return this.epoch; }
    end() { this.active = false; this.epoch++; this.controller?.abort(); this.controller = null; }
    snapshot() { return {epoch: this.epoch, signal: this.controller?.signal}; }
    valid(epoch) { return this.active && this.epoch === epoch; }
  }
  const taskLabels = {queued: "В очереди", running: "Выполняется", succeeded: "Завершено", failed: "Ошибка", cancelled: "Отменено"};
  const moduleApi = {FOLDERS, textValue, memoryItems, russianCount, SessionGate, taskLabels};
  if (typeof module !== "undefined" && module.exports) module.exports = moduleApi;
  else root.K01UI = moduleApi;
})(globalThis);
