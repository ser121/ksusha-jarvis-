# AGENT — зависимости задач (staged v3)

Второй этап после [AGENT queue controls](AGENT_QUEUE_CONTROLS.md).
Функции storage и claim реализованы внутри отдельной staging схемы, не
установлены на рабочем VPS. Никакого автоматического создания задач,
провайдера, внешней сети, shell, нового инструмента или фонового worker.

## Staging и совместимость

Legacy `user_version=0` и control v2 не меняются при старте, новый AGENT
по умолчанию legacy. Только новый изолированный синтетический файл:

```bash
python -m agent.queue_controls --dependencies --source /tmp/synthetic-agent-v2.sqlite3 --staging /tmp/new-agent-v3.sqlite3
```

Source read-only SQLite snapshot, новый 0600 файл, no in-place migration.
V3 переименовывает writable таблицу `agent_tasks_v2` в `agent_tasks_v3`.
Legacy view остаётся read-only. Старый v2 writer не может работать с новым
именем, даже если его старый SQL ошибочно направлен на v3. Хранимая схема
строго проверяется, нельзя понизить user_version при наличии графа.
Переключение рабочей базы и реальный worker требуют отдельного согласования.

## Семантика

- Отношение task → predecessor, только существующие UUID задач
  `clock.now` / `memory.search_count`. Reminder и другие инструменты не
  участвуют. До 8 предшественников на задачу, до 1000 рёбер на очередь,
  foreign keys ON, unique pair и no self. Нет передачи результатов или
  аргументов предшественника в следующий инструмент.
- `set_dependencies(id, predecessor_ids=[...], expected_revision=..., confirm=True)`
  внутренний storage API выбирает **полный** набор только у paused queued
  задачи. Изменение требует отдельного CAS revision и explicit confirm;
  stale, no-op, duplicate, self, missing, cycle, oversize, wrong tool и
  running/terminal отклоняются. Замена и повышение revision атомарны;
  при ошибке старый граф остаётся целым. Resume — отдельное подтверждённое
  изменение `set_control` по новой revision, не автоматический запуск.
- Перед claim проверяется весь ограниченный DAG (max 1001 строк на чтение,
  итеративная проверка циклов). Некорректный граф не пропускает даже
  независимую задачу; требуется проверенное восстановление или диагностика.
  Claim в BEGIN IMMEDIATE с SQL NOT EXISTS unmet predecessor. Только due,
  queued, unpaused и **все** предшественники succeeded. Priority/aging и due
  reminders прежние. Future/paused/running predecessors ждут;
  failed/cancelled блокируют, нет retry/автоматического удаления рёбер.
  Владелец может явно изменить набор, снова приостановив queued задачу;
  нельзя отменять или переписывать выполненные действия.
- Read-only metadata в v3 task response: dependencies (до 8 объектов id/status)
  и dependency_state: ready (все succeeded или нет рёбер), waiting
  (незавершённые), blocked (есть failed/cancelled). Это статус зависимостей,
  **не** гарантия запуска или состояния самой задачи.
- Существующие owner-only list и run-one уже учитывают граф. [Mutation HTTP](AGENT_CONTROL_HTTP.md) добавлен в следующей ветке;
  [мобильные кнопки](AGENT_CONTROLS_PWA.md) добавлены далее; планирование
  автоматических цепочек, уведомления и реальное фоновое выполнение ещё
  не реализованы.

## Резервное восстановление

AGENT verifier проверяет точный набор объектов/индексов/constraints,
целостность SQLite, разрешённые IDs/tool/status, целостный DAG, max edges,
отсутствие работающих/успешных задач с неудовлетворённым предшественником.
MEMORY bundle format 4 для AGENT v3 добавляет agent_dependencies:
edge_count, dependent_tasks, queued_waiting, queued_blocked (агрегаты без
результатов/аргументов). Legacy форматы 1–3 прежние; попытка спрятать v3
под старый формат или подделать агрегаты отклоняется. Полное восстановление
синтетического MEMORY v4+AGENT v3 в отдельную директорию проверяется
без запуска worker после restore; отдельные тестовые run-one явно
проверяют зависимости. Новый Docker и реальные устройства отдельно.
