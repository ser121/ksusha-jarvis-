# K-01 — аудит готовности 11 направлений

25.12.2026 · актуализированный интеграционный аудит на основе
[PR #47](https://github.com/ser121/ksusha-jarvis-/pull/47),
[точного коммита b6c0369](https://github.com/ser121/ksusha-jarvis-/commit/b6c0369cc9066b3b464c9565a6dd9d92d60d8e14).
Проверенная основа: [CI #47](https://github.com/ser121/ksusha-jarvis-/actions/runs/51756058497),
249 Python +82 JS. С #42 добавлены speaker policy (не модель), bounded
MEMORY pages, v2 реальные папки + staging/backup/PWA, local reminders +
opt-in read-only runner. Расширенный release smoke: 15 exact assets,
v1 preview/reminder persistence, v2 staging + nested placement persistence
и backup/restore. Этот документ **не подтверждает окончание нового
Docker run**, см. Actions именно интеграционного PR.

## Как читать проценты

Код: пять равновесных критериев на модуль, 20 баллов каждый,
`1` — реализован и проверен на локальной синтетической базе или
эквивалентном unit/HTTP тесте; `½` — часть возможности реализована;
`0` — работа отсутствует или только запланирована.
Оценка инженерная, не доля строк и не вероятность успеха. Для каждого
критерия ниже указан фактический результат и недостающая часть.
Это новая шкала расширенной области 11 направлений, не сравнивать
напрямую с прежними 8-модульными оценками.

Интеграция: отдельно 5 ворот для **конкретного SHA**:
(1) полный Python и JS CI, (2) loopback HTTP/ACL/contract tests,
(3) Docker build и smoke before/after, (4) artifact SHA-256/reload и
offline verification, (5) реальный e2e выбранной модели, голоса,
клиента/3D на iPhone. Каждый пройденный gate — 20%.
Не суммировать пройденные тесты разных коммитов. Последний реально проверенный Docker #42
не включает #43–47 и не подтверждает новый кандидат. До полной проверки следующего
точного кандидата интеграционный статус обозначается как pending.

Установленная система: **не измерена**. Из старой истории известны
health/message tests минимального VPS и SSH probe K01_PROBE_OK.
Не известно, что поддерживает текущий VPS и не установлен новый кандидат.
Процент от установленной системы нельзя оценивать без инвентаризации;
0 из 5 эксплуатационных ворот *нового кандидата* подтверждено:
инвентаризация/backup, install SHA, live health/persistence/rollback,
real provider/voice, real phone e2e. Это не означает, что старый VPS
работает на 0%.

## Код (пять критериев каждый)

| Модуль | Готовность кода | Критерии (1 / ½ / 0) |
|---|---:|---|
| CORE | **80%** | 1 сменяемый адаптер и named провайдеры; 1 mock/loopback HTTP contract, timeout/limits; 1 отбор подтверждённого контекста MEMORY; ½ долговременная личность и контекст в длинном диалоге; ½ выбранная реально доступная модель/локальное inference и перенос личности между провайдерами |
| MEMORY | **80%** | 1 owner-scoped SQLite и версии/архив; 1 ранжированный Unicode/FTS поиск с byte/concurrency ограничениями; 1 suggestions/review/edit CAS; ½ переносимый snapshot и миграция, но ChatGPT export/import целиком не проверен; ½ реальные v2 папки/placement и UI на staging, но нет attachments/links |
| AGENT | **80%** | 1 persistent очередь, транзакционный claim and run; 1 recovery interrupted/CAS и переносимый snapshot; 1 результаты безопасных задач; ½ ручная отмена/разрешение interrupted, но нет полного pause/resume/report; ½ opt-in bounded local runner + local reminders, нет постоянного планировщика, priority/dependency planner |
| TOOLS | **60%** | 1 закрытый registry/schema; 1 explicit owner/read-only ограничения и отказ неизвестному tool; ½ три реально исполняемых read-only инструмента вместо полного рабочего каталога; ½ базовые разрешения и типизация, но нет per-tool grant/confirm/audit; 0 разрешённые внешние документы/GitHub/проектные интеграции |
| VOICE | **70%** | 1 сменяемые STT/TTS и capabilities; 1 локальная запись/PCM bounds и consent; 1 русские SpeechKit mock/HTTP contracts и explicit paid opt-in; ½ черновик/ручное play/stop, нет полного barge-in/stream; 0 Siri/continuous dialog/viseme clock; speaker route contract без модели |
| SECURITY | **80%** | 1 owner token/cookie и revoke; 1 auth/owner scope и no-store; 1 rate/byte limits и no redirects/private cleanup; ½ secure-by-default config, но live HTTPS/proxy/secret store не проверены; ½ pinning и safe rollback, passkeys/Face ID/dependency audit и fine-grained permissions не готовы |
| INTERFACE | **80%** | 1 owner PWA и пять разделов, nav fix; 1 real MEMORY search/review/exact edit; 1 чат, очередь, explicit voice UI; ½ 3 graphics modes, neutral avatar and memory WebGL, нет финальных 3D assets; ½ mobile Chromium layouts/fallback, iPhone/Safari/VoiceOver не проверены |
| SERVER | **80%** | 1 pinned dependencies/base image and CI automation; 1 isolated build/smoke/archive на #42, новый точный запуск отдельно; 1 offline verifier и synthetic recovery rehearsal; ½ MEMORY/AGENT backups staged restore, не все реальные stores; ½ health/rollback plan, нет VPS monitoring/TLS/approved rollout |
| AVATAR | **40%** | 1 утверждённые эталон/архитектура/ТЗ; ½ narrow offline GLB preflight, нет полного Khronos intake; ½ neutral CSS orbit/immersive/state, нет реалистичного renderer; 0 rigged model, emotions/body/animation; 0 Russian viseme timing и iPhone asset runtime |
| NEURAL | **70%** | 1 actual categories/counts/ranked highlight/list fallback; 1 actual local procedural 3D mesh, orbit/pinch/pulses; ½ area focus/actual list и отдельный проводник реальных папок, нет единой 3D hierarchy/files; ½ bounded growth from counts, нет подтверждённых межзаписных links/CRUD; ½ reduced motion/visibility budget/WebGL context fallback/Chromium, нет финальной анатомии и mobile battery/Safari measurements |
| VIRTUAL ENVIRONMENT | **40%** | 1 архитектура scene/lighting/fallback; ½ тестовый CSS room toggle; ½ home→immersive chat переход, не общий AVATAR/MEMORY/WORK shell; 0 утверждённое объёмное окружение; 0 user-editable scene/real mobile performance |

**Итого по коду: 760/1100 = 69,1%** при равном весе 11 направлений.
На той же шкале предыдущий #42: 750/1100 (68,2%); прирост — частичный критерий AGENT bounded runner/reminders. Это не готовность к эксплуатации и не подтверждение независимости
от ChatGPT. Реальные CORE/VOICE, доступ к истории и полная безопасность
зависят от отдельного согласования.

## Интеграция по модулям: что действительно проверено до нового Docker

| Модуль | Проверенная база #47 | Что требуется дальше |
|---|---|---|
| CORE | Mock HTTP/loopback, отключённый без ключа | Реальная модель/регион и независимость |
| MEMORY | Full suite SQLite/auth/поиск/версии/backup, bounded preview, v2 stage + folders HTTP/UI | Docker before/after точного кандидата; полная пользовательская память |
| AGENT | Synthetic queue/atomic claim/backup/auth, local reminder due/cancel/runner | Docker queue persistence, длительный worker |
| TOOLS | Три read-only tool и отказ неподдерживаемым | Docker результаты; политика и расширение |
| VOICE | Mock STT/TTS, speaker routing policy и UI, disabled by default | Docker capabilities; реальный русский голос/микрофон |
| SECURITY | Auth/owner scope, revoke/no-store, mock | Docker cookie/revoke/ACL; реальный HTTPS/Face ID |
| INTERFACE | Node mock/real Chromium 3 viewport sizes, folder CRUD + reminders | Docker exact bytes 15 runtime assets; Safari iPhone |
| SERVER | #42 Docker, #47 unit suite, v2 staged synthetic recovery | Новый точный образ, smoke/reload/manifest, согласованный rollout |
| AVATAR | Neutral CSS и GLB offline fixture, Chromium | Docker exact assets, реальный GLB/render/lipsync |
| NEURAL | Real Chromium software WebGL synthetic, pulse/touch/fallback | Docker exact assets; физическое устройство/реальные links/files |
| VIRTUAL ENVIRONMENT | Neutral CSS room и immersive | Docker exact assets; итоговая сцена и переходы |

Последний #42: [Docker run](https://github.com/ser121/ksusha-jarvis-/actions/runs/51752473256)
прошёл 219 Python +64 JS, ещё без #43–47. Новый интеграционный
PR проверяет точный head SHA workflow без обращения к VPS.

## Что требует участия владельца

[Требуется участие Сергея](SERGEY_ACTIONS.md): конкретное действие, причина,
стоимость, результат. В первую очередь — отдельно согласованная read-only
инвентаризация VPS, затем выбранный CORE/VOICE и тесты на iPhone.
Отдельно предоставляются разрешённые данные/регламент переноса и
финальная rigged модель по утверждённому эталону. Ни ключи, ни фотографии
не публиковать. Владелец не обязан участвовать, пока продолжаются
безопасные работы над кодом.

Следующие независимые задачи: category→folder 3D navigation,
link/attachment schema с revision/backup, AGENT priorities/dependencies/
notifications, тесты fault injection и нагрузочные лимиты,
реальная модель AVATAR renderer только с нейтральным тестовым материалом,
полноценные scene transitions и улучшение 3D мозговой геометрии.
