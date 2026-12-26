# K-01 — три независимые оценки готовности

Исходный контрольный отчёт принят Сергеем 25.12.2026 17:50 МСК; распоряжение 17:56 МСК.
Оцениваем точный commit, среду, дату, пройденные тесты и ссылки. Не переносим успех
тестовой сборки на установленный сервер. Статус «не измерено» не равен провалу
или нулевой готовности. Не начисляем баллы по планам или пустым заглушкам.

## A. Программный код (0–100)

11 равновесных модулей, в каждом 5 проверяемых критериев по 20 баллов.
1 — реализован и проверен; ½ — реализован частично, указать недостающее;
0 — отсутствует или только запланирован. Полные критерии и основания:
[READINESS_AUDIT.md](READINESS_AUDIT.md), [аудит модулей](MODULE_AUDIT_2026-12-25.md).
Совокупная оценка = сумма баллов / 1100 × 100. Повышаем оценку только после
проверки соответствующей возможности, а не количества коммитов/тестов.

| Модуль | Контрольная точка | Новое подтверждение / ограничение |
|---|---:|---|
| CORE | 80% | #64: явное разрешение внешнего провайдера/расходов/памяти, bounds, no proxy/redirects; нет реального провайдера и квот |
| MEMORY | 80% | v4 папки, связи, файлы и восстановление; нет полного импорта личной истории |
| AGENT | 80% | #65: opt-in постоянный локальный исполнитель, lock/heartbeat, SIGTERM/SIGKILL и queued-only restart; нет полноценного планировщика цепочек, UI мониторинга и доставки уведомлений |
| TOOLS | 60% | ограниченные локальные read-only возможности; нет полного рабочего каталога с разрешениями |
| VOICE | 70% | синтетические STT/TTS и Chromium record/play; нет реальной русской речи, overlap/speaker проверки на устройстве |
| INTERFACE | 80% | пять экранов, мобильные Chromium проверки; физический iPhone не проверен |
| SECURITY | 70% | #64 устраняет конкретную проблему consent; ещё нужны сквозные ресурсные квоты, HTTPS и live аудит |
| SERVER | 80% | интеграционный Docker #63, backup/restore; установка/мониторинг не проверены |
| AVATAR | 50% | #109 actual нейтральный two-joint GLB skin/animation; final rig, мимика, виземы и iPhone отсутствуют |
| NEURAL | 70% | 3D процедурная память, actual category/count navigation; нет полного визуального graph и iPhone замеров |
| VIRTUAL ENVIRONMENT | 50% | #87: нейтральная 3D WebGL room geometry/toggle проверена, финальная внешность, переходы и физический iPhone нет |

**770/1100 = 70,0%** — оценка кода на 19:14 МСК, +10 за частичную нейтральную skeletal animation #109, не финальный rig/выражения/виземы. Бывшие 750/1100 = 68,2% сохраняются в исторических checkpoints. Единственное +10 за полное выполнение нейтральной 3D room toggle на #87 (не финальный art, не физический iPhone); остальные незавершённые критерии оставлены без увеличения.

## B. Реально установленная работающая система

Критерии эксплуатации (каждый 10%): проверяются только на явно согласованной
целевой установке, с датой, версиями, результатом и владельцем разрешения.
Старые сведения о базовом VPS/SSH probe не подтверждают установленность
текущего кандидата. Для каждого gate допускается PASS, FAIL, NOT TESTED.
Процент = 100 × PASS/10 при завершённом аудите; во время частичного аудита
показывать число подтверждённых и неизвестных, не выдавать нижнюю границу
за фактическую готовность всей системы.

| Gate | Минимальная фактическая проверка | 17:50 |
|---|---|---|
| B1 | согласованная read-only инвентаризация установленного SHA/образов/конфигурации без секретов | NOT TESTED |
| B2 | утверждённые snapshot/restore, сохранение каждого используемого store, отдельная rehearsal копия | NOT TESTED |
| B3 | согласованная установка точного образа и health/restart/recreate | NOT TESTED |
| B4 | auth/revoke, TLS, least privilege, проверка доступа к private records | NOT TESTED |
| B5 | диалог с реальной выбранной моделью, бюджетный лимит и fallback | NOT TESTED |
| B6 | реальная память: создание, поиск, файлы, архив, восстановление | NOT TESTED |
| B7 | фоновый agent: очередь, безопасный инструмент, pause/resume, crash recovery, уведомление | NOT TESTED |
| B8 | iPhone Safari/PWA русская запись → ответ → звук, stop и speech consent | NOT TESTED |
| B9 | iPhone UI/3D: touch, доступность, экономичный режим, измеренный ресурсный бюджет | NOT TESTED |
| B10 | наблюдение, проверенный rollback и повторное восстановление при отказе | NOT TESTED |

**Установленная система: не измерена; 0/10 ворот нового кандидата подтверждено,
10 неизвестны.** Не означает, что старый VPS не функционирует. В рамках текущего
разрешения к нему не подключаемся и не меняем его.

## C. Степень независимости от ChatGPT

