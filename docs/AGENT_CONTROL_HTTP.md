# AGENT — явное управление существующими задачами через HTTP

Owner token или действующая cookie-сессия, no-store для всех ответов.
Никакого нового доступа, запуска worker, миграции, повторного выполнения,
планирования внешних инструментов или передачи аргументов/результатов.
Действуют прежние [v2 controls](AGENT_QUEUE_CONTROLS.md) и
[v3 dependency constraints](AGENT_DEPENDENCIES.md).

## Контракт

- GET `/agent/task-controls/capabilities`: ровно четыре boolean:
  `control_enabled`, `control_migration_required`, `dependency_enabled`,
  `dependency_migration_required`. Legacy v0 = false,true,false,true;
  staged v2 = true,false,false,true; staged v3 = true,false,true,false.
  Повреждённая или неизвестная схема/граф: 503.
- GET `/agent/tasks/{id}/control`: только `id,tool,due_at,status,priority,
  paused,control_revision`; v3 дополнительно `dependencies` (0–8
  пар id/status) и `dependency_state` (ready/waiting/blocked). Только
  canonical UUID и разрешённые clock.now/memory.search_count, без
  аргументов, результатов, напоминаний, других инструментов и личного текста.
  Статус зависимости не равен состоянию или сроку исполнения.
- GET `/agent/tasks/{id}/dependency-candidates[?after=<canonical UUID>]`:
  только v3 и точная paused queued задача. Страница до 20 элементов в
  порядке id, без target/reminders. Ровно `task_id,control_revision,after,
  items,next_after`, в items только `id,tool,status,due_at`. Cursor
  равен последнему id страницы, null на конце; не обещает snapshot между
  страницами. Страница не гарантирует, что любое сочетание допустимо:
  сервер заново проверяет граф при подтверждении.
- POST `/agent/tasks/{id}/control`: strict JSON
  `{"priority":2,"paused":true,"expected_revision":0,"confirm":true}`.
  При успехе изменяется только queued task, revision + 1, возвращается
  точная metadata. Пауза не прерывает работающий инструмент; resume
  отдельно и явно, не запускает worker.
- POST `/agent/tasks/{id}/dependencies`: strict JSON
  `{"predecessor_ids":[],"expected_revision":1,"confirm":true}`.
  Только v3, точная revision, paused queued, полный набор до 8 canonical
  UUID, без self/duplicate. Замена и revision + 1 одной транзакцией,
  не возобновляет. Даже после явного снятия pause failed/cancelled
  predecessor блокирует исполнение. Для удаления зависимости — снова
  pause, отдельно подтверждённая замена набора, отдельно resume.

JSON UTF-8, max 4096 bytes фактически прочитанного тела и declared
Content-Length, timeout 15 сек, только application/json, identity encoding,
без duplicate keys, nonfinite values, extra fields, coercions или
пропущенного confirm. Auth до чтения тела. Status 401 missing auth;
404 неизвестный task/predecessor; 409 stale, no-op, неподдерживаемая
задача, cycle или конфликт состояния; 422 invalid input; 413/415
size/content type; 408 timeout; 503 unsupported/corrupt queue.
Ошибки не отражают input, SQL или внутренние исключения. Не выполнять
автоматический retry после неоднозначного ответа: явно обновить metadata.

Синтетический loopback: v0/v2 остаются byte-identical без миграции;
v3 token и реальная cookie, concurrent CAS, bounded page, blocked/
ready и отдельный resume, cycle rollback, corrupt schema/graph/payload
fail closed, strict JSON и фактические stream limits, no-store.
Следующий [PWA controls](AGENT_CONTROLS_PWA.md) проверен в Chromium с
синтетическими v0/v2/v3. Exact Docker и физический iPhone отдельно.
