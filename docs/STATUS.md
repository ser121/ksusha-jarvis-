# K-01 — фактический статус разработки

Обновлено: 26.12.2026. Состояние относится к коду в проверяемой
интеграционной цепочке GitHub, а не к установленной системе на VPS.

**Следующая работа после #133:** [mTLS, recovery, MEMORY и Heritage (source-only)](CHECKPOINT_2026-12-27_MTLS_REVIEW.md). Без установки, выдачи реальных сертификатов или импорта личных данных.

**Замороженная точка восстановления #125:** [PR](https://github.com/ser121/ksusha-jarvis-/pull/125), exact `0d8fb3ce698ea190768bd3fb29d3a17e10adffe8`, [CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51816100423) + [Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51816100464) SUCCESS: 496 Python +192 JavaScript = 688, ещё 9 isolated worker checks, 87 exact image files и 34 public runtime assets. Артефакт скачан и независимо сверены 19 OCI blob digests, 13 layer diff_id, linux/amd64, точный source/image; не установлено на VPS. [Следующая отдельная разработка](NEXT_RELEASE_2026-12-26.md) не заменяет #125 без подтверждения. Код 70,0%; установленная система и независимость не измерены.

**Отдельная проверенная разработка #126:** [PR](https://github.com/ser121/ksusha-jarvis-/pull/126), exact `52c2b70a74d21e39d03eabeeca2d18c73a5b125c`, [CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51854229982) + [Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51854229994) SUCCESS: 508+199=707, ещё 9 отдельных worker tests, 88 exact image files и 35 public runtime assets; Compose quiet syntax validation successful on runner, no deployment. [Следующая отдельная работа](CHECKPOINT_2026-12-26_0110.md) — не установка и не замена #125.