Это функциональная автономность собственного K-01, а не обещание копирования
личности или весов ChatGPT. Наличие кода, тестовые mock, использование другого
ИИ API и сам факт Docker-запуска не доказывают независимость. Альтернативный
провайдер допустим, если выбран владельцем и работоспособен без ChatGPT
в целевой среде; отдельно отмечать зависимость от этого провайдера и сети.
Проверять без доступа к ChatGPT, с synthetic data либо законно разрешёнными
владельцем данными; провайдер и сеть только с отдельным согласием.
10 равновесных end-to-end gates (по 10%), PASS/FAIL/NOT TESTED.

| Gate | Верифицируемый сценарий | Подготовка в коде | Независимый e2e |
|---|---|---|---|
| C1 | Запуск K-01 из собственной установки без сессии ChatGPT | Docker candidate | NOT TESTED |
| C2 | Содержательный русский диалог с реальной моделью без ChatGPT | interchangeable provider + fallback, mock | NOT TESTED |
| C3 | Сохранение личности/контекста при смене провайдера | configuration + memory context | NOT TESTED |
| C4 | Долговременная память после restart, поиск/редактирование | v4 synthetic verified | NOT TESTED |
| C5 | Перенос разрешённой истории/материалов и проверка полноты, приватности | staged migration, backup | NOT TESTED |
| C6 | Самостоятельная постановка безопасной задачи, выполнение и отчёт без ChatGPT | local runner/queue, не полный planner | NOT TESTED |
| C7 | Восстановление очереди после отказа, уведомление владельца без ChatGPT | #65 local subprocess recovery, уведомления частично | NOT TESTED |
| C8 | Русский голосовой цикл на устройстве, stop/overlap/consented speaker separation | mock/браузерный прототип | NOT TESTED |
| C9 | Разрешённый рабочий инструмент с подтверждением, журналом и результатом | local registry limited | NOT TESTED |
| C10 | Самостоятельное резервное копирование, восстановление и нормальное функционирование после потери связи с ChatGPT | isolated synthetic backup/restore | NOT TESTED |

**Степень независимости пока не измерена: 0/10 end-to-end gates подтверждено,
10 неизвестны.** Это честный статус проверки, не утверждение 0% реализованного
кода. Для частичной независимости можно указывать подтверждённые gates и
неизвестные; не подменять её A или B.

## Вспомогательный показатель интеграционной сборки (не B и не C)

