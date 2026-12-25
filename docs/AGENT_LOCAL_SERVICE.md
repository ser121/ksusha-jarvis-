# AGENT — явно включаемый локальный worker (staged v3)

Это код для отдельного, согласованного изолированного окружения. Не установлена
служба на VPS, не включён автозапуск, не изменён Docker/Compose. Не запускается
при импорте, старте API, перезапуске контейнера или открытии PWA. Ничего не
мигрирует автоматически и не отправляет наружу. Рабочий режим, постоянные
расходы, уведомления и реальное хранилище владельца требуют отдельного согласования.

## Явный запуск только на заранее подготовленной тестовой копии

Предварительно требуется **существующая** отдельная очередь schema v3, созданная
с помощью прежней согласованной stage-only процедуры 0→2→3. Новый/пустой файл,
legacy v0 или v2 не принимаются режимами serve/status. Существующий v3
проверяется по схеме и целостности при старте. Ничего не создавать в рабочей БД.

В согласованном disposable окружении, с переменными путей только к синтетическим
копиям AGENT, MEMORY, legacy JSON и SESSION:

```bash
python -m agent.worker --serve --confirm-local-worker --interval 15
# В другом локальном терминале (чтение):
python -m agent.worker --status
```

Без `--confirm-local-worker` serve не запускается. Интервал 5–120 секунд;
одна eligible queued задача на тик, после каждой попытки ожидание не менее
интервала, backoff простоя до 120 секунд. Выполняются только существующие
owner-authorized локальные `clock.now`, `memory.search_count`, `reminder.local`
(только сохранение локального результата). Нет model-generated/tool discovery,
shell/network, доступа к провайдерам, новых прав, push или SSH.
Режим может работать до SIGINT/SIGTERM. Сигнал прекращает следующий claim,
но не отменяет уже начатую операцию: она должна завершиться обычным путём.

## Очередь, lock и восстановление

- Локальная POSIX FS, owner-controlled каталог (без group/other write),
  приватный regular queue file 0600, без symlink/hardlink последнего компонента.
  Путь канонизируется, aliases MEMORY/legacy/SESSION (и SQLite sidecars) запрещены,
  как и такие aliases у файлов worker. SQLite reconnect работает mode=rw:
  пропавшая база не пересоздаётся.
- Неблокирующий POSIX `flock` на `<queue>.worker.lock` (0600, тот же inode,
  никогда не unlink). Дубликат автоматического worker, включая прежний
  bounded `--poll`, получает отказ. Существующие явные ручные API/CLI
  run-one не включают автозапуск и сохраняют SQLite atomic claim; lock автоматических
  worker не является доказательством остановки конкретного ручного исполнителя.
- `<queue>.worker-status.json` 0600 — только метаданные: UUID запуска,
  состояние running/stopped/error, предыдущее наблюдаемое состояние,
  started_at/heartbeat_at UTC, исход последнего тика и отдельные счётчики
  ticks/succeeded/failed/idle текущего запуска. Никаких task arguments/results,
  текста или secrets. Запись атомарна с fsync file/directory, чтение строго
  валидирует bounded JSON. `--status` не запускает worker; при отсутствии
  status возвращает not_started. Это наблюдение последнего запуска serve,
  не гарантированная live readiness API/VPS; устаревший heartbeat может
  означать длительную операцию, остановку процесса или потерю записи.
- Сбой AGENT DB, lock или status останавливает worker (fail closed), без
  повторной попытки неопределённого claim. Если инструмент сообщил ошибку,
  задача завершена как failed обычным хранилищем, счётчик отдельно;
  автоматического retry/requeue нет.
- SIGKILL/неожиданное завершение может оставить running, heartbeat прежнего
  запуска тоже останется running. Новый явно запущенный worker приобретает
  kernel lock, продолжает только eligible queued; running/failed/cancelled
  не запускаются повторно. Никакого inference по возрасту или heartbeat:
  решение по interrupted — отдельно через существующий exact claim CAS
  и явное подтверждение, что исходный worker действительно остановлен.
  Счётчики нового запуска начинают с нуля, предыдущий state информативен.
  Если проверка целостности/схемы после аварии не проходит (в том числе если
  read-only preflight не может прочитать hot journal), worker откажется
  запускаться; требуется отдельное восстановление, а не автоматическое
  повреждающее вмешательство.
- Приоритет/пауза/DAG gates прежней schema v3 сохраняются. Ни сервис,
  ни восстановление не разблокируют автоматически failed/cancelled dependencies.
  При backup/restore необходимо согласованно остановить writers и worker;
  status/lock не входят в SQLite data bundle. Не копировать старый session store
  при восстановлении. Само переключение на VPS не выполнено.

## Проверка и границы

```bash
python -m unittest discover -s tests -p test_agent_local_service.py -v
```

