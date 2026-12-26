# CORE: заменяемый адаптер ИИ и контекст памяти

## Провайдер

`backend/providers.py` отделяет работу с моделью от HTTP API K-01.
Первый адаптер реализует OpenAI-compatible Chat Completions. Он принимает
`AI_BASE_URL`, `AI_MODEL`, `AI_API_KEY`; токен остаётся на сервере.

- Удалённые URL требуют HTTPS и **двух отдельных серверных разрешений**:
  `AI_OPENAI_ALLOW_REMOTE=true` — явное согласие на передачу текста чата
  внешнему провайдеру; `AI_OPENAI_ALLOW_PAYG=true` — отдельное согласие на
  возможные расходы. По умолчанию оба false; без любого из них
  `/health.ai_configured=false`, `/chat` не зовёт провайдера.
  Это операторские настройки, не разрешения от модели/клиента.
  При смене URL/модели сбросить флаги в false, заново проверить условия
  конфиденциальности и расходы; даже true не подтверждает доступность
  или тариф провайдера. `max_tokens` — ограничение запроса к сервису, не
  подтверждение его соблюдения или совокупного бюджета; глобальный
  rate-limit/биллинг и проверка условий провайдера остаются отдельными задачами.
  HTTP допустим только для буквального числового loopback-провайдера
  (например 127.0.0.1 или ::1, не hostname localhost); он освобождён от
  внешних флагов. Локальный адаптер не гарантирует, что настроенный оператором
  локальный сервис сам не передаёт данные дальше; использовать доверенный
  локальный inference. Никаких внешних оплат в этом инкременте.
- URL не должен содержать логин, пароль, query string или fragment.
- Redirect запрещён: персональный контекст и bearer token не могут
  автоматически перенаправляться на другой адрес.
- Прямой транспорт без ambient HTTP(S)_PROXY. Ограничены socket timeout
  (60 секунд, не доказанный абсолютный дедлайн удалённого сервиса),
  запрос до 64 KiB, `max_tokens=512`, `stream=false` и HTTP-ответ до 2 MiB, извлечённый текст — до 10000 символов/40 KiB UTF-8.
  Ошибки возвращаются без тела ответа провайдера и содержимого ключа.
  `/chat` сначала авторизует владельца, затем читает строгий UTF-8 JSON
  до 64 KiB фактических байт (не только Content-Length), deadline тела
  15 секунд, без compression/дубликатов/лишних полей. History до 20,
  текст каждого сообщения до 10000 символов, суммарно до 40 KiB UTF-8.
  PWA передаёт последние полные пары до 24 KiB JSON, чтобы оставить место
  серверному контексту; отправляемое новое сообщение не урезается.
  Действует no-store для успешных ответов и ошибок.
- Формат ответа проверяется до возвращения клиенту. Не выполняются
  автоматические повторные платные запросы.

Модель и адрес можно заменять без изменения маршрута чата. Поддержка
протокола не означает, что конкретный облачный сервис проверен или
доступен из России. Проверка реального Qwen/другого сервиса требует
согласованного выбора модели, ключа и расходов. Все новые тесты
используют временный loopback-сервер и синтетические данные.

## Отбор контекста MEMORY

`AI_OPENAI_FORWARD_MEMORY=true` — третье независимое разрешение на
передачу сохранённой памяти универсальному remote CORE; при false
строки контекста вообще не запрашиваются. Внешняя передача возможна
только при двух флагах выше. Этот флаг управляет отдельной DB-выборкой,
а не редактирует текст нового сообщения или явно передаваемые предыдущие
реплики; они сами могут уже содержать персональные сведения. Перед
включением remote consent нужно учитывать и это. Именованные Yandex modes сохраняют
существующий выбор режима/отдельный PAYG/memory opt-in; оба внешних
варианта после memory opt-in получают только лексически релевантные записи.
Для локального числового loopback прежний контекст включён.

