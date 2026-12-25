# K-01 — матрица автоматических проверок

## Локальный запуск

Из корня репозитория в изолированном окружении Python 3.12+ и Node.js
20+ (реальные ключи и данные не нужны):

```bash
python -m pip install --require-hashes --only-binary=:all: -r requirements.lock.txt
python -m compileall -q backend memory agent voice tests scripts
python -m unittest discover -s tests -v
for file in app/*.js; do node --check "$file"; done
node --test tests/*.test.cjs
python -c "from backend.main import app; print(app.title)"
```

Команда с lockfile рассчитана на Python 3.12/Linux x86_64 (CI и Docker).
Для другого окружения можно использовать requirements.txt при локальной
разработке; оно не является закреплённой production-конфигурацией.

Тесты не должны использовать production URL, реальные файлы памяти,
SSH, платные модели или голосовые сервисы. HTTP-тесты запускают
одноразовые процессы uvicorn на loopback и временные базы, а модель
имитируется локальным HTTP-сервером с синтетическим ответом.
Доступ к внешним источникам не требуется, кроме первоначальной
установки зависимостей.

## Покрытие

| Направление | Автоматическая проверка |
|---|---|
| SECURITY | Токен/сессии, флаги cookies, отзыв токена и повторное использование после logout, rate limit, приватные HTTP-маршруты, no-store, запрет redirect с токеном |
| MEMORY | SQLite, профили, строгий boolean, owner ACL и гонки решения предложения, bounded pending review, owner edit CAS revision и транзакционный rollback, чужие/архивные/unsafe записи, strict bounded JSON, точный JSON-текст, проверка snapshot/backup, подтверждения/версии/архив, миграция с backup, поиск по-русски, FTS5/Unicode fallback и пределы индексирования, паритет GET/POST, границы JSON и отсутствие текста POST в обычном access log, общий GET/POST лимит и release на ошибках, 256 KiB ranked wire budget, bounded pages 96 KiB/20 previews, exact counts, v1→new v2 folder staging, source checksum, owner/CAS/depth/cycles, category scope/ancestors/mixed types/pagination/old-response refusal & UI, synthetic v2 backup/restore and failed migration rollback, v2→new v3 link migration, symmetric owner/CAS/visibility/quota/strict HTTP/backup restore + AGENT, corrupted v3 refusal, PWA links exact scope/CAS/explicit picker & confirmation/late response cleanup, stream cancel, ACL & pagination, Unicode/escaping и сохранность backup, копии/восстановление/дубликаты, конкурентная блокировка и актуальность контекста |
| CORE | Конфигурация адреса, вызов локального совместимого API, malformed/oversize/HTTP ошибки, тайм-аут, безопасный контекст |
| AGENT | Очередь, due time, транзакционный захват, отмена, explicit interrupted CAS, гонки finish/resolve, поздний результат, HTTP auth, статус ошибок, закрытый каталог, отдельные файлы, переносимый backup/restore очереди, локальный reminder UTC/consent/future persistence/cancel и bounded scheduler stop/deadline |
| VOICE | Выключенные провайдеры, предварительная проверка контейнера, mock MediaRecorder, явное разрешение/отмена/лимиты; speaker gate synthetic verdicts, owner-only/allowed people, unknown/overlap/replay/revoked/stale/session rejection |
| INTERFACE | Группировка/ранжированный поиск, debounce, ограничения корпуса и локальный fallback, fake DOM/fetch, подтверждения/отказы проводника папок, двухшаговое решение pending review, 409 и неопределённость, отмена и поздние ответы, 401/403/422, logout, очистка состояния и запрет private API cache |
| AVATAR / NEURAL / VIRTUAL | Offline GLB preflight, neutral CSS stage и строго ограниченный встроенный GLB renderer, actual memory counts, native WebGL mesh/cluster/pulse projection, lifecycle/fallback, local Chromium touch & reduced motion; физический iPhone ещё не проверен |
| RELEASE | Скрипт отказывает вне GitHub-hosted runner; контейнерный smoke с побайтовой сверкой 18 runtime assets с исходниками точного SHA (включая WebGL renderer/SW folder-browser и reminder UI), review/decision/точная ревизия, ranked POST, оба read-only инструмента, пересоздание с постоянным тестовым томом, отдельная v2 staging copy + folder CAS/category projection/recreate, v2 backup/restore с AGENT, staged v3 exact pairs/active+archived/CAS/owner auth/old folder & editor/AGENT state; SHA-256 fixture совпадает before/after/recovered boot, unchanged v1/v2 source fingerprint (непустые journals), новый restored v3+AGENT container с новым session DB, экспорт/reload и SHA-256; отдельный regression повторяет smoke и реальный backup/restore до/после локального рестарта. |