Синтетические временные базы, реальные локальные subprocess: duplicate refusal
serve/poll, SIGTERM, SIGKILL/restart, interrupted running остаётся untouched,
queued executes, status private, lock inode сохраняется. Unit: terminal
success/failure/idle, backoff, stop during task, queue/status failure,
отказ alias/symlink/hardlink/permissions/legacy/missing/no-confirm.
Нужны дополнительные независимые задачи: защищённая owner-only readiness/status UI
и отчётность, bounded metadata queue pagination и quotas, реальные iPhone
delivery только после отдельного HTTPS staging/разрешений. Важные напоминания
пока остаются в штатном iPhone Reminders.

Local POSIX FS и доверенный owner-controlled каталог — обязательная граница;
процесс не защищается от намеренной замены файлов самим владельцем или root.

### Owner-only HTTP observations (candidate)

Two read-only, no-store routes use the existing owner API-key/session guard:

* `GET /agent/worker/status` gives the validated heartbeat and an observation:
  `not_started`, `running_reported`, `stale`, `stopped_reported`, `error_reported`, or
  `unavailable`. Running heartbeats older than 180 seconds (or in the
  future) are stale. Neither a fresh heartbeat nor a stale, stopped, or
  missing heartbeat proves the current process state. Do not use any
  observation as authorization to resolve an interrupted task.
* `GET /agent/queue/page?filter=all` returns up to twenty task metadata rows
  and exact overlapping filter totals in the same read snapshot. Filters:
  all, queued, running, succeeded, failed, cancelled, paused, blocked,
  waiting, due, eligible. Due includes paused/blocked tasks. Eligible
  means currently queued, unpaused, due, and dependency-ready; it is not
  a promise that a worker is alive or will execute a task. For the next
  page pass the exact `next_after` with the same filter as `after`. The
  immutable id ordering avoids priority-driven reorder; changes between
  pages are live observations, not a held historical snapshot. Refresh
  the first page to see newly added or changed tasks. Exact counts can
  scan the queue; an observation is refused with 503 if its two-second
  SQLite query deadline or two-million VM step budget is exhausted.
  No partial totals are reported.

The routes expose no task argument, result, reminder text, raw error,
file path or queue mutation. Existing v0/v2 queue files report migration
required and are not changed; missing, malformed, aliased or unsupported
storage returns a generic 503. Observation requires the private, standalone
rollback-journal SQLite format produced by staging (WAL mode is refused,
since a read-only open can create shared-memory sidecar files). Do not
change a live queue's journaling mode to satisfy this endpoint. Neither
route starts, installs, migrates, unlocks, retries, or resolves a worker.
The owner interface and verified device notifications remain future work.

### PWA — наблюдение в разделе «Работа»

Клиент показывает состояние из `GET /agent/worker/status` с указанием
времени наблюдения, heartbeat, начала запуска, отдельных счётчиков
успеха, ошибок и простоя. Тексты «Сообщено о работе», «Устаревший
heartbeat», «Сообщено об остановке», «Сообщено об ошибке» не являются
свидетельством текущего процесса либо разрешением на восстановление.
Нет кнопок запуска, остановки, разблокировки или восстановления worker.
Проверка по входу в раздел и явной кнопке, без фонового опроса.

Очередь v3 показывает 11 точных пересекающихся счётчиков, фильтр, до
20 metadata-only строк, первую и следующую страницы со scoped cursor.
Не загружает общий `/agent/tasks` и не отображает аргументы, результаты
или текст напоминаний. Используются точные схемы ответа, canonical
UUID/UTC, проверка согласованности счётчиков, фильтра, сортировки,
cursor, формального наблюдения и actual-byte limit 16 KiB (page) /
4 KiB (worker); no-store и redirect:error. Старая схема v0/v2 доступна
только после точного подтверждённого migration_required и явного выбора
старого списка (до 50 последних; предупреждение о payload старого API,
projection без аргументов/результатов). Ошибка/отсутствие схемы не
создаёт очередь, не включает legacy fallback. Невалидное или позднее
наблюдение не может восстановить строки после смены вида, hidden или logout.

Ручные действия остаются отдельными кнопками. Приоритет, пауза,
зависимости и возобновление используют прежние отдельные CAS-подтверждения;
напоминание отменяется через отдельный panel с подтверждением. Изменение
фильтра, просмотр состояния, переключение страниц не запускают задачу.
При неоднозначном результате ручного действия — явная перепроверка,
нет auto-retry. Системные уведомления iPhone не реализованы.

Синтетический тест `python scripts/agent_status_browser_smoke.py --chromium /path/to/chromium`
проверяет 26 задач, две страницы, реальные фильтры, наблюдения, auth и
очистку в Chromium 390×844, 320×568, 844×390 без мутаций/старого payload
при v3; legacy и отсутствующая очередь проверены отдельно. Это не
физический iPhone, не установленный worker и не VPS.