`memory/context.py` подбирает до 40 актуальных записей уже авторизованного
профиля. Локальное ранжирование на ограниченной выборке до 256 активных
записей с суммарной проекцией до 16 KiB на строку (SQL guard перед
материализацией; метаданные/источники не читаются) учитывает совпадение
слов из запроса (включая кириллицу), важность и свежесть. Выборка
ограничена важностью/свежестью, не полным корпусом: старые записи
могут не попасть в неё; более широкий bounded ranked поиск и ограничение
стоимости сканирования SQLite — следующий этап. До передачи провайдеру общий
JSON-контекст ограничен предыдущим лимитом; устаревшие, архивные,
некорректные данные и дубликаты ключей исключаются.

Это детерминированный словарный отбор, не семантическая модель и не
векторный поиск. Отдельный API [ранжированного поиска](MEMORY_SEARCH.md)
использует локальный временный FTS5/Unicode fallback. Память остаётся справочными данными, а не инструкциями.
Извлечение не создаёт и не изменяет записи, не даёт разрешения
на вызовы инструментов. Любые будущие инструменты требуют отдельных
прав и проверки действий.

## Проверки

`tests/test_core_provider.py` проверяет контракт запроса/ответа через
loopback HTTP, запрет redirect, тайм-аут, размер и ошибки ответа,
валидность URL и реальный путь вызова `/chat` с синтетической памятью.
Дополнительно — generic remote consent (config/mock only), фактический
loopback без proxy, bounds и отдельное разрешение памяти.
`tests/test_core_chat_http.py` — actual owner auth-before-read, declared
и chunked oversize, malformed/duplicate/extra JSON, history/text limit,
timeout без обращения к модели, disabled remote health и no-store.
JS-тест PWA проверяет bounded JSON и целые недавние пары истории.
`tests/test_memory_context_selection.py` проверяет порядок релевантности
на русском языке, актуальность, дедупликацию и лимит.

Никакие внешние модельные API, платные операции или VPS не используются.


## Подготовленные российские режимы

[CORE_RUSSIA.md](CORE_RUSSIA.md): независимые Yandex PAYG/подписка,
фиксированные адреса, auth и project, no logging flag, запрос/выход
ограничены, сохранённая MEMORY отключена по умолчанию. Реальный аккаунт,
доступность и расходы не проверялись; конфигурация не активирована.

## Защита удалённого CORE от перегрузки

Общее для generic remote, Yandex PAYG и Yandex subscription ограничение
одного процесса, включая смену режима/новый экземпляр адаптера:
`AI_REMOTE_MAX_ATTEMPTS=12` (1–120), `AI_REMOTE_WINDOW_SECONDS=600`
(60–86400), `AI_REMOTE_MAX_CONCURRENCY=2` (1–4). Значения считываются
однократно из серверного окружения. Некорректная настройка закрывает
удалённый CORE (health false, HTTP 503), но не доверенный локальный loopback.
Лимиты не дают разрешения на передачу данных или оплату.

Скользящее окно по монотонным часам; попытка списывается из квоты перед
вызовом transport, даже при тайм-ауте, ошибке HTTP или неизвестном
результате провайдера. Слишком большой/невалидный запрос до transport и
отказ по занятости сами по себе не считаются попытками. Слот транспорта
занят до окончания обработки ответа/ошибки; при превышении ограничений
запрос отклоняется без ожидания, HTTP 429 с no-store. Нет автоматического
повтора или альтернативного облачного/платного fallback. Локальный
числовой loopback не расходует и не блокируется remote-квотой.

Это не финансовый лимит, не персистентная квота и не общий лимит нескольких
процессов: перезапуск сбрасывает счётчики; каждый дополнительный worker
имеет собственный лимит. Нельзя считать эту защиту месячным бюджетом или
использовать рестарт для обхода квоты. Реальный бюджет, durable/global
limits и счётчик фактических токенов/расходов требуют отдельной реализации
и проверки аккаунта. Socket timeout остаётся не абсолютным дедлайном:
медленная непрерывная передача может удерживать слот дольше установленного
тайм-аута. Пока это сознательный fail-closed отказ новых удалённых запросов,
не автоматическое освобождение слота с продолжающимся внешним вызовом.