#63 exact f3d86e851adaea71054ef9228ffe24ba2b7cf0b2 — 434 теста,
[CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51801114557) и
[Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51801114462),
4/5 gates = 80%. #65 exact fab54c77f64e41cb8956cb0221303bce38df791b —
[CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51801780860),
334 Python +117 JS=451, 20 assets. #66 отдельная интеграционная ветка с точно
тем же SHA и #63–65: [CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51803174802),
[Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51803174817)
завершены успешно 17:59 МСК: 451 тест, 20 exact runtime assets, MEMORY v1–4 и AGENT v0/v2/v3 staging/recreate/restore, сохранение исходных fingerprints, reload и offline verifier. [PR #66](https://github.com/ser121/ksusha-jarvis-/pull/66) — подробные хэши и [артефакт](https://github.com/ser121/ksusha-jarvis-/actions/runs/51803174817/artifacts/17855985254), 4/5=80% по вспомогательной шкале интеграции. Не является установкой или проверкой независимости.
Рабочие VPS/main не изменены.

## Последовательность и участие Сергея

Сначала объединённый Docker, статус/очередь/уведомления агента, safe planner,
контролируемый реальный провайдер и voice. Параллельно 3D/аватар в рамках
функциональных приоритетов. [Требуется участие Сергея](SERGEY_ACTIONS.md) —
раздельное согласование VPS/read-only инвентаризации, провайдера и лимита
расходов, теста на физическом iPhone, материалов финального GLB и переноса
личной истории. Никаких покупок, передачи секретов или приватных материалов,
расширения доступа, изменения VPS/main без отдельного разрешения.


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

Оценка A остаётся 750/1100=68,2%: частичные критерии AGENT/SECURITY/VOICE улучшены, но draft не enqueue, event feed не доставка, расходная квота не долговечная, voice не реальный цикл. Живые B/C не измерены, 10 unknown каждый, не выдавать 0 подтверждённых gates за 0% готовности. Вспомогательная интеграция latest verified #70 4/5=80%; #75 CI и HTTP проверены, новое Docker evidence отдельно.


## 25.12.2026 18:36 МСК
[Контрольная точка #76–85](CHECKPOINT_2026-12-25_1836.md): фактические новые CI, изолированное staged v5 исполнение, UI preview, CORE budget и 3D прототипы. Последний verified Docker #80, новый format8 кандидат отдельно; готовность кода, установки и независимости не смешивать.


## 25.12.2026 18:47 МСК
[Контрольная точка #80–90 на 18:45](CHECKPOINT_2026-12-25_1845.md) — описание и отдельные evidence gates. После среза exact CI подтверждены [#88 559](https://github.com/ser121/ksusha-jarvis-/actions/runs/51808913745), [#89 565](https://github.com/ser121/ksusha-jarvis-/actions/runs/51809017025), [#90 569](https://github.com/ser121/ksusha-jarvis-/actions/runs/51809080208). #88 default-off owner HTTP staged-v5, observe/confirmed раздельная активация/разовый run-one exact digest; #89 auth-first bounded VOICE, 15/30s read deadlines, shared cancellation-safe admission; #90 явный локальный анализ амплитуды завершённой synthetic recording (не speaker identity, STT или непрерывный диалог), 27 assets. [#91](https://github.com/ser121/ksusha-jarvis-/pull/91) новый format9 Docker кандидат, added isolated v5 owner HTTP smoke, [CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51809380464) и [Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51809380422) выполняются. [#92](https://github.com/ser121/ksusha-jarvis-/pull/92) — явные owner runtime UI controls, отдельно status/activation/run-one, подтверждение и защита stale state; actual Chromium на 3 размерах с отдельными synthetic staged copies; локально JS155, CI pending. Не auto-run, не автоматический planner, не VPS.

В рубрике A принято обоснованное +10 за второе направление VIRTUAL: нейтральная actual WebGL room toggle с проверенными ресурсными lifecycle тестами #87, отдельный критерий финальной комнаты всё ещё 0. **760/1100 = 69,1% кода**, VIRTUAL 50%, другие модули без повышения. B/C не измерены (0/10 known, 10 unknown каждого); последняя проверенная вспомогательная интеграция #86 4/5=80%, не переносить до exact нового Docker. Ни VPS, ни main, ни реальные данные/права/расходы не менялись. Следующий приоритет: подтвердить #91 Docker/#92 CI, staged runtime metadata reports/notifications, приватное добровольное speaker enrollment и реальные e2e лишь с согласованием. [Требуется участие Сергея](SERGEY_ACTIONS.md).


## 25.12.2026 19:14 МСК
[Контрольная точка #102–109 на 19:12](CHECKPOINT_2026-12-25_1912.md). После среза [#107](https://github.com/ser121/ksusha-jarvis-/pull/107), exact `aebeaf8b0152f9af7eb04a041b51958019357125`: [CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51812154326) и [Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51812154243) SUCCESS 466 Python+168 JS=634 и 9 worker tests отдельно; [artifact17858926825](https://github.com/ser121/ksusha-jarvis-/actions/runs/51812154243/artifacts/17858926825), format12 actual synthetic reviewed chat draft и finite scheduler/stop/restart/no-replay. [#108 CI 637](https://github.com/ser121/ksusha-jarvis-/actions/runs/51812276155): create-only отдельная синтетическая v1 MEMORY SQLite copy, dedicated profile, default owner empty, no merge. [#109 CI 641](https://github.com/ser121/ksusha-jarvis-/actions/runs/51812342127): 470 Python+171 JS, 31 assets, actual neutral 22,032-byte GLB, 880 triangles, two joints / real weighted deformation and 2.4s bounded clip, Chromium 3 sizes. Это только synthetic skeletal prototype, не general importer, полноценная мимика/виземы/реалистичная внешность. #110 pure local text.stats без runtime grant; #111 optional explicit browser-reported local Russian TTS (только localService=true/ru, native headless Chromium no voice, injected synthetic readiness/play/stop; не доказательство реального русского звука). Exact CI #110–111 pending.

Принята точечная корректировка A +10 по AVATAR criterion4 0→½ за actual neutral skeleton/animation #109: AVATAR 50%, общий **770/1100 = 70,0% кода**; остальные оценки прежние. Финальная модель/полный rig/мимика/visemes и фактический iPhone не начислены, B/C по-прежнему не измерены (0/10 known, 10 unknown каждого), latest auxiliary integration #107 4/5. Рабочие данные, VPS/main, затраты и доступы не изменены. Следующий этап: format13 isolated synthetic MEMORY stage+backup/restore отдельно от реальной истории, optional local voice/TOOLS testing; внешняя модель, денежный лимит, реальный перенос и iPhone только с отдельным согласием. [Требуется участие Сергея](SERGEY_ACTIONS.md).

## 19:36 МСК — обновление evidence

[Контрольная точка #120](CHECKPOINT_2026-12-25_1936.md), 673 CI/Docker +
9 worker tests, exact synthetic verification; auxiliary integration 4/5.
Критерии A 770/1100 = 70,0%, B/C не измерены; новые прототипы не доказывают
реальную доставку уведомлений, перенос истории или Face ID.

## 27.12.2026 01:29 МСК — актуальная контрольная точка

[Фактическое офлайн-испытание №131 на целевом VPS (отчёт владельца),
новые блокеры и три отдельные оценки](CHECKPOINT_2026-12-27_0129.md).
Изоляция, smoke до/после, synthetic backup/restore и остановка подтверждены
владельцем. Следующий приоритет — защищённый доступ iPhone и исправление
установочной обвязки; реальный CORE остаётся выключенным. Исторические
оценки/записи выше не являются текущим состоянием. Код 70%; B и C — частичный
аудит, 2/10 и 1/10 полностью подтверждённых ворот соответственно.
Рабочая система, main, №125 и резервная копия остаются неизменными.
