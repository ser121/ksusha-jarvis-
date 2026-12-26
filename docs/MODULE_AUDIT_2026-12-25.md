# Аудит всех направлений K-01 — 25.12.2026

Аудит исходного кода точного [PR #62](https://github.com/ser121/ksusha-jarvis-/pull/62)
`dcee7a9d8ccba99de90d007d6481877d267edf7e`,
[CI success 432](https://github.com/ser121/ksusha-jarvis-/actions/runs/51798910676)
(316 Python +116 JS, 20 статических ресурсов) и фактического
синтетического Chromium на мобильных размерах. Это не учёт состояния VPS;
при начале аудита последний проверенный Docker #57 (393 теста),
новый кандидат проверяется отдельно. Провайдеры не включены, нет
чтения/передачи реальных данных, реальной модели или оплаты.

Оценка инженерная по пяти критериям на модуль из
[READINESS_AUDIT.md](READINESS_AUDIT.md); каждый 0/½/1, равные веса.
Не оценка вероятности успеха или доля выполненного пользовательского
сценария. По исторической трактовке 69,1%; уточнённый строгий аудит
**68,2%** (SECURITY 70% вместо 80%, критерий общих ресурсных
ограничений неполон; не регрессия нового PR). Остальные критерии не
повышены только по числу тестов.

| Модуль | Готовность кода | Фактическое и оставшиеся части |
|---|---:|---|
| CORE | 80% | сменяемые адаптеры, локальные HTTP/mock contracts и отбор памяти; реальной модели, переноса личности и независимости нет; см. обязательные исправления ниже |
| MEMORY | 80% | SQLite, поиск, CRUD/versions, staged папки/связи/файлы, export/restore, PWA; не проверены полный перенос истории, файлы и физический iPhone |
| AGENT | 80% | очередь UTC, CAS, recovery, приоритеты, пауза, DAG, ручной run-one, локальные напоминания, PWA; отсутствуют постоянный worker/heartbeat/report/планировщик и OS push |
| TOOLS | 60% | три разрешённых локальных read-only инструмента; нет полного каталога, granular grants и реальных интеграций |
| VOICE | 70% | интерфейс, локальная запись/проверенное синтетическое воспроизведение Chromium, русские mock STT/TTS; нет реального провайдера, регистрации голоса/continuous conversation/Siri |
| SECURITY | 70% | auth/revocation, owner scope, no-store, локальные bounds части API, rollback; не полные сквозные ограничения, реальные TLS/Face ID/доступы не проверены |
| INTERFACE | 80% | пять разделов, рабочая память/очередь, чат/voice UI, графические режимы; Safari/iPhone/VoiceOver не проверены |
| SERVER | 80% | pinned build, verified archive, staging/rollback rehearsal; health не проверяет все stores, нет live monitoring/HTTPS/approved rollout |
| AVATAR | 40% | нейтральная GLB test fixture, orbit/pinch, CSS fallback; не готов реалистичный rig, морфы/visemes/полноценный импорт |
| NEURAL | 70% | actual categories/counts, 2D и процедурный 3D-мозг, переход к папкам, локальный поиск; импульсы декоративны, полноценного 3D-графа записей/связей ещё нет |
| VIRTUAL ENVIRONMENT | 40% | нейтральная CSS-комната, immersive-переход; не полноценная 3D-сцена |

## Проверенные пробелы, не открытие новых прав

1. **До любого реального CORE — приватность и расходы.**
   [chat](../backend/main.py) ныне ограничивает opt-in передачи
   подтверждённой памяти лишь для именованных Yandex modes; generic
   OpenAI-compatible HTTPS может передавать выбранный контекст без
   отдельного согласия. [providers](../backend/providers.py):
   generic transport использует настройки proxy окружения и не имеет
   такого же request byte/token budget, как Yandex. До реального вызова
   сделать fail-closed разрешение передачи данных и расходов для любого
   remote provider, отдельно безопасный loopback. Никакой фактической
   передачи в тесте/аудите нет.
2. **Сквозные bounds.** В [chat](../backend/main.py) history без
   количества при парсинге и обычный body; перед selection загружаются
   все активные записи. [context](../memory/context.py) сортирует все
   записи, в том числе нулевой релевантности. Нужны bounded strict
   private body до чтения после auth, ограниченный history/context,
   локальная выборка и отказ при превышении, без отправки посторонней
   памяти. Синтетическая проверка без реального провайдера.
3. **Видимость очереди.** [tasks](../agent/tasks.py) list выбирает
   последние 50 (max100) с payload; старые paused/blocked могут не
   отображаться. PWA новая панель metadata-only, но список общий.
   Добавить bounded owner-only metadata pagination/status totals,
   отдельную отчётность, лимиты роста без удаления реальных данных.
4. **Постоянный AGENT.** [bounded scheduler](../agent/bounded_scheduler.py)
   max1h, completed объединяет success/failure, нет durable heartbeat.
   [worker](../agent/worker.py) проверяет alias MEMORY, но нужен
   симметричный предохранитель SESSION. Безопасный следующий этап:
   отдельно включаемый локальный процесс, один OS/process lock на
   очередь, bounded per-tick, backoff и метаданные состояния без
   аргументов/текста. Только существующие три read-only tools;
   не подключать внешние команды, модельные действия или разрешения.
   SIGTERM graceful; аварийный running не requeue/retry по возрасту,
   остаётся owner-visible, точный CAS/подтверждение остановки
   (см. [tasks](../agent/tasks.py)). Проверить duplicate worker,
   restart/SIGKILL, SQLite faults и восстановление queued на синтетике.
5. **SERVER.** [recovery](../memory/recovery.py) получает
   последовательные снимки двух SQLite, не общий атомарный снимок.
   В согласованном staging quiesce записи и worker, проверка обоих
   хранилищ, fresh session (не восстанавливать отозванные токены);
   /health лишь process/config, отдельная bounded readiness без
   private payload. Не считать probe проверкой VPS.
6. **Уведомления.** Только in-app reminders. Нужен отдельный согласованный
   HTTPS staging, direct opt-in разрешение OS, проверка locked screen,
   dedup/cancel. Важные напоминания остаются в штатных iPhone Reminders.
7. **Визуальная часть.** [GLB renderer](../app/avatar-glb.js) — узкий
   fixture subset, не произвольный rig; [neural renderer](../app/neural-volume.js)
   — процедурные clusters/декоративные импульсы на действительных
   counts. Развивать нейтральный rig/morph/viseme clock и настоящий
   визуальный граф записей/связей, не выдавать эффекты за вычисления.
   Окончательная внешность позже, изображения приватны.

## Порядок разработки и участие владельца

Комплексный isolated Docker → P0 privacy/bounds → безопасный
persistent local worker/restart + отчетность → уведомления как
отдельный opt-in staged increment → neutral rig/morph/viseme и
реальные связи в 3D. Независимые визуальные/голосовые задачи можно
вести параллельно, не меняя одну ветку. [Генплан](MASTER_PLAN.md),
[блокеры владельца](SERGEY_ACTIONS.md) с причинами и расходами.
До согласования не требуется предпринимать действия владельца;
никаких реальных provider calls, main merge, SSH/VPS или оплат.

### Последующее исправление (не меняет исторический #62)
В следующей ветке CORE исправлены generic remote отдельные consent и
billing flags, третий memory opt-in, no ambient proxy, owner-auth-first
64KiB/15s chat parser, bounded history/text/outgoing request/token/answer,
bounded owner-only context sample и positive relevance при remote memory.
Проверено synthetic tests, не реальные внешние вызовы. Остались
process-wide rate/concurrency and absolute transport deadline, оптимизация
SQL выборки и full on-device/real model. Не повышать общий критерий до
полного до проверки сквозных лимитов.

### Следующий шаг AGENT
[Local service](AGENT_LOCAL_SERVICE.md) подготовлен как отдельный
opt-in существующей staged v3 очереди, не startup service: single
automatic-worker lock, bounded tick/backoff, metadata heartbeat,
distinct outcomes, real synthetic SIGTERM/SIGKILL/restart,
running untouched. Привязка SESSION/MEMORY guard дополнена.
Полный мониторинг/длительный эксплуатационный тест, очередь metadata
pagination и OS delivery остаются отдельными задачами; рубрика остаётся
частичной для полного AGENT planner/report и эксплуатации.
