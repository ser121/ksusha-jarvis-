# AGENT — приоритеты, пауза и возобновление (staged v2)

Storage/claim v2; позднее добавлены [v3 зависимости](AGENT_DEPENDENCIES.md)
и [закрытый HTTP control](AGENT_CONTROL_HTTP.md); [PWA UI](AGENT_CONTROLS_PWA.md) в следующей ветке. Никакого фонового сервиса
при импорте/старте, нового инструмента, shell, сети, провайдера или действий
на VPS.

## Совместимость и staging

Legacy AGENT (SQLite `user_version=0`) продолжает работать по прежнему
порядку due_at → created_at → id, поля и результат API без изменений.
Новый файл по умолчанию также legacy. Схема 2 создаётся только явно в
**новом** файле на синтетической копии:

```bash
python -m agent.queue_controls --source /tmp/synthetic-agent.sqlite3 --staging /tmp/new-agent-v2.sqlite3
```

Source read-only SQLite snapshot, exclusive 0600 destination, без in-place
migration; проверяется структура до и после. Старый worker не может писать
в staged queue: legacy имя `agent_tasks` — view без writable triggers,
новая таблица `agent_tasks_v2` хранит старые поля + priority/paused/control_revision.
Не использовать новые данные со старой версией. Не переключать рабочий путь,
не запускать реальный worker без отдельного согласования.

## Семантика

- priority: 0 (обычный), 1 (повышенный), 2 (высокий), по умолчанию 0.
- paused: boolean, по умолчанию false; только queued `clock.now` и
  `memory.search_count`. Reminder не управляется этой функцией.
- `set_control(id, priority=..., paused=..., expected_revision=..., confirm=True)`
  — внутренний storage API; точная CAS revision и strict типы. No-op,
  stale, unknown, running/terminal, неподтверждённое и неподдерживаемое
  изменение отклоняется. Пауза не отменяет или не прерывает running worker.
  Отмена paused queued задачи терминальная и сбрасывает pause в одной
  транзакции. Автоматический retry не добавлен.
- Claim выбирает только queued, due и unpaused. Высокий priority раньше
  среди не просроченных на час задач. Due reminders и задачи, просроченные
  на час, получают верхний tier; внутри tier старые due_at, created_at, id.
  Это ограничивает вытеснение при регулярной работе одного или нескольких
  worker, но не гарантирует срок запуска при перегруженной/остановленной
  очереди. Claim и control изменения эксклюзивны на SQLite BEGIN IMMEDIATE.
- Public HTTP не принимает priority/paused как неожиданные поля schedule.
  Существующий owner-only list и run-one показывают/учитывают staged
  metadata; отдельный [HTTP mutation route](AGENT_CONTROL_HTTP.md) готов в последующей ветке. Локальные тесты используют
  только synthetic data и старые разрешённые read-only инструменты.

## Резервное восстановление

AGENT backup verifier различает legacy и контрольную схему по точным
объектам, версиям, колонкам, индексам/constraint/view. В v2 проверяются
границы priority/revision, paused только queued и разрешённые tool.
MEMORY bundle сохраняет legacy форматы 1/2, новый **bundle format 3** для
AGENT v2 добавляет agent_schema_version и агрегаты agent_controls, без
содержимого задач. Проверяются SHA-256, точная новая схема и агрегаты; legacy
manifest не может скрыть v2. Restore в новый каталог не запускает worker.
Синтетические проверки: исходные байты, отказы/пауза/возобновление,
конкурентный claim/CAS, просрочка, reminder, старый worker не пишет,
повреждения и exact backup/restore. Docker этой ветки, live migration,
зависимости, HTTP и PWA проверены в последующих ветках; Docker v2/v3 отдельно.

Следующий отдельный этап — [AGENT staged v3 dependencies](AGENT_DEPENDENCIES.md).
Priority/pause v2 и старые backups сохраняют совместимость.