**Историческая контрольная точка 19:36 МСК:** [#120](https://github.com/ser121/ksusha-jarvis-/pull/120), exact `2f26fa5e9bcc95bb61653271b2659d95901c8a06`, [CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51814784218) и [Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51814784187) SUCCESS: 486 Python + 187 JavaScript = 673, плюс 9 повторных worker lifecycle checks, 33 exact assets. [Артефакт](https://github.com/ser121/ksusha-jarvis-/actions/runs/51814784187/artifacts/17860096865), format14. [Контрольная точка](CHECKPOINT_2026-12-25_1936.md). Код 70,0%; установка и независимость не измерены.

Исторический подтверждённый exact Docker — [PR #63](https://github.com/ser121/ksusha-jarvis-/pull/63),
f3d86e851adaea71054ef9228ffe24ba2b7cf0b2,
[CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51801114557) +
[Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51801114462):
318 Python +116 JS = 434, 20 exact assets, MEMORY v4 и AGENT v0/v2/v3,
recreate, independent restored boot и exact fingerprints/digests.
[Artifact](https://github.com/ser121/ksusha-jarvis-/actions/runs/51801114462/artifacts/17855135548)
verified same-run archive reload/checksums; not deployment.
[PR #60](https://github.com/ser121/ksusha-jarvis-/pull/60)
ad1a1d092fd55bfb3053556146b50daf63a39628,
[CI success 423](https://github.com/ser121/ksusha-jarvis-/actions/runs/51795100448):
owner-only HTTP controls. [PR #61](https://github.com/ser121/ksusha-jarvis-/pull/61)
9a672e5d74607cd2e079e8c1b1f7b764823c75f8,
[CI success 424](https://github.com/ser121/ksusha-jarvis-/actions/runs/51795562626):
исправлен native timer записи в Chromium; фактический synthetic browser smoke
3 размеров. [PR #62](https://github.com/ser121/ksusha-jarvis-/pull/62), dcee7a9d8ccba99de90d007d6481877d267edf7e,
[CI 432](https://github.com/ser121/ksusha-jarvis-/actions/runs/51798910676), 20 assets — [PWA controls](AGENT_CONTROLS_PWA.md).
Integrated #63 staged AGENT v0/v2/v3 Docker/recovery проверен;
последующий код отдельно. [Аудит модулей](MODULE_AUDIT_2026-12-25.md): 68,2% строгая оценка кода.
Установленная система и физический iPhone не измерены.

## Модули

| Модуль | Проверено в коде | Не проверено / следующий этап |
|---|---|---|
| CORE | Сменяемый OpenAI-compatible адаптер, loopback-модель, Yandex named modes (mock contract), лимиты и безопасные ошибки | Реальный провайдер и стоимость, долгий диалог |
| MEMORY | SQLite, owner-scoped атомарные подтверждения/версии/архив, bounded review, API и явный PWA-редактор активной памяти с CAS revision, реальные вложенные папки (backend v2, explicit staging only, backup/CAS и PWA-проводник с подтверждениями и category projection), staged v3 явные symmetric links API/CAS/archive/restore/backup и PWA bounded выбор/просмотр/подтверждение, staged v4 bounded attachments storage, synthetic restore, закрытый HTTP API и PWA вложений из editor; локальный FTS5/Unicode поиск, лимит параллельных HTTP-поисков и 256 KiB ranked-ответа, [bounded preview pages 96 KiB и точные server counts](MEMORY_PAGES.md), актуальность, проверенный импорт и переносимый снимок | Реальная пользовательская история, эксплуатационная проверка папок, реальный iPhone/3D-граф связей и вложений, семантический поиск, эксплуатационное восстановление |
| AGENT | Отдельная очередь, UTC, атомарный claim, ручной one-task worker и opt-in bounded scheduler, [локальные напоминания](AGENT_REMINDERS.md), переносимый backup, ручное разрешение interrupted, staged priority/pause/DAG с отдельным HTTP и PWA подтверждением | Постоянный планировщик, push/Siri уведомления, мониторинг worker и эксплуатационная проверка |
| TOOLS | Закрытый каталог read-only (время, число совпадений MEMORY, локальный reminder), валидация аргументов | Политика разрешений и дополнительные инструменты; внешние действия не разрешены |
| VOICE | Контракты STT/TTS, capability endpoint, локальная запись с явным действием, SpeechKit v1 TTS/STT mock/HTTP (строгий canonical PCM WAV), PWA локальный decode/PCM, actual Chromium synthetic mic capture/playback, явный STT-черновик и ручное TTS, выключен по умолчанию; speaker routing contract (synthetic only) | Реальное распознавание/озвучивание, выбранный провайдер, русский голос, speaker enrollment/model, Siri |
| INTERFACE | PWA-чаты, активная память и ранжированный POST-поиск без текста в URL, очередь, голосовая запись, явное PWA review предложений и активное редактирование с подтверждением, очистка личного состояния, отдельная scrollable область и 3 локальных графических режима | Проверка на iPhone, реальный тест редактирования на iPhone, интеграция реальной AVATAR-модели |
| AVATAR | Архитектура, формализованный профиль GLB/glTF и узкий offline GLB preflight, CSS 3D test cube с rotate/pinch/zoom, immersive PWA stage и actual speech/recording state, узкий встроенный WebGL GLB mannequin | Полный GLB/glTF validation/import/rig renderer, модель владельца, эмоции/движения/lipsync, iPhone |
| NEURAL VISUALIZATION | Bounded local view model, шесть узлов фактических типов, SVG/CSS интерактивная карта, rotate/zoom, ranked подсветка и подтверждённый save, list fallback; первый локальный WebGL 3D procedural mesh, bounded clusters/pulses, focus, fallback, переход области в реальные scoped папки и exact editor | 3D внутренних папок/файлы и отображение подтверждённых v3 связей, точность формы и iPhone |
| VIRTUAL ENVIRONMENT | Архитектура тёмной комнаты/scene descriptor, нейтральный CSS room toggle | Реальная сцена, renderer, переходы и iPhone |
| SECURITY | Single-owner auth, cookie/токен, серверный отзыв текущей сессии, no-store, запрет redirects | Реальный HTTPS и прокси, multi-user права |
| SERVER | Docker-сборка и loopback smoke, перезагрузка образа, SHA-256, независимый offline verifier и синтетическая репетиция backup/restore/rollback, закреплённые build inputs, SSH-probe OK | Точные сервисы VPS, backup всех данных, согласованная установка/откат |
| TESTS | Локальные Python и JS тесты, mock DOM, HTTP интеграция, Docker-кандидат | Реальное устройство, нагрузка, отказоустойчивость всех хранилищ |
| IDEAS | Архив концепций в общей дорожной карте | Не активная разработка до решения владельца |

Проект не считается полностью независимым от ChatGPT. Прототип VPS,
отмеченный владельцем ранее, не подтверждает, что эта ветка там
развёрнута. Ни один этап этого цикла не выполнял рабочие SSH-команды,
не менял права, не использовал реальные ключи/данные или платный AI API.

## Цепочка изменений

Исходный репозиторий: [ser121/ksusha-jarvis-](https://github.com/ser121/ksusha-jarvis-).
Начальные PR #1 (SQLite), #2 (PWA), #3 (сессии), #4 (интеграция) и #5
(переносимый MEMORY) остаются для ревью. Интеграционный кандидат #6
базируется на #4 и **включает** #5; #7–#12 наращивают его зависимыми
ветками. Дополнительные улучшения #13 и следующие продолжают цепочку. Не объединять все PR параллельно без проверки зависимостей.

| PR | Коммит | Результат |
|---|---|---|
| [#1 SQLite](https://github.com/ser121/ksusha-jarvis-/pull/1) | [4b3e4fd](https://github.com/ser121/ksusha-jarvis-/commit/4b3e4fd47a77a459bfbea6c57e84479f73ff6f75) | [58 Python](https://github.com/ser121/ksusha-jarvis-/actions/runs/50738196035) |
| [#2 PWA shell](https://github.com/ser121/ksusha-jarvis-/pull/2) | [27a2b84](https://github.com/ser121/ksusha-jarvis-/commit/27a2b84d698718bf6dbab8b7b0a82bdb9dc05559) | [58 Python](https://github.com/ser121/ksusha-jarvis-/actions/runs/50738956054) |
| [#3 Sessions](https://github.com/ser121/ksusha-jarvis-/pull/3) | [44e263d](https://github.com/ser121/ksusha-jarvis-/commit/44e263d36792908793aa56524b160647fd1367dc) | [66 Python](https://github.com/ser121/ksusha-jarvis-/actions/runs/50739329541) |
| [#4 Integration](https://github.com/ser121/ksusha-jarvis-/pull/4) | [03a2233](https://github.com/ser121/ksusha-jarvis-/commit/03a22336b5fb87b3048fbd188d3d1b8f1cb4bfda) | [70 Python](https://github.com/ser121/ksusha-jarvis-/actions/runs/50740424174) |
| [#5 MEMORY](https://github.com/ser121/ksusha-jarvis-/pull/5) | [992070f](https://github.com/ser121/ksusha-jarvis-/commit/992070f77360917139aa542e69d86360e0201ae3) | [67 Python](https://github.com/ser121/ksusha-jarvis-/actions/runs/51687038736) |
| [#6 RELEASE](https://github.com/ser121/ksusha-jarvis-/pull/6) | [5bef2b9](https://github.com/ser121/ksusha-jarvis-/commit/5bef2b9ddfaf007b42b2bd5656b9d867f4764bfd) | [79 Python, Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51696514977) |
| [#7 Audit](https://github.com/ser121/ksusha-jarvis-/pull/7) | [47c4c83](https://github.com/ser121/ksusha-jarvis-/commit/47c4c83f2eff8803791bc0da75dbefea1d13b192) | [87 Python, Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51697003227) |
| [#8 CORE/MEMORY](https://github.com/ser121/ksusha-jarvis-/pull/8) | [778cb9a](https://github.com/ser121/ksusha-jarvis-/commit/778cb9ae87627c3a60b58d6a31248c4951f3ff21) | [99 Python](https://github.com/ser121/ksusha-jarvis-/actions/runs/51697295068) |
| [#9 AGENT/TOOLS](https://github.com/ser121/ksusha-jarvis-/pull/9) | [5a1e2b9](https://github.com/ser121/ksusha-jarvis-/commit/5a1e2b982aa282c093e47a6ab95c71be68b12387) | [109 Python, Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51697608238) |
| [#10 VOICE](https://github.com/ser121/ksusha-jarvis-/pull/10) | [adbec8d](https://github.com/ser121/ksusha-jarvis-/commit/adbec8d8ba68a7f45943efa14916f0bef9f5e565) | [113 Python, 5 JS](https://github.com/ser121/ksusha-jarvis-/actions/runs/51697872562) |
| [#11 INTERFACE](https://github.com/ser121/ksusha-jarvis-/pull/11) | [f057ee1](https://github.com/ser121/ksusha-jarvis-/commit/f057ee179965cffc21e4a7b07d8216fea2ecf708) | [113 Python, 9 JS, Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51698378451) |
| [#12 TESTS](https://github.com/ser121/ksusha-jarvis-/pull/12) | [58e2390](https://github.com/ser121/ksusha-jarvis-/commit/58e2390901996122a401b154131369fb9a5ef257) | 121 Python, 9 JS; [CI #98](https://github.com/ser121/ksusha-jarvis-/actions/runs/51698653999) |
| [#13 Docs](https://github.com/ser121/ksusha-jarvis-/pull/13) | [ad3610b](https://github.com/ser121/ksusha-jarvis-/commit/ad3610ba637eed439cbf5ce6198a2f4778ee5128) | [122 Python, 9 JS, Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51699051053) |
| [#14 Security](https://github.com/ser121/ksusha-jarvis-/pull/14) | [5f49959](https://github.com/ser121/ksusha-jarvis-/commit/5f49959075b90befbb050318835f518c879fd8de) | [129 Python, 9 JS, Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51699429255) |
| [#15 AGENT recovery](https://github.com/ser121/ksusha-jarvis-/pull/15) | [40103b6](https://github.com/ser121/ksusha-jarvis-/commit/40103b6a556aa9e9b08567b6b134cebb5155778f) | [135 Python, 9 JS](https://github.com/ser121/ksusha-jarvis-/actions/runs/51699702186) |
| [#16 Build lock](https://github.com/ser121/ksusha-jarvis-/pull/16) | [d0267f2](https://github.com/ser121/ksusha-jarvis-/commit/d0267f2edeeace9ba10fba2e0b59228281387763) | [136 Python, 9 JS, Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51700004139) |
| [#17 Ranked MEMORY](https://github.com/ser121/ksusha-jarvis-/pull/17) | [347a1ed](https://github.com/ser121/ksusha-jarvis-/commit/347a1edf00cea23b1d34c45b83cef218f8aa345b) | 144 Python, 9 JS локально; GitHub CI: YAML-сбой до запуска jobs |
| [#18 PWA search](https://github.com/ser121/ksusha-jarvis-/pull/18) | [86d749a](https://github.com/ser121/ksusha-jarvis-/commit/86d749a2276d45fd9aeeebce5f063bfe9f3b2cc1) | 144 Python, 15 JS локально; GitHub CI: YAML-сбой до запуска jobs |
| [#19 AGENT interruption](https://github.com/ser121/ksusha-jarvis-/pull/19) | [dfa0d5d](https://github.com/ser121/ksusha-jarvis-/commit/dfa0d5d689fd7f9b696d54c561198afaebfef5a7) | 152 Python, 15 JS локально; GitHub CI: YAML-сбой до запуска jobs |
| [#20 Private POST search](https://github.com/ser121/ksusha-jarvis-/pull/20) | [737d488](https://github.com/ser121/ksusha-jarvis-/commit/737d4880b5b3dd8323f39bea0234a06ec277aa59) | 156 Python, 15 JS локально; GitHub CI: YAML-сбой до запуска jobs |
| [#21 Ranked load](https://github.com/ser121/ksusha-jarvis-/pull/21) | [e13cc28](https://github.com/ser121/ksusha-jarvis-/commit/e13cc286433ae77475a96714019908c81394929a) | 159 Python, 15 JS локально; GitHub CI: YAML-сбой до запуска jobs |
| [#22 Ranked byte budget](https://github.com/ser121/ksusha-jarvis-/pull/22) | [838f5eb](https://github.com/ser121/ksusha-jarvis-/commit/838f5eb59d3fb2dffe3f5de448b0cd2ec96966b0) | 163 Python, 16 JS локально; GitHub CI: YAML-сбой до запуска jobs |
| [#23 Suggestion ACL](https://github.com/ser121/ksusha-jarvis-/pull/23) | [eae73fa](https://github.com/ser121/ksusha-jarvis-/commit/eae73fa6ec5608e29d6d38631c5d129c1575ce0b) | 168 Python, 16 JS локально; GitHub CI: YAML-сбой до запуска jobs |
| [#24 PWA review](https://github.com/ser121/ksusha-jarvis-/pull/24) | [a5d0e6d](https://github.com/ser121/ksusha-jarvis-/commit/a5d0e6d598f2f305c4da28bda6330505b67e50b2) | 169 Python, 21 JS локально; GitHub CI: YAML-сбой до запуска jobs |
| [#25 MEMORY edit](https://github.com/ser121/ksusha-jarvis-/pull/25) | [fb99674](https://github.com/ser121/ksusha-jarvis-/commit/fb996746093807306fa84c1046c49723e4d5592d) | 178 Python, 21 JS локально; [YAML-сбой CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51730724735) |
| [#26 CI YAML](https://github.com/ser121/ksusha-jarvis-/pull/26) | [e6f7347](https://github.com/ser121/ksusha-jarvis-/commit/e6f7347ddf0407ddc9a560d99c380422b434264e) | [CI #122 success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51730947515), 179 Python, 21 JS |
| [#27 Integration](https://github.com/ser121/ksusha-jarvis-/pull/27) | [4bf5204](https://github.com/ser121/ksusha-jarvis-/commit/4bf52040be12dd69550ea4e35e65b7f7bd3cdc48) | [180 Python + 21 JS, Docker success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51731224911) |
| [#28 CORE Yandex](https://github.com/ser121/ksusha-jarvis-/pull/28) | [6cfa7bc](https://github.com/ser121/ksusha-jarvis-/commit/6cfa7bcc52e0a5fcec6d36b8fd903bd9e10dd037) | [CI #124 success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51731566713), 186 Python +21 JS |
| [#29 TTS](https://github.com/ser121/ksusha-jarvis-/pull/29) | [876e24b](https://github.com/ser121/ksusha-jarvis-/commit/876e24bbd3501914540a9412641235e290acff6d) | [CI #125 success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51734508171), 192 Python +21 JS |

Исторический проверенный контейнер: #27, commit [4bf5204](https://github.com/ser121/ksusha-jarvis-/commit/4bf52040be12dd69550ea4e35e65b7f7bd3cdc48), 180 Python + 21 JS;
[CI #123](https://github.com/ser121/ksusha-jarvis-/actions/runs/51731225215) и [Docker candidate #8](https://github.com/ser121/ksusha-jarvis-/actions/runs/51731224911) success. Обе фазы smoke и архив/reload SHA-256 прошли; артефакт 17827351137, SHA-256 ZIP 451f09e6e8dc51a138ad94c20a6eb9f5b447743c583fd8f43d0eb7604e4f3349.
Он не разрешён к установке и хранится ограниченный срок. Проверки разных
PR не суммируются; число тестов — покрытие всего соответствующего коммита.
Статус проверки последующего коммита нужно сверять отдельно. У #16–25
стандартный CI падал ещё до создания job: YAML plain scalar команды
с :all: перед пробелом. Это не результат Python/JS-тестов. Отдельная
ветка исправляет quoting и добавляет тест парсинга всех workflows.
Исправление #26 прошло [CI #122](https://github.com/ser121/ksusha-jarvis-/actions/runs/51730947515): 179 Python + 21 JS. Старые runs не менялись.

## Актуальный аудит

[Аудит 11 модулей](READINESS_AUDIT.md) разделяет готовность кода,
точной интеграционной сборки и установленной системы. Новый Docker
кандидат должен подтвердить свой head SHA; #53 не подтверждает
последующий v4 код; #57 подтверждает v4, но не новые AGENT v2/v3.

## Приоритеты дальнейшего безопасного развития

До разрешения на VPS остаются полезные независимые задачи: тесты сценариев сбоя, проверка воспроизводимости следующих сборок, отбор/поиск MEMORY и расширение
только безопасных инструментов. Не добавлять внешние полномочия.

После согласования разрешённой инвентаризации VPS подготовить отдельный
план установки с точным SHA, артефактом, резервированием всех реальных
хранилищ, HTTPS, контролем здоровья и откатом. Прямой SSH-probe этого
не даёт.

Детали: [MASTER_PLAN.md](MASTER_PLAN.md), [DEVELOPMENT_LOG.md](DEVELOPMENT_LOG.md),
[TESTING.md](TESTING.md), [RELEASE_AUTOMATION.md](RELEASE_AUTOMATION.md).

Отдельный список действий владельца: [Требуется участие Сергея](SERGEY_ACTIONS.md).

AGENT: staged v2/v3 priorities/pause/DAG and [strict owner HTTP](AGENT_CONTROL_HTTP.md)
кандидат с metadata-only, CAS и bounded candidate page; PWA и актуальный
Docker ещё отдельно. Последний проверенный Docker #57, последний
точный CI до этой ветки #59 (414 тестов).

После видео #59 воспроизведён и исправлен сбой native timer локальной
голосовой записи в Chromium; реальный synthetic browser smoke на трёх
мобильных размерах, запись/локальный preview/playback/cleanup, ноль
внешних запросов. Реальный voice provider и физический iPhone ещё
не проверены.

AGENT PWA: точное управление выбранной queued задачей, priority/pause,
bounded выбор предшественников с отдельной заменой и resume; actual
Chromium v0/v2/v3, 3 mobile sizes, explicit run-one gate. Exact Docker
новой ветки и физический iPhone не проведены.

CORE P0: generic remote требует отдельных consent/possible charges,
DB memory sharing — третий opt-in; no ambient proxy, bounded strict
chat и provider request/output, bounded owner context. Реальный
внешний провайдер не активирован; process-wide quotas/absolute deadline
и полная оптимизация контекста ещё требуют отдельных задач.

AGENT: [явно запускаемый local service](AGENT_LOCAL_SERVICE.md) в
существующей staged v3 очереди, single automatic-worker POSIX lock,
атомарный приватный heartbeat, отдельные counters, graceful stop
и restart eligible queued; interrupted running/failed не повторяются.
Синтетические реальные subprocess tests, не установлен/не запускался
на VPS. Owner-only status UI, bounded queue/report и OS delivery отдельно.


## Контрольная точка 25.12.2026 18:14 МСК
Объединённый [PR #66](https://github.com/ser121/ksusha-jarvis-/pull/66) — 451 CI/Docker тест.
[PR #70](https://github.com/ser121/ksusha-jarvis-/pull/70), exact 49db4db68c4b3e1b7f6366eeb9da6851af1a9fc6 — [CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51804163618) и [Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51804163749) 346 Python+117 JS=463; отдельно девять успешных проверок постоянного worker внутри изолированного non-root, network-none, readonly контейнера; format6, все прежние staging/restore ворота; [артефакт](https://github.com/ser121/ksusha-jarvis-/actions/runs/51804163749/artifacts/17856335103), no deployment_authorized.
[PR #67](https://github.com/ser121/ksusha-jarvis-/pull/67) — три раздельные шкалы, [READINESS_THREE_AXES.md](READINESS_THREE_AXES.md).
[PR #68](https://github.com/ser121/ksusha-jarvis-/pull/68) — CORE process-local quota: общая для remote providers 12 попыток/600 с, 2 одновременных; отказ 429/503, без повтора или переключения тарифа, не денежный лимит и не durable cap. [CI 457](https://github.com/ser121/ksusha-jarvis-/actions/runs/51803757819).
[PR #69](https://github.com/ser121/ksusha-jarvis-/pull/69) — owner-only heartbeat observation, bounded metadata queue, 11 фильтров, 20 строк, strict private read-only v3. [CI 463](https://github.com/ser121/ksusha-jarvis-/actions/runs/51803797424).
[PR #71](https://github.com/ser121/ksusha-jarvis-/pull/71) — мониторинг и очередь PWA, actual Chromium 3 размера, actual local start/SIGTERM worker 4 будущих queued задачи не изменились; [CI 470](https://github.com/ser121/ksusha-jarvis-/actions/runs/51804612821). Heartbeat — наблюдение, не доказательство остановки и не разрешение на recovery.
[PR #72](https://github.com/ser121/ksusha-jarvis-/pull/72) — terminal event feed, stable event keys, закрытые метаданные, [CI 476](https://github.com/ser121/ksusha-jarvis-/actions/runs/51804662552). [PR #73](https://github.com/ser121/ksusha-jarvis-/pull/73) — локальный прототип PCM activity/границ реплики, 30с, проверка consent + отдельный trusted speaker verdict, DRAFT_ONLY, не VAD/идентификация/реальная речь; [CI 484](https://github.com/ser121/ksusha-jarvis-/actions/runs/51804694769).
[PR #74](https://github.com/ser121/ksusha-jarvis-/pull/74) — детерминированный preview до 8 выбранных read-only шагов, DAG, canonical intent SHA256, [CI 491](https://github.com/ser121/ksusha-jarvis-/actions/runs/51805107626). Только черновик, не постановка задач. Durable plan intent ledger + explicit staged queue/backup нужны для атомарного idempotent enqueue.
[PR #75](https://github.com/ser121/ksusha-jarvis-/pull/75), exact 6600b6b66847029694ae1776c6940926e905a967 — локальная PWA панель событий, явное открытие и страницы (25 синтетических событий: 20+5), 3 Chromium размера и прежние controls, без OS push/прочтения/ack и приватных payload; [CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51805174504) **367 Python +131 JS=498**, 22 точных assets. Это проверенный код, не развертывание. Следующий integration candidate будет включать #71–75 и эти docs, точный Docker отдельно.

Последняя консервативная рубрика кода 68,2%, installed и independence не измерены; по 0/10 подтверждённых эксплуатационных ворот и десять неизвестных каждое, это не 0% реализованности. См. READINESS_THREE_AXES.


## 25.12.2026 18:36 МСК
[Контрольная точка #76–85](CHECKPOINT_2026-12-25_1836.md): фактические новые CI, изолированное staged v5 исполнение, UI preview, CORE budget и 3D прототипы. Последний verified Docker #80, новый format8 кандидат отдельно; готовность кода, установки и независимости не смешивать.


## 25.12.2026 18:47 МСК
[Контрольная точка #80–90 на 18:45](CHECKPOINT_2026-12-25_1845.md) — описание и отдельные evidence gates. После среза exact CI подтверждены [#88 559](https://github.com/ser121/ksusha-jarvis-/actions/runs/51808913745), [#89 565](https://github.com/ser121/ksusha-jarvis-/actions/runs/51809017025), [#90 569](https://github.com/ser121/ksusha-jarvis-/actions/runs/51809080208). #88 default-off owner HTTP staged-v5, observe/confirmed раздельная активация/разовый run-one exact digest; #89 auth-first bounded VOICE, 15/30s read deadlines, shared cancellation-safe admission; #90 явный локальный анализ амплитуды завершённой synthetic recording (не speaker identity, STT или непрерывный диалог), 27 assets. [#91](https://github.com/ser121/ksusha-jarvis-/pull/91) новый format9 Docker кандидат, added isolated v5 owner HTTP smoke, [CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51809380464) и [Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51809380422) выполняются. [#92](https://github.com/ser121/ksusha-jarvis-/pull/92) — явные owner runtime UI controls, отдельно status/activation/run-one, подтверждение и защита stale state; actual Chromium на 3 размерах с отдельными synthetic staged copies; локально JS155, CI pending. Не auto-run, не автоматический planner, не VPS.

В рубрике A принято обоснованное +10 за второе направление VIRTUAL: нейтральная actual WebGL room toggle с проверенными ресурсными lifecycle тестами #87, отдельный критерий финальной комнаты всё ещё 0. **760/1100 = 69,1% кода**, VIRTUAL 50%, другие модули без повышения. B/C не измерены (0/10 known, 10 unknown каждого); последняя проверенная вспомогательная интеграция #86 4/5=80%, не переносить до exact нового Docker. Ни VPS, ни main, ни реальные данные/права/расходы не менялись. Следующий приоритет: подтвердить #91 Docker/#92 CI, staged runtime metadata reports/notifications, приватное добровольное speaker enrollment и реальные e2e лишь с согласованием. [Требуется участие Сергея](SERGEY_ACTIONS.md).

## 25.12.2026 18:51–18:53 МСК
[PR #91 exact acc95ca212319c8b4dbbea8f812208039b9e188e](https://github.com/ser121/ksusha-jarvis-/pull/91): [CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51809380464) и [Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51809380422) SUCCESS, 421 Python+150 JS=571, отдельно 9 worker tests, format9 isolated staged owner HTTP smoke. [Artifact 17856879215](https://github.com/ser121/ksusha-jarvis-/actions/runs/51809380422/artifacts/17856879215), same-run verifier/reload; не deployment. [#92 CI 576](https://github.com/ser121/ksusha-jarvis-/actions/runs/51809528663) подтверждает owner staged controls; [#93 CI 576](https://github.com/ser121/ksusha-jarvis-/actions/runs/51809635112) документация и рубрика. #94 synthetic speaker consent lifecycle, #95 explicit private-safe terminal report, #96 verified scoped record links, exact CI отслеживается отдельно. [Аудит зависимостей OSV](DEPENDENCY_ADVISORY_AUDIT_2026-12-25.md): 19 exact public PyPI versions, 0 returned advisory records на момент запроса, не полный security audit. Code A 69,1%, B/C не измерены, вспомогательная интеграция #91 4/5. Рабочая система не изменялась.

## 25.12.2026 19:00 МСК
Последняя фактически проверенная интеграция [#97](https://github.com/ser121/ksusha-jarvis-/pull/97), exact `9f659bd725b4fcb79cd3b4088f021d4d255dab31`, [CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51810232466) и [Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51810232469) SUCCESS 433 Python+159 JS=592 и 9 worker tests отдельно; [artifact17858113710](https://github.com/ser121/ksusha-jarvis-/actions/runs/51810232469/artifacts/17858113710), format10 owner terminal report/no replay. [#98 CI 595](https://github.com/ser121/ksusha-jarvis-/actions/runs/51810523876): явный мобильный terminal report, resolved interruption не выдаётся за tool completion. [#99 CI 603](https://github.com/ser121/ksusha-jarvis-/actions/runs/51810580067): owner CORE metadata/attempts, не денежная квота или подключение. [#100 CI 610](https://github.com/ser121/ksusha-jarvis-/actions/runs/51810663422): canonical reviewed plan artifact/CLI, independent digest, действительное синтетическое скачивание в трёх мобильных Chromium и отказ устаревшего действия. [#101](https://github.com/ser121/ksusha-jarvis-/pull/101): manual CORE UI, Chromium 6 synthetic cases default/exhausted +503 and logout; CI ждём. Новый format11 Docker отдельно. A 69,1%, B/C не измерены, вспомогательная интеграция #97 4/5. Реальная модель, русский голос, speaker verification, физический iPhone, production staging/backup/rollout и независимое e2e остаются отдельно согласуемыми воротами. Не main, не VPS, не расходы.

## 25.12.2026 19:06–19:08 МСК
[PR #102 exact d5620d7da019fb06bd7017b5e9a930384da4c683](https://github.com/ser121/ksusha-jarvis-/pull/102): [CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51811236623) и [Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51811236584) SUCCESS 450 Python+167 JS=617, 9 worker tests отдельно; [artifact17858582005](https://github.com/ser121/ksusha-jarvis-/actions/runs/51811236584/artifacts/17858582005), format11 isolated CORE owner HTTP и reviewed artifact CLI gates. [#101 CI 613](https://github.com/ser121/ksusha-jarvis-/actions/runs/51811052026) действующий manual CORE UI. [#103 CI 622](https://github.com/ser121/ksusha-jarvis-/actions/runs/51811552405) ограниченный offline metadata preview export-shaped synthetic conversations. #104 mobile keyboard/brand navigation fix, #105 finite local staged-v5 scheduler and real synthetic abort/restart/no replay, #106 private text-only draft after explicit independent digest review (no DB writes). Exact CI #104–106 отдельно. Latest A 69,1%, independent B/C не измерены; auxiliary integration #102 4/5. Реальный экспорт, физический iPhone, провайдер и VPS не проверялись. Следующий format12 кандидат отдельно.


## 25.12.2026 19:14 МСК
[Контрольная точка #102–109 на 19:12](CHECKPOINT_2026-12-25_1912.md). После среза [#107](https://github.com/ser121/ksusha-jarvis-/pull/107), exact `aebeaf8b0152f9af7eb04a041b51958019357125`: [CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51812154326) и [Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51812154243) SUCCESS 466 Python+168 JS=634 и 9 worker tests отдельно; [artifact17858926825](https://github.com/ser121/ksusha-jarvis-/actions/runs/51812154243/artifacts/17858926825), format12 actual synthetic reviewed chat draft и finite scheduler/stop/restart/no-replay. [#108 CI 637](https://github.com/ser121/ksusha-jarvis-/actions/runs/51812276155): create-only отдельная синтетическая v1 MEMORY SQLite copy, dedicated profile, default owner empty, no merge. [#109 CI 641](https://github.com/ser121/ksusha-jarvis-/actions/runs/51812342127): 470 Python+171 JS, 31 assets, actual neutral 22,032-byte GLB, 880 triangles, two joints / real weighted deformation and 2.4s bounded clip, Chromium 3 sizes. Это только synthetic skeletal prototype, не general importer, полноценная мимика/виземы/реалистичная внешность. #110 pure local text.stats без runtime grant; #111 optional explicit browser-reported local Russian TTS (только localService=true/ru, native headless Chromium no voice, injected synthetic readiness/play/stop; не доказательство реального русского звука). Exact CI #110–111 pending.

Принята точечная корректировка A +10 по AVATAR criterion4 0→½ за actual neutral skeleton/animation #109: AVATAR 50%, общий **770/1100 = 70,0% кода**; остальные оценки прежние. Финальная модель/полный rig/мимика/visemes и фактический iPhone не начислены, B/C по-прежнему не измерены (0/10 known, 10 unknown каждого), latest auxiliary integration #107 4/5. Рабочие данные, VPS/main, затраты и доступы не изменены. Следующий этап: format13 isolated synthetic MEMORY stage+backup/restore отдельно от реальной истории, optional local voice/TOOLS testing; внешняя модель, денежный лимит, реальный перенос и iPhone только с отдельным согласием. [Требуется участие Сергея](SERGEY_ACTIONS.md).

## 25.12.2026 19:21–19:28 МСК
[PR #113 exact 466f74671389b0ec3a7311e8d51d84cbcd9bc5b1](https://github.com/ser121/ksusha-jarvis-/pull/113): [CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51813103629) и [Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51813103625) SUCCESS 478 Python+176 JS=654 и 9 worker tests отдельно; [artifact17858124625](https://github.com/ser121/ksusha-jarvis-/actions/runs/51813103625/artifacts/17858124625), format13 actual synthetic chat stage/backup/restore и standalone offline text stats. Видеодемонстрация действующего exact #113 (48,65с, Chromium 390×844, синтетические данные, no provider/music) передана владельцу. [#114 CI 658](https://github.com/ser121/ksusha-jarvis-/actions/runs/51813797121): ручной local text stats в WORK, actual Chromium 3 sizes, no HTTP/persistence. [#115 CI 658](https://github.com/ser121/ksusha-jarvis-/actions/runs/51814001336) — обновлённый список отдельных согласований. #116 read-only offline provenance compare; #117 исправление воспроизведённого synthetic offline logout/resume, actual 3 sizes; #118 read-only union digest, без materialization из-за single-draft v1 provenance; #119 явный детерминированный русский reminder draft local/UTC и отдельное подтверждение, no auto creation. Exact CI #116–119 отдельно. Код 70%, B/C не измерены, latest auxiliary #113 4/5. Реальная история, iPhone, CORE provider, production data/VPS не затронуты.