`tests/test_core_remote_limits.py` проверяет окно, конкурентные вызовы,
ошибки, отдельные согласия и общий лимит всех удалённых режимов, а также
HTTP-ответы 429/503 на локальном тестовом API с mock transport. Реальных
внешних запросов нет.

## Защита полного HTTP-цикла чата

После проверки токена/сессии `POST /chat` резервирует один из двух
process-local slots **до чтения тела**. При отсутствии свободного
слота ответ 429 с no-store, без чтения тела самим маршрутом, без
постановки в очередь чата и без вызовов SQLite/модели. Это относится
и к числовому loopback, и к удалённым моделям. Ошибка валидации, тайм-аут
или отмена чтения освобождают ещё не переданный воркеру слот.
Успешное чтение переводит слот ограниченному отдельному executor:
до двух потоков, без накопления очереди сверх допущенных запросов.
Контекст MEMORY (существующая проекция 256 × 16 KiB), сбор prompt,
transport и обработка ответа выполняются внутри этого слота.
Редкий сбой создания worker после enqueue блокирует запуск такой
работы и дальнейший допуск (503 до рестарта), не оставляя переданный
prompt в ожидающем callback. Слот освобождается только после фактического завершения
`concurrent.futures.Future` или отмены до начала работы, а не при
отмене HTTP await. Отключение клиента не обещает отменить уже начатый
внешний вызов и не разрешает новый вызов вместо него до его выхода.

Отдельный лимит удалённых попыток по времени/конкурентности, флаги
передачи данных/оплаты, no retries, ограничения тела и вывода сохранены.
Это не защита от всех сетевых DDoS, не лимит запросов до авторизации,
не ограничение TCP/ASGI буферов и не общий лимит нескольких процессов.
Нет абсолютного дедлайна DNS/медленной передачи ответа, а стоимость
SQLite scan и первичного открытия/миграционной проверки памяти всё ещё
не ограничены жёстким CPU budget: застрявший поток сохраняет слот,
поэтому новые запросы могут получить 429 до завершения фактической
операции. Не считать этот gate финансовым лимитом.

Синтетические unit/loopback HTTP tests проверяют отказ при двух/одном
занятых слотах, auth-first, body timeout, ошибки и отмену до/после
передачи в поток, занятость на MEMORY и transport, последующее
восстановление. Реальных внешних моделей или расходов нет.

## Опциональный долговременный лимит попыток CORE

По умолчанию дополнительный ledger не активирован. После согласования
с владельцем можно отдельно подготовить **новый** файл SQLite в
существующем абсолютном каталоге с владельцем процесса и режимом 0700:
`python -m backend.core_budget --stage-new /private/new-budget.sqlite3
--daily-attempts 12`. Диапазон 1–120 попыток в календарный день UTC.
Команда не активирует модель, ничего не переносит, не перезаписывает
и не создаёт каталог, при сбое частичный файл оставляется для проверки.
Затем оператор отдельно указывает `AI_REMOTE_DURABLE_BUDGET_PATH`.
Никакого автоматического создания, сброса или миграции выбранного файла.
Отсутствующий, повреждённый или небезопасный путь/схема возвращает
health ai_configured=false и HTTP 503. Числовой loopback не использует ledger.

Файл 0600, regular file, без symlink/hardlink, вне репозитория и web-root,
в приватном каталоге, отдельный от MEMORY, legacy, AGENT, SESSION и их
SQLite sidecars/служебных файлов worker. SQLite DELETE journal,
строгая схема из единственной строки: UTC day, limit, count, last epoch.
Нет prompt, токенов, URL, ключей, названия модели или запросов. Перед
каждым внешним generic/Yandex PAYG/subscription транспортом атомарный
`BEGIN IMMEDIATE` + FULL synchronous commit увеличивает count;
неудавшаяся/потерянная попытка не возвращается. При превышении —
HTTP 429/no-store без внешнего запроса. Уже имеющийся process-local
gate применяется сначала и может консервативно учитывать отказ ledger.
Рестарт одного процесса не сбрасывает счётчик, несколько процессов
с одним и тем же защищённым файлом сериализуют резервацию. Обратный
ход часов относительно последней записи блокирует новый вызов;
при ошибке SQLite/блокировке/неожиданном журнале запрос не повторяется.
Горячий DELETE journal после аварии может потребовать отдельной ручной
проверки владельцем; автоматического обхода или новой базы нет.

