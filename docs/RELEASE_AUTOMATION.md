# K-01: безопасная автоматизация релиза

## Статус и границы

Ограниченный SSH-probe подтвердил доступность VPS: результат
`K01_PROBE_OK` проверен в [GitHub Actions](https://github.com/ser121/ksusha-jarvis-/actions/runs/51687753933). Это не доступ к оболочке, не разрешение
на развёртывание и не доказательство работоспособности всех сервисов VPS.
Пользователь `k01probe` и его ключ остаются только для существующей
ограниченной проверки. Не изменяем разрешения, ключи или сервер.

Следующий этап отделяет **сборку кандидата** от **развёртывания**:

1. Точный SHA выбранной интеграционной ветки; все включённые модули перечислены в [STATUS.md](STATUS.md).
2. Unit-тесты и проверка синтаксиса.
3. Сборка Docker-образа на одноразовом GitHub-hosted runner.
4. Локальная проверка /health, интерфейса /app/, аутентификации, закрытия
   приватных маршрутов, SQLite, очереди AGENT, выключенных возможностей VOICE, ranked POST, review/decision,
   revision CAS и точного JSON-текста, обоих read-only инструментов и
   сохранности синтетических записей и результатов при
   удалении и повторном создании контейнера с тем же тестовым томом.
5. Экспорт образа, проверка SHA-256 и повторная загрузка образа на runner.
6. Сохранение артефакта на 7 дней с точным коммитом, ID образа, платформой
   и результатами проверок. Этот артефакт **не разрешён к установке**.

`K-01 release candidate (no deployment)` не запускает SSH, не использует
секреты VPS, не публикует образ в registry и не содержит задания deploy.
GitHub Actions получает только `contents: read`, checkout не сохраняет
учётные данные. На PR из другого репозитория задание пропускается.
Сборка использует только файлы кода из заданного коммита: рабочая память,
конфигурация, ключи и данные пользователя не экспортируются.

Артефакт: `k01-image.tar.gz`, `SHA256SUMS`, `manifest.json`.
SHA-256 обнаруживает порчу файла; не является подписью подлинности.
Для рассмотрения установки сверяем доверенный workflow, коммит, ID и
платформу из манифеста. Базовый Docker-образ закреплён по digest кандидата #14; Python-зависимости
для Linux x86_64/Python 3.12 закреплены в requirements.lock.txt с SHA-256
официальных wheel. Это улучшает воспроизводимость входов, но не гарантирует
побайтовое равенство образов; использовать именно проверенный артефакт,
а не заново собирать его на рабочем сервере.

## Дальше: только после согласования владельца

Перед подготовкой плана установки необходимо отдельно согласовать
разрешённую **read-only** проверку текущего VPS (без изменения прав):
версию и архитектуру ОС, Docker/Compose, действующие сервисы, пути
данных, обратный прокси, доступное место и резервные копии. SSH-probe
не предоставляет этих сведений. Не использовать ключ probe для иных
команд.

На основании проверенных сведений подготовить конкретный план с:

- выбранным SHA коммита, ID и SHA-256 релизного артефакта;
- точным перечнем затрагиваемых сервисов и файлов;
- независимой защитой текущей памяти и истории, проверкой восстановления,
  отдельной сверкой необходимой миграции SQLite/legacy JSON;
- предварительной проверкой с тестовым томом и изолированным портом;
- HTTPS, серверными секретами и ограничением частоты входа;
- критериями здоровья и отката на прежний образ/конфигурацию, без
  удаления исходных данных.

Владелец должен отдельно подтвердить конкретное действие на VPS.
До такого подтверждения не создавать службу развёртывания, новый SSH-ключ,
sudo-правила, токен, выполнять миграцию, копировать образ на VPS, менять
Docker/Compose, DNS, порты, прокси или перезапускать рабочие сервисы.

См. [DEPLOYMENT.md](DEPLOYMENT.md) и [MEMORY_RECOVERY.md](MEMORY_RECOVERY.md).

Список незакрытых согласований владельца: [SERGEY_ACTIONS.md](SERGEY_ACTIONS.md).

## Независимая offline-проверка кандидата

`scripts/verify_candidate.py` (Linux/POSIX) читает только три фиксированных
файла в отдельном приватном каталоге. Требует независимо сверенные SHA
коммита, SHA-256 **внутреннего** tar.gz и manifest.json, точный image ID
и платформу linux/amd64. Не берите ожидаемые значения из проверяемого
архива или его SHA256SUMS. Сверьте успешный доверенный workflow, конкретный
run/attempt, checkout SHA и журнал проверки; новый builder записывает
отдельный JSON-отчёт с этими значениями до upload-artifact. Значение
SHA-256 внешнего ZIP GitHub отличается от SHA-256 tar.gz внутри.
Предыдущие кандидаты без независимо подтверждённых внутренних хешей
не считаются проверенными этим инструментом.

Пример синтаксиса (значения в переменных должны быть заранее сверены,
не загружать их автоматически из manifest.json):

```bash
python scripts/verify_candidate.py /safe/review/candidate-output \
  --commit "$EXPECTED_COMMIT" \
  --archive-sha256 "$EXPECTED_ARCHIVE_SHA" \
  --manifest-sha256 "$EXPECTED_MANIFEST_SHA" \
  --image-id "$EXPECTED_IMAGE_ID" --platform linux/amd64
```

Проверяются точные имена и состав каталога, strict JSON (нет повторных
ключей/NaN), версия, список checks и deployment_authorized:false,
без перехода по symlink, hardlink, FIFO и прочим специальным файлам.
Manifest ≤16 KiB, SHA256SUMS ≤1 KiB, tar.gz ≤1 GiB потоково без
распаковки. Файлы не изменяются; несовпадение или изменение при
проверке приводит к отказу. Проверка не подпись, не авторизация,
не анализ содержимого образа и не гарантия против последующего
изменения файлов. Хранить проверенные артефакты в защищённом
неизменяемом каталоге; повторить проверку непосредственно перед
согласованной установкой. Не выполнять docker load, SSH или копирование
на VPS до отдельного решения. CI self-check использует значения,
вычисленные в том же run, лишь для проверки согласованности формата.

## Синтетическая репетиция резервирования и отката

Команда запускается только с искусственными данными в созданном ею
временном каталоге /tmp: нет аргументов с путями, хостами, контейнерами,
секретами, сетью или командами запуска. Реальные backup/restore APIs
копируют fixture MEMORY (включая legacy) и AGENT, проверяют хеши, схему,
состояние очереди и восстанавливают только в новый staging. Отдельная
пустая session DB доказывает, что старый тестовый cookie не восстановлен.
Исходные файлы и валидный backup сверяются byte-for-byte; временные
fixture автоматически удаляются по завершении. Фазы переключения,
quiescence, health, traffic и rollback **моделируются**, не являются
реальной проверкой Docker/прокси/VPS.

```bash
python -m scripts.rehearse_release --scenario success
python -m scripts.rehearse_release --scenario post_switch_unhealthy
python -m scripts.rehearse_release --scenario rollback_unhealthy
```

Девять сценариев: success; corrupted candidate; insufficient disk
(модель, плюс реальная проверка места для маленького fixture); writers
active; incompatible schema; corrupt backup; staging unhealthy;
post-switch unhealthy с успешным откатом; rollback unhealthy с
закрытым traffic gate. Последний и другие blocked возвращают exit 1,
passed/rolled_back exit 0 с JSON, deployment_authorized всегда false.

Реальное окно обслуживания (пока только план для согласования):

1. Получить отдельно разрешённую read-only инвентаризацию. Сопоставить
   исторический VPS, рабочие пути, схемы, все volumes/сервисы, права,
   старый image ID, конфигурацию и места защищённых копий. Составить
   точный перечень файлов, включая историю старого приложения, если она
   не входит в MEMORY/AGENT. Оценить место старого и нового образов,
   backup+restore+staging с запасом; 16 MiB из репетиции не боевой порог.
2. Утвердить точные candidate SHA/ID/хеши и окно, без реальных внешних
   API вызовов. Заблокировать новые записи и остановить AGENT runner,
   дождаться завершения/ручной сверки in-flight. Нельзя считать
   отдельные SQLite online snapshots атомарным многобазовым снимком.
3. Сохранить старый образ, конфигурацию (с секретами только в защищённом
   локальном хранилище), оригинальные данные и проверенный backup.
   Восстановить в отдельный новый каталог, сверить копию и её схему.
   Не перезаписывать или удалять исходные файлы/старый образ.
4. Изолированно проверить staging без реального внешнего трафика,
   за пределами рабочего маршрута и volumes; проверить health, auth,
   чтение/поиск, queue, миграцию только на копии, отключённые VOICE/CORE.
5. Если утверждённые проверки прошли, только после отдельного
   разрешения владельца выбрать новый маршрут. Держать запись/worker
   закрытыми до повторной проверки реального маршрута. При отказе
   вернуть старый image/config/data route, проверить health, auth,
   целостность и только после успеха восстановить трафик. Если
   предыдущий маршрут тоже не здоров, не открывать трафик автоматически.
   Старую session allowlist не восстанавливать; согласованная ротация
   signing secret/повторный вход. Если после открытия уже появились
   новые записи, не откатывать старую БД слепо: потребуется отдельная
   сохранность/сверка изменений и согласование.
6. Зафиксировать результаты, время и перечень backup; не удалять
   исходные данные/копии автоматически. Срок и место хранения
   определяет владелец.

Выполнять реальный план пока нельзя: инвентаризация/backup/развёртывание
и откат требуют явного разрешения Сергея на конкретные действия.


## Кандидат с двумя схемами MEMORY (format_version 2)

Disposable GitHub-hosted Docker runner по-прежнему начинает с v1 и
проверяет exact static assets, auth, preview/ranked/edit, future local
reminder persistence, recreate; один explicit bounded runner tick
в контейнере подтверждает idle, поскольку напоминание ещё не due. Затем внутри **синтетического test
volume** отдельно создаётся новый v2 staging copy (v1 не заменяется).
V2 container create/recreate: actual hierarchy, CAS placement, owner
auth/logout, unchanged full original record/revision. В том же
временном тестовом volume проверяется memory.recovery v2 + AGENT
backup/restore into new directories. Они не входят в опубликованный
артефакт: только image archive, manifest, SHA256SUMS.
Manifest format 2 фиксирует дополнительные checks; verifier знает
точный legacy format 1 check set, поэтому предыдущие артефакты можно
проверить по прежним independent SHA. Никаких SSH/VPS или registry
push, ни реальных данных/секретов. Не считать candidate разрешением
на развёртывание или автоматическую live migration.


## Кандидат с тремя схемами MEMORY (format_version 3)

На disposable GitHub-hosted Docker runner после всех v1/v2 проверок и v2
backup/restore создаётся отдельная новая **синтетическая** v3 staging copy.
Сверяются SHA-256 исходных v1/v2 файлов и непустых WAL/journal до/после
миграций и после v3 smoke/recovery. Пустой WAL может появиться при read-only
SQLite access, это не изменение хранимых данных; SHM не включается в hash.
Никакой in-place migration и никаких реальных данных.

V1/v2 проверяют private link capabilities disabled/503; v3 повторно
проверяет 18 точных runtime assets, прежние папки/категории/placement
и оригинальную редакцию. Пара существующих синтетических записей:
auth, explicit confirm, self/duplicate/unknown endpoint rejection,
canonical pair, CAS/stale archive & restore, статус, exact scoped previews
и симметричная навигация. Дополнительная синтетическая связанная запись
оставляет вторую пару архивной. Проверяются точные active/archived
link IDs, timestamps, revisions, counterpart title/type, оригинальная
запись/placement, состояние AGENT и future reminder. SHA-256 digest
синтетического fixture обязан совпасть before/after container recreate
и при запуске отдельного контейнера из **новой восстановленной** v3+AGENT
копии; отдельная новая session database, без повторного запуска задач.
Данные и snapshots остаются только в disposable volume, не в артефакте.
Manifest format 3 добавляет links_v3_staging_persistence,
links_v3_backup_restore_boot, staging_source_fingerprints; verifier
принимает только точные наборы для форматов 1, 2 и 3. Новый кандидат
не является разрешением на deploy. Реальная проверка Docker фиксируется
в PR после фактического завершения exact head runner.

## Кандидат с четырьмя схемами MEMORY (format_version 4)

После прежних проверок v1/v2/v3 и независимого v3 recovery boot создаётся
новая синтетическая v4 staging copy из исходной v3. До/после проверяются
SHA-256 исходных v1/v2/v3 и непустых WAL/journal. На версиях 1–3 capability
вложений явно выключен, list/upload/download отвечают 503 без миграции.
На v4 сверяются 19 точных runtime assets, прежние папки, связи, записи,
AGENT и reminders (тот же v3 fixture digest).

На v4 только тестовые UTF-8 TXT и сгенерированный PNG 1×1: auth,
explicit confirm, неверный digest, неизвестная запись, duplicate и stale
CAS отклоняются. Metadata page ограничена и не содержит BLOB. Текст
проверяется по точным байтам и заголовкам загрузки, active revision 2;
PNG остаётся archived revision 1. После пересоздания контейнера и запуска
независимой восстановленной v4+AGENT копии проверяется тот же fixture
digest (метаданные, активные байты, прежняя память/AGENT). Затем только
на **восстановленной синтетической копии** явный CAS restore архивной PNG
и сравнение точных байтов. В исходной v4 архив не меняется. Локальные HTTP
тесты дополняют это изоляцией другого владельца и ограничениями размера.

Manifest format 4 добавляет четыре точных attachment checks. Строгий
offline verifier сохраняет поддержку форматов 1–3. Проверка не означает
разрешения на установку, сканирования вредоносного содержимого, проверки
iPhone Safari или реальных файлов. Кандидат и exact GitHub Docker result
фиксируются отдельно, рабочий сервер не затрагивается.

## Кандидат AGENT v0/v2/v3 + MEMORY v4 (artifact manifest format 5)

После предыдущих MEMORY v1–v4 smoke, в том же одноразовом volume:
legacy AGENT v0 capabilities и отказ control/dependencies без записи;
explicit staging v2 copy, priority/pause CAS, dependency unavailable,
recreate, memory v4+AGENT v2 bundle format 3 и boot отдельного restore
со свежим session DB; из оригинального v2 explicit staging v3.
Синтетический interrupted fixture — только claim, ни одного реального
worker/tool; owner HTTP exact claim и explicit worker-stopped confirmation
для failed, без повторного запуска. Две due задачи, separate pause,
dependency CAS/cycle refusal, explicit resume и run-one в правильном
порядке, blocked failed/cancelled отдельно и вместе. Exact queue metadata
и digest до/после recreate и при независимом MEMORY v4+AGENT v3
bundle format 4 boot. Fingerprints оригиналов v0/v2/v3 и MEMORY v4
не меняются. Для сравнения MEMORY при меняющемся AGENT выделен отдельный
read-only memory-only digest; исторический v3/v4 digest с legacy AGENT
не ослаблен. Health ждать до login; мутации не повторять.

Artifact manifest format 5 имеет семь дополнительных точных checks,
верификатор принимает старые форматы 1–4 с их собственными checksets.
Это иной manifest, чем MEMORY bundle format 4. Docker candidate/checksum
не разрешает deploy. Результат exact CI фиксировать отдельно, без
реального VPS/данных/прав/платежей.

## Artifact manifest format 6: отдельная изолированная проверка worker

В дополнение ко всем воротам format 1–5 `prepare_candidate.sh` запускает
поставленный K-01 image как отдельный одноразовый контейнер с UID 10001,
без сети, volume, production env, root write, capabilities; ограничены
PID, RAM и единственный tmpfs. Из точного Git checkout передаётся только
синтетический `tests/test_agent_local_service.py`. Требуются 9 выполненных
успешных тестов и ноль пропущенных, иначе архив не выпускается.
Настоящие subprocess внутри образа проверяют opt-in `--serve`, отказ
дублирующего автоматического запуска, SIGTERM, SIGKILL и restart только
queued, не перезапуск running/failed; сохраняются приватный статус и
lock, проверяются alias/refusal. Production worker не устанавливается,
не auto-start, VPS/реальные данные не подключаются. Новый точный check:
`agent_local_service_isolated_container_lifecycle`. Верификатор принимает
исторические format 1–5 только с историческими наборами, format 6 только
с полным новым набором. Степень реальной эксплуатации и независимости
остаются не измерены до отдельной разрешённой проверки.

## Artifact manifest format 7 — offline v4 ledger gate (not runtime activation)

После всех format6 ворот отдельный disposable non-root `--network none`
контейнер с read-only root, no caps, private tempfs, без volumes/production
settings запускает committed `scripts/agent_plan_ledger_release_smoke.py`
только с `--synthetic-only`. Actual shipped CLI создаёт синтетические
v0→v2→v3→v4 копии, проверяет preview/отказ без exact confirmation,
атомарное staged enqueue двух paused tasks, identical retry без изменения
файла, конфликт изменённого intent, exact dependency/metadata, отказ
обычного TaskStore, private aggregate backup bundle format5, отдельное
восстановление и повтор идентичного enqueue; исходные fingerprints не
изменяются. Ни одна новая задача не выполняется, v4 runtime/API/worker
остаются выключены. Новый check `agent_v4_offline_plan_ledger_staging_and_restore`
обязателен до выпуска artifact format7; прежние artifact formats1–6
принимаются только с их точными историческими списками. Это не live
deployment и не разрешение на него.

## Artifact manifest format 8 — isolated v5 local runtime and CORE budget

Сохраняя все format1–7 gates, расширенная `agent_plan_ledger_release_smoke.py`
на отдельной non-root network-none read-only tempfs копии проверяет explicit
v4→v5, отсутствие выполнения до подтверждённой активации и отдельного run,
реальное выполнение только `clock.now` и `memory.search_count` по отдельной
синтетической memory snapshot с fixed-owner/literal query, predecessor gate,
исходные immutable paused intent rows, отсутствие повторного выполнения terminal
state, bundle format6 с отдельным actual execution count, restore и повторный
run без дубликатов, unchanged fingerprints. Не обычный API или worker, нет
постоянной службы. Новый gate `agent_v5_staged_runtime_activation_execution_restore`.
Второй отдельный network-none non-root readonly контейнер проверяет `core_budget_release_smoke.py`:
отказ отсутствующей выбранной базы, explicit create-only, max3 attempts/day,
конкурирующие процессы без превышения, перезапуск сохраняет исчерпание,
hardlink refusal, не создаются другие stores. Только счётчик попыток, без
провайдера или расходов; не денежный cap. Новый gate
`core_durable_attempt_budget_across_processes`. Artifact formats1–7 остаются
строго привязаны к прежним checksets. Не разрешение на реальный deployment,
автоматический запуск плана, external provider или изменение VPS.

## Artifact manifest format 9 — изолированный HTTP staged AGENT v5

Сохраняются все format1–8 gates. Дополнительно отдельный disposable контейнер
с UID 10001, `--network none` (только собственный loopback), read-only root,
единственным ограниченным tmpfs, без host ports, volumes и production settings
запускает из точного Git checkout `scripts/agent_plan_runtime_api_release_smoke.py`
только с `--synthetic-only`. Скрипт создаёт только временные синтетические копии,
проверяет owner cookie/auth и no-store, default-off без создания базы, observe
без изменений, отдельно подтверждённую активацию по exact digest и run-one,
реальное выполнение clock и count из отдельно проверенной offline memory copy,
отказ отсутствующей копии до claim, будущий due gate и отсутствие повторов после
перезапуска. Проверяются исходные fingerprints и отсутствие частных payload.
Обязательный новый check `agent_v5_staged_owner_http_isolated_confirmed_run_one`.
Верификатор строгих checksets поддерживает все девять исторических форматов;
format 8 нельзя принять за format 9 или наоборот. Гейт не разрешает создание
или активацию рабочего хранилища, постоянную службу или deployment.

## Artifact manifest format 10 — отдельный stable terminal report AGENT

Все format1–9 gates сохранены. Расширенный `agent_plan_runtime_api_release_smoke.py`
в том же изолированном non-root network-none/read-only tempfs проверяет явный
owner POST report: нет событий у unactivated или queued работ, exact digest и
owner/no-store, только fixed metadata завершённых clock/count, stable event IDs
и terminal ordering; неизменные fingerprints после отчёта, повторная выборка
после перезапуска полностью идентична, будущая queued запись не включена.
Новый check `agent_v5_staged_owner_terminal_report_stable_no_replay`.
Unit/loopback suite отдельно подтверждает failure и явно resolved interruption
(не завершённый tool attempt), format6 restore и scope. Исторический format9
принимается только с его прежним checkset. Это не automatic notification,
OS push, действующая служба или разрешение на deployment.

## Artifact manifest format 11 — owner CORE readiness + reviewed plan artifact

Все format1–10 exact gates сохранены. Два новых отдельных одноразовых
контейнера UID10001, network-none, read-only root, private limited tmpfs,
без host ports, volumes, provider/production settings и capabilities.
Оба stdin smoke требуют `--synthetic-only` и не принимают пользовательские
пути. `core_readiness_release_smoke.py` запускает локальный owner HTTP API:
проверяет auth/no-store, default-off без файлов, выбранный synthetic ledger
исчерпан, раздельные consent flags, отсутствие сетевого provider transport,
отказ алиаса в generic503 без приватных деталей, UTC next-day projection
без изменения fingerprint. Новый check `core_owner_readiness_read_only_default_off_rollover`.
`agent_plan_artifact_release_smoke.py` выполняет фактический CLI subprocess
export→verify→unpack точного синтетического canonical ASCII артефакта
с Unicode, независимым digest/байтовым fixture, отрицательными проверками
изменения/пересчитанного digest/лишних аргументов/пути/размера, фиксированными
ошибками без echo, неизменным sentinel и отсутствием очереди. Новый check
`agent_reviewed_plan_artifact_stdin_exact_digest_no_queue`.
Верификатор поддерживает точные исторические наборы 1–10 и новый 11;
format 10 и 11 не взаимозаменяемы. Рублёвого лимита, реального AI-провайдера,
создания плана в рабочем хранилище, автозапуска, deployment, iPhone или
доставки OS notifications эти гейты не подтверждают.

## Artifact manifest format 12 — offline chat export rehearsal and finite local scheduler

Все format1–11 exact gates сохранены. Два новых отдельных одноразовых
контейнера UID10001, network-none, read-only root, private limited tmpfs,
без host ports, volumes, provider/production settings и capabilities.
Оба stdin smoke требуют `--synthetic-only` и не принимают реальную историю
или рабочие хранилища. `chat_export_release_smoke.py` проверяет фактические
локальные CLI preview/inventory/selection, отдельный metadata review,
независимо вычисленный input/selection digest, подтверждённый synthetic
текстовый черновик с canonical bytes и provenance UUIDs, исключение
hidden/system/tool, отказ tamper/unsupported/duplicate без частичного
stdout, отсутствие изменений файлов/SQLite/сетевых вызовов.
Новый check `memory_chat_export_metadata_and_reviewed_private_draft_synthetic`.
`agent_plan_scheduler_release_smoke.py` проверяет фактический конечный
локальный планировщик только ранее явно активированного синтетического
staged v5 exact плана с отдельным подтверждением, существующие local tools
и безопасное отсутствие повторов; новый check
`agent_v5_finite_local_scheduler_isolated_no_replay`.
Верификатор поддерживает точные исторические наборы 1–11 и новый 12;
format 11 и 12 не взаимозаменяемы. Реальный импорт истории, рабочее
хранилище, permanent background service, внешние поставщики и production
rollout не активируются и не подтверждаются этими тестами.

## Artifact manifest format 13 — isolated chat stage/backup/restore and standalone tool

Сохраняются все format1–12 exact gates. Два новых отдельных одноразовых
контейнера UID10001, network-none, read-only root, private limited tmpfs,
без host ports, volumes, provider/production settings и capabilities.
Оба stdin smoke требуют `--synthetic-only`. `chat_export_stage_release_smoke.py`
проверяет synthetic export→explicit reviewed draft→preflight→create-only
standalone v1 staging, default owner пустой, только dedicated profile и
точные source IDs, отказ configured paths/overwrite/tamper/fault без частичного
файла, фактическое memory-only backup/verify/restore и unchanged source/backup
fingerprints. Не merge/activation или реальные данные. Новый check
`memory_chat_export_create_only_stage_backup_restore_synthetic`.
`text_stats_release_smoke.py` фактический CLI на синтетическом кириллическом
Unicode/emoji/combining fixture, только exact метрики, strict refusal,
обычный и staged AGENT не получают tool grant, sentinel неизменен и queue
не создаётся. Новый check `tools_standalone_text_stats_exact_unicode_no_agent_grant`.
Верификатор поддерживает точные исторические наборы 1–12 и новый 13;
format 12 и 13 не взаимозаменяемы. Neutral skeletal fixture and optional local
browser TTS assets in image are verified by exact static checks; actual WebGL
and device-reported speech UI tested separately in Chromium, not actual iPhone
or real Russian speech. No real history/provider or deployment authorized.

## Artifact manifest format 14 — offline memory reconciliation and union preflight

Все format1–13 exact gates сохранены. Новый отдельно изолированный
одноразовый контейнер UID10001, network-none, read-only root, private
limited tmpfs, без host ports, volumes, provider/production settings и
capabilities. `chat_export_reconcile_release_smoke.py` получает только
синтетический stdin script с явным `--synthetic-only` и проверяет actual
CLI на отдельных dedicated offline chat stage copies: exact reviewed SHA,
совпадающие/новые/конфликтующие записи, order-independent read-only union
manifest digest, отказ несовместимого или небезопасного источника, отсутствие
materialization и неизменные fingerprints. Новый check
`memory_chat_export_reconcile_union_read_only_synthetic`. Верификатор
поддерживает точные исторические наборы 1–13 и новый 14; прежний набор
не принимается за новый. Схема v1 не представляет безопасное объединение
разных исходных provenance digests; никакого live merge/import/activation.

В этой сборке также privacy fix offline logout→reconnect login lock и
ручной русский reminder draft. Точные static assets, server auth/logout
и JS regression проверяются в CI/Docker; actual browser cases на трёх
Chromium размерах проверены отдельно, не Docker-WebGL или native iPhone.
Browser-local guard не может отозвать удалённую сессию без сети; не хранит
токены/приватные данные. Reminder parser не создаёт задачу автоматически,
не включает OS notifications или production worker.

### Format 15 — explicit runtime build allowlist

The prior CI candidate already exported only committed input paths, and no
actual leak was observed. However, the broad `COPY backend/` and `COPY app/`
could include a stray private file during an ordinary local build, or an
unexpected tracked file in those directories. This is a preventive fix, not
evidence of exposed user data. The build context now denies by default and
explicitly lists approved Python modules, the exact 34 public runtime assets
and requirements in `scripts/runtime-files.txt`. Add a new legitimate module
or asset to both the list and .dockerignore, and update the static asset test
where necessary.

The candidate exports only these committed paths plus Dockerfile and
.dockerignore; the isolated runner adds three harmless synthetic untracked
canaries (JS, JSON, Python) before building. The new nonroot, network-none,
read-only image check compares the entire /srv/k01 runtime file inventory
and exact SHA-256 byte hashes against the exported source; missing, additional,
changed or symlinked entries fail the candidate before application startup.
No file contents are printed. Format 15 adds exactly
`exact_runtime_allowlist_synthetic_canaries_excluded` to format 14.
Historical exact check sets 1–14 remain valid, not interchangeable.
This check verifies runtime image contents, not a general secret scanner or
independent artifact signature. Actual Docker evidence must come from the
exact candidate run. No deployment authorized.
