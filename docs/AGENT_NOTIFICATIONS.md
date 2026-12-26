# AGENT in-app terminal-event feed

`GET /agent/notifications/page?filter=all` is an authenticated owner-only,
no-store observation of the existing durable AGENT v3 task queue. It is
not a second reminder list: the existing reminder endpoint supplies
reminder-specific text/due times; this feed covers terminal outcomes for
all supported tools, including reminders, without exposing that text.

Each terminal task contributes exactly one event key of the form
`<task UUID>:<status>`. Status is `succeeded`, `failed` or `cancelled`; a
failed outcome also includes an explicitly owner-marked interrupted job
but does not expose its internal error code. It does not imply that
a worker is currently running or that an owner has been notified.

Records contain only event key, task UUID, allowed tool enum, terminal
status and canonical UTC completion timestamp. No task arguments,
results, exception messages, reminder text, or private memory are read
or transmitted by the projection. Nonterminal queued/running jobs do
not create events.

* Filters: `all` (default), `succeeded`, `failed`, `cancelled`.
* The response includes availability, staging/migration status, schema
  version, filter, exact supplied cursor, next cursor, bounded items and
  observation time. There is no claimed unread/delivery state.
* Newest completion first, with descending immutable UUID as a
  deterministic tie-breaker. At most 20 events per page. Pass
  the exact URL-encoded `next_after` value as `after`, together with the
  same filter. Refresh the first page to see newly completed tasks.
  Pages are observations of live durable rows, not a held historical
  snapshot; deduplicate by event key across refreshes and restarts.
* A v0/v2 queue reports migration required; it is not upgraded. Missing,
  malformed, aliased or unsupported storage, invalid terminal metadata,
  or an exhausted SQLite observation budget returns a generic 503
  without partial events. Noncanonical or mismatched cursors return 422.

The feed uses the existing read-only v3 snapshot/alias/standalone
rollback-journal guard and bounded SQLite progress budget, with no
implicit queue migration, creation, or change. No worker starts from
this request. No durable read/acknowledgment state, push notification,
real operating-system delivery, external messages, background execution,
provider call, purchase or server deployment is implemented here.
Persistent acknowledgement, if later requested, must use separate
approved schema staging, backups and verification. Device delivery and
worker deployment require explicit separate integration and consent.

## PWA: явный просмотр событий в разделе «Работа»

Кнопка «События задач» открывает отдельную локальную панель журнала.
Запрос выполняется только при её открытии, явном обновлении, смене фильтра
или переходе страницы. Нет фонового опроса или автоматического запуска
задач. «Все события», «Успешные», «Ошибки», «Отменённые» используют строго
ограниченные страницы по 20 строк, точный scoped cursor и порядок
по UTC с точностью до микросекунды и UUID по убыванию.

Ответ проверяется по точному набору полей, canonical UUID/UTC, enum
инструмента и статуса, event_key, уникальности строк, области и курсору.
Предел фактически полученных байтов — 16 KiB, UTF-8/JSON, no-store,
redirect:error; некорректный/недоступный ответ не сохраняет старые строки.
Страницы **заменяют**, а не дополняют DOM (event_key стабилен), так что
повторное обновление не накапливает дубликаты. Никаких unread/ack,
доставки, сохранения на телефон или автоматического повтора. При закрытии,
смене раздела, hidden или logout запрос прерывается, фильтр и DOM
очищаются. Старые v0/v2 явно показывают необходимость отдельной схемы
v3; отсутствующая очередь и 503 не вызывают legacy fallback или создание.

В каждой терминальной строке раскрывается блок «Точные данные для сверки»:
только `event_key`, `finished_at` (оригинальный UTC до микросекунды),
`filter` и исходный `after` текущей страницы (`null` означает первую страницу).
Обычная локализованная дата остаётся для удобства, но её нельзя использовать
вместо точной отметки времени. При необходимости оператор вручную выбирает
текст для отдельной сверки на согласованной изолированной копии — это не
подтверждение прочтения/доставки и не разрешение на запись или запуск.
Открытие блока не делает запросов, не вызывает буфер обмена, не сохраняет
данные и не меняет очередь; при замене/закрытии страницы блок удаляется
вместе с наблюдением. Никаких аргументов задачи, результатов или личного
текста здесь нет. См. отдельный экспериментальный локальный прототип в
`docs/AGENT_OFFLINE_ACK.md` (не интегрирован в PWA).

Ручное управление AGENT и просмотр напоминаний остаются отдельно.
Панель событий не создаёт, не отменяет, не отмечает и не перезапускает
задачи; отображает только metadata терминальных строк, без аргументов,
результатов, текста напоминаний и внутренней ошибки. Системные уведомления
iPhone, постоянная доставка, прочтение и пользовательский VPS не проверяются
этой панелью. Режим предназначен только для просмотра завершённых задач.

Опциональный тест `python scripts/agent_notifications_browser_smoke.py --chromium /path/to/chromium`
проверяет реальные страницы из синтетических terminal задач (20+5), фильтры,
уникальность, явное обновление, навигацию/hidden/logout, legacy и отсутствие
очереди. Проверяется точный UTC, event_key, filter и after и отсутствие нового
запроса при раскрытии. Отдельный явно подтверждённый операторский тест передаёт
эти поля со второй страницы в существующую CLI на отдельной синтетической копии;
исходная очередь и копия остаются побайтно неизменными. Сравнение исходных DB
fingerprint и сетевых методов подтверждает отсутствие записей/мутаций и
скачивания legacy full payload в v3. Это не физический Safari/iPhone, не доставка
и не интеграция CLI с приложением.