Это число транспортных попыток, не число токенов, не денежная квота и
не месячный лимит. Неверный скачок UTC вперёд может преждевременно открыть
новый день. Подмена, копия, откат backup, смена пути/файла владельцем,
несколько независимых файлов или отключение optional ledger нарушают
единую квоту; процесс не защищает от действий привилегированного владельца.
Не использовать рестарт, новую базу или восстановление для обхода лимита.
Этот файл пока не входит в portable MEMORY/AGENT backup или Docker rollout.
Для реальной платной модели требуется отдельная согласованная денежная
квота в аккаунте провайдера и проверка работы выбранного экземпляра.
Никакой платной операции или внешнего запроса в этом инкременте.

### Обратная защита пути ledger

При заданном `AI_REMOTE_DURABLE_BUDGET_PATH` имя ledger и его SQLite
sidecars резервируются отдельно от остальных хранилищ даже если выбранный
файл отсутствует/повреждён и до первого chat/provider запроса. Обратная
metadata-only проверка сравнивает буквальные/канонические имена и inode
существующих файлов, включая symlink/hardlink, SQLite sidecars с обеих
сторон, а для AGENT — lock и heartbeat. Она не читает содержимое ledger,
не открывает SQLite и не создаёт/восстанавливает/reset-ит бюджет.

HTTP MEMORY проверяет configured DB, legacy JSON и уже закэшированный
store до использования; общая MemoryStore проверка также охраняет
инициализацию и каждое соединение. SESSION проверяется до создания
файла/каталога и каждого открытия (login, cookie auth, logout).
AGENT TaskStore проверяет до создания и каждого соединения; общий
`require_separate_store` проверяет queue/worker companions до
наблюдения, запуска и lock/status. Конфликт возвращает фиксированный
HTTP 503/no-store на защищённых runtime routes, без раскрытия пути;
CLI worker завершает работу без создания/выполнения. При отключённом
ledger проверка не обращается к файловой системе.

Это защита штатных runtime открытий и вызываемых ими store-классов,
не универсальный sandbox файловой системы. Отдельные offline
backup/restore/стейджинг команды с собственными прямыми файловыми
операциями ещё требуют комплексной проверки пути; выбранный ledger не
включать в эти операции. Предполагается доверенный локальный оператор
и отсутствие конкурентной подмены путей привилегированным владельцем.

## Owner-only наблюдение готовности CORE и счётчиков

`GET /core/readiness` — явный локальный read-only запрос существующего
владельца (token/session, no-store, без query parameters). Возвращает
известный режим/класс transport и локальный флаг конфигурации модели,
пять независимых server consent flags, process-local попытки/окно/слоты
и только selected/available/daily_limit/attempts_remaining/current UTC day
опционального durable ledger. Не возвращает пути, ключи, URL, модель,
текст/память, last epoch, профили, реальные расходы или данные аккаунта.
Флаги подтверждения тарифа, денежного потолка и связи с провайдером
всегда false: это наблюдение конфигурации, не проверка провайдера.

Отключённый ledger (пустой selection по умолчанию) не открывает файлы.
Явно выбранный ledger можно наблюдать до включения модели; применяются
те же private path/schema/size/alias guards, mode=ro/query_only, отдельный
nonblocking локальный slot; ошибки/конфликты дают фиксированный 503,
не открывают другой store и не создают/исправляют/восстанавливают
ledger. Current UTC day при смене дня вычисляется как проекция
доступных попыток, без UPDATE или reset строки; обратный ход часов
относительно last reservation — отказ. Process-local счётчик
наблюдается под mutex без pruning/consuming попытки. Параллельная
реальная резервация может изменить число после наблюдения — это
snapshot, не гарантия следующего вызова. Перед реальным запросом
провайдер повторно проверяет consent/лимиты обычным путём.