`K-01 CI` проверяет синтаксис Python и JS, unit/integration suite, импорт
приложения. PyYAML BaseLoader в suite проверяет разбор всех workflow YAML и строковые run-команды; обнаруживает незаключённое :all: перед пробелом. GitHub token ограничен `contents: read`, checkout не
сохраняет учётные данные. `K-01 release candidate (no deployment)`
добавляет сборку и smoke внутри одноразового runner без SSH,
VPS-секретов или публикации образа.

## Отдельная эксплуатационная проверка (не покрыта CI)

- Точный состав, конфигурация и состояние действующего VPS.
- Реальная миграция и перенос полного пользовательского контекста;
  защищённые резервные копии MEMORY, AGENT и отдельной истории чата.
- Подключение выбранной реальной модели и голосового сервиса.
- HTTPS, прокси, shared rate limiting, браузер реального iPhone,
  восстановление/откат под нагрузкой.

Для этих действий нужна отдельная согласованная процедура; зелёный CI
не означает готовность работы на VPS.

MEMORY staged v4: `python -m unittest discover -s tests -p test_memory_attachments.py -v`.
Synthetic staging/owner scope/limits/CAS/duplicate races, archive, basic
envelope/size rejection, corrupt snapshot, v4+AGENT bundle, existing HTTP
links/folders. Storage-stage tests do not upload real documents.

Attachment HTTP: `python -m unittest discover -s tests -p test_memory_attachment_http.py -v` — loopback synthetic auth, stream bound/timeout, CAS, quota, digest corruption, opaque download, v1–3 compatibility. SW exclusion in ui-state.test.cjs.

Attachment PWA: `node --test tests/memory-attachments.test.cjs` (strict scope/result, no read before confirm, stale cleanup, SHA-256/download/header). Optional real synthetic Chromium smoke: `python scripts/attachment_browser_smoke.py --chromium /path/to/chromium`. No physical iPhone or real user files.

### Интеграция MEMORY v4
`tests/test_release_smoke.py` теперь запускает реальные изолированные HTTP
процессы v1→v2→v3→v4, повторный запуск и независимый restored boot.
`scripts/prepare_candidate.sh` выполняет тот же сценарий на disposable
Docker runner, включая архивные bytes после явного restore только на
синтетической восстановленной копии. Manifest format 4 валидируется
строгими exact checksets, legacy 1–3 остаются совместимы.

AGENT staged controls/dependencies HTTP:
`python -m unittest discover -s tests -p test_agent_controls_http.py -v`.
Actual loopback v0/v2/v3, owner token/cookie, metadata scope and page,
strict body/timeout/auth, CAS race, stale/cycle/blocked, separate resume,
corrupt schema/graph/payload; synthetic source fingerprint check. See
[API contract](AGENT_CONTROL_HTTP.md). No live queue or VPS operation.

Voice browser regression: `node --test tests/voice-recorder.test.cjs`;
optional `python scripts/voice_browser_smoke.py --chromium /path/to/chromium`.
Actual loopback and fake microphone: local capture, decoded/played preview,
discard/revoke and navigation stop, 3 mobile sizes, zero voice/chat POST.
No microphone recording from a real person, provider calls or paid service.

AGENT PWA: `node --test tests/agent-controls.test.cjs`; actual optional
`python scripts/agent_controls_browser_smoke.py --chromium /path/to/chromium`.
v0/v2/v3 synthetic loopback, three mobile layouts for v3, exact candidate
page/target/revision, four explicit confirmed CAS, separate resume and
run-one predecessor gate, stale/ambiguous refusal, cleanup on nav/hidden/logout.
SW v24 static asset check; no private API caching.

Integrated AGENT staged v0/v2/v3: expanded local actual loopback
`tests/test_release_smoke.py`, v2/v3 recreate & independent MEMORY v4 + AGENT
restore boot, exact source fingerprints and digest; synthetic interrupted
claim, owner resolution, failed/cancelled block, distinct resume/run-one.
Release manifest format5 strict legacy sets in test_candidate_verifier.py.