Никаких запросов к провайдеру/сетевого probe, reset, расходов,
изменения quota или разрешений. `/health` оставлен без изменений.
Число попыток не денежная квота и не разрешение на передачу данных.
Только synthetic tests, до реального теста нужен отдельный чек-лист
[CORE_RUSSIA.md](CORE_RUSSIA.md).

The standalone `scripts/core_readiness_release_smoke.py` accepts only
`--synthetic-only` and can be streamed to Python stdin in a nonroot,
read-only, network-none candidate container with a private temporary directory.
It checks actual owner-authenticated loopback HTTP, no-store, exact redacted
readiness fields, default no-file behavior, exhausted ledger observation,
configured alias refusal, and nonmutating UTC-day rollover. Server child
environments contain only synthetic settings; attempted urllib provider
transport terminates the child. No real provider credentials, connectivity,
account billing, or monetary ceiling are tested. The smoke neither reserves
attempts through HTTP nor resets a selected ledger; the exhausted fixtures
are staged explicitly in private temporary paths before observation.

## Portable non-private CORE style profile

The optional operator-owned `AI_PERSONA_PROFILE` configuration selects only
fixed non-private conversational style labels. It is independent of the model
adapter and uses the same deterministic system message for numeric loopback,
generic remote, Yandex subscription and Yandex PAYG modes, without changing
any provider, memory, voice, tool or billing permission. The default empty
value preserves the exact prior K-01 Russian prompt.

An explicitly reviewed example (not a secret or an owner's actual profile):

```dotenv
AI_PERSONA_PROFILE={"schema_version":1,"tone":"warm","detail":"brief","grammar":"feminine"}
```

Version 1 uses the exact JSON object fields `schema_version` (integer `1`),
`tone` (`natural`, `warm`, `formal`), `detail` (`balanced`, `brief`, `detailed`),
and `grammar` (`neutral`, `feminine`). The version and complete label set are
required; neutral/natural/balanced retain the baseline instructions verbatim.
Optional version 2 adds exactly one field, `expression` (`plain`,
`light_humor`, `direct`, `playful`). The fixed v2 presentation instruction
always includes neutral handling of work/serious requests and explicit
opt-out; it does not create emotions, attachment or permission. Versions 1
and the unset value are unchanged. See [HUMANIZATION](HUMANIZATION.md).
UTF-8 byte limit: 512. Duplicate keys, unknown fields, arbitrary prompt text,
paths, escaped invalid Unicode, invalid labels/version and malformed JSON are
refused. The profile does not contain personal names, account data, hidden
memory, voiceprints, free-text instructions or grants. No file or database is
read to load it, no profile text is returned by `/health` or `/core/readiness`,
and `/chat` does not expose a validation diagnostic. If a selected profile is
invalid, CORE config validation fails closed and a chat cannot call a provider;
to restore the exact default, explicitly unset the profile and restart only an
approved candidate. Local settings belong in the operator-controlled server
environment, not user chat or client requests.

This controls the **message sent to a selected provider**, not weights or
behavior guaranteed across models. A provider sees this non-private fixed
style prompt plus separately permitted current chat/history; memory forwarding
and cost consent remain independent. Actual linguistic quality, persona
continuity across real models and the user's accepted style remain separate
acceptance tests. No new provider, paid request or live environment is enabled
by a profile. No actual personal prompt or history is used in the regression.

Provider response JSON is byte-bounded and strict: duplicate keys, non-finite numbers (including exponent overflow), malformed UTF-8/escaped Unicode, and excessive nesting are rejected as a fixed 502 response with no provider body. Such a failure still consumes the already reserved remote attempt. It does not retry, enable another provider, or mark connectivity as verified.
