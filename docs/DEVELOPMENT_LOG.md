# K-01 — журнал разработки

Изменения разрабатываются в отдельных ветках/PR. Отметка о проверке
кода не означает развёртывание на рабочем VPS. В этот журнал не включаем
ключи, пароли, реальные данные памяти или параметры доступа к серверу.

## 2026-12-25 — MEMORY, релиз и аудит миграции

- [PR #5](https://github.com/ser121/ksusha-jarvis-/pull/5),
  commit `992070f`: переносимый снимок SQLite и legacy JSON, SHA-256,
  восстановление в отдельный каталог, защита от дублей при переносе
  исходника. [CI #91](https://github.com/ser121/ksusha-jarvis-/actions/runs/51687038736):
  67 тестов, 9 новых.
- [SSH-probe](https://github.com/ser121/ksusha-jarvis-/actions/runs/51687753933):
  ограниченный доступ подтвердился (`K01_PROBE_OK`). Права развёртывания
  не запрашивались.
- [PR #6](https://github.com/ser121/ksusha-jarvis-/pull/6),
  commit `5bef2b9`: интеграция PWA/сессий и MEMORY #5, только
  GitHub-hosted CI, сборка образа, проверка loopback API и сохранности
  синтетической записи при пересоздании контейнера, экспорт с SHA-256.
  [Результат сборки](https://github.com/ser121/ksusha-jarvis-/actions/runs/51696514977):
  79 тестов, smoke, проверка контрольных сумм и артефакт.
  Установка на VPS не выполнялась.
- Аудит следующих рисков: API не проверял legacy JSON из защищённого
  контейнерного тома; параллельный первый запрос мог получить ещё не
  проверенную БД; CLI использовал отличающиеся пути и мог принять
  отсутствующий или изменённый источник. Исправление: единая конфигурация
  путей, блокировка публикации хранилища до проверки, проверка checksum
  перед импортом, защита резервной копии от перезаписи, сверка архивных
  записей. 8 новых регрессионных тестов на синтетических данных; 87/87 локальных тестов и обе loopback smoke-проверки успешны. [PR #7](https://github.com/ser121/ksusha-jarvis-/pull/7), commit `47c4c83`: [CI и Docker-проверка](https://github.com/ser121/ksusha-jarvis-/actions/runs/51697003227) успешны, 87 тестов и проверенный артефакт. Данные и
  сервисы рабочего VPS не затронуты.

Последующие этапы отражены далее в журнале. Развёртывание и реальные данные отложены до согласования.

## 2026-12-25 — CORE и актуальный контекст

Выделен заменяемый адаптер OpenAI-compatible API, запрет redirect с bearer token, ошибки и лимит ответа. Локальный отбор памяти по релевантности, важности и свежести исключает устаревшие и повторные ключи. 12 новых тестов; 99/99 локальных тестов пройдено, включая mock-провайдера на loopback. Реальный внешний провайдер не вызывался; платные операции и VPS не использованы. [PR #8](https://github.com/ser121/ksusha-jarvis-/pull/8), commit `778cb9a`: [CI #94](https://github.com/ser121/ksusha-jarvis-/actions/runs/51697295068), 99/99 тестов.

## 2026-12-25 — AGENT и TOOLS

Добавлены отдельная SQLite-очередь задач, явный worker на один запуск, каталог двух read-only инструментов и авторизованные маршруты. Защита от параллельного двойного захвата, отмена только queued, ошибки без технических/личных данных. 10 новых тестов; 109/109 локальных тестов пройдено. Постоянная фоновая служба не запускается и не устанавливается на VPS; резервирование отдельной очереди ещё требуется. [PR #9](https://github.com/ser121/ksusha-jarvis-/pull/9), commit `5a1e2b9`: [CI и Docker-проверка](https://github.com/ser121/ksusha-jarvis-/actions/runs/51697608238) успешны, 109 тестов, сохранность очереди при пересоздании контейнера.

## 2026-12-25 — VOICE

Добавлены контракты STT/TTS и выключенные по умолчанию возможности VOICE, локальный контроллер записи с ограничениями и очисткой ресурсов. 4 новых Python-теста и 5 JavaScript-тестов; 113/113 Python и 5/5 JS локально пройдены. Реальные голоса, запись, внешние провайдеры и оплаты не использованы. [PR #10](https://github.com/ser121/ksusha-jarvis-/pull/10), commit `adbec8d`: [CI #96](https://github.com/ser121/ksusha-jarvis-/actions/runs/51697872562) успешен, Python и JS тесты.

## 2026-12-25 — INTERFACE

Подключены авторизованная память, очередь задач и локальный голосовой контроллер к PWA. Убраны демонстрационные записи, добавлена очистка приватного состояния при выходе, запрет поздних ответов старой сессии и кэширования API. 4 новых JS-теста; 113/113 Python и 9/9 JS локально пройдены, loopback smoke успешен. Проверка реального iPhone и VPS не выполнялась. [PR #11](https://github.com/ser121/ksusha-jarvis-/pull/11), commit `f057ee1`: [Docker CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51698378451) успешен, 113 Python + 9 JS и оба smoke-прохода.

## 2026-12-25 — расширение тестов

8 интеграционных HTTP-тестов запускают настоящий uvicorn с временными БД и loopback mock-провайдером: аутентификация и cache-control, приватность контекста, ошибки модели, очередь, выключенный VOICE, статические assets, миграция и защита CI-only упаковки. 121/121 Python + 9/9 JavaScript тестов локально пройдены. CI ограничен read-only правами и закреплёнными actions. [PR #12](https://github.com/ser121/ksusha-jarvis-/pull/12), commit `58e2390`: [CI #98](https://github.com/ser121/ksusha-jarvis-/actions/runs/51698653999) успешен.

## 2026-12-25 — дорожная карта и документация

Сведены фактический статус, ссылки на PR и CI, приоритеты, критерии независимости, правила установки и отката; устранены устаревшие сведения о legacy JSON, авторизации и демо-интерфейсе. Добавлена проверка относительных ссылок. Сборка итогового кандидата выполняется в GitHub отдельно; автоматического deployment нет.

[PR #13](https://github.com/ser121/ksusha-jarvis-/pull/13), commit `ad3610b`: [CI и Docker-кандидат](https://github.com/ser121/ksusha-jarvis-/actions/runs/51699051053) успешны, 122 Python и 9 JS.

## Дополнительное усиление SECURITY

Выданные браузерные сессии теперь регистрируются в отдельном SQLite-реестре только по хешу. После logout прежняя cookie не принимается, потеря/отсутствие реестра ведёт к повторному входу, недоступное хранилище закрывает cookie-доступ. Отдельный legacy API token остаётся независимым. Исправлено сравнение кириллических паролей. 7 новых Python-тестов: локально 129 Python + 9 JS и оба loopback smoke-прохода. VPS не изменён; при будущем согласованном обновлении потребуется повторный браузерный вход.

[PR #14](https://github.com/ser121/ksusha-jarvis-/pull/14), commit `5f49959`, [CI #100](https://github.com/ser121/ksusha-jarvis-/actions/runs/51699429304): успешен; [Docker-кандидат](https://github.com/ser121/ksusha-jarvis-/actions/runs/51699429255) также проверен (129 Python + 9 JS, smoke и SHA-256).

## Дополнительное резервирование AGENT

Формат снимка 2 добавляет опциональную очередь AGENT с проверкой схемы, SHA-256 и количества задач по состояниям, поддерживая прежний формат 1. Восстановление не запускает worker; неизвестные таблицы и реестр сессий не входят в снимок. 6 новых регрессий, 135/135 Python + 9/9 JS локально. Рабочие данные и VPS не использованы. CI проверяется отдельно.

[PR #15](https://github.com/ser121/ksusha-jarvis-/pull/15), commit `40103b6`: [CI #101](https://github.com/ser121/ksusha-jarvis-/actions/runs/51699702186) успешен.

## Воспроизводимые build inputs

Зафиксированы точные 20 версий из успешного Docker-кандидата #14; wheel SHA-256 получены из публичных метаданных PyPI, а базовый Python-образ закреплён по digest из проверенного CI. CI и Docker требуют хеши и готовые wheel; mutable upgrade pip убран. Проверка зависимостей и сборки выполняется без VPS.

Установка из lockfile в новом локальном virtualenv с проверкой SHA-256 прошла для всех 20 пакетов. Тесты в этом exact окружении: 135/135 Python, затем добавлена проверка закреплённых входов сборки. Docker проверяется GitHub отдельно.

[PR #16](https://github.com/ser121/ksusha-jarvis-/pull/16), commit `d0267f2`: [Docker CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51700004139) успешно проверил всё закреплённое окружение, 136 Python + 9 JS, SHA-256, образ и оба smoke-прохода.

## Дополнительный локальный полнотекстовый поиск MEMORY

Защищённый ранжированный FTS5 в оперативной памяти с Unicode fallback, кириллица и ё/е, bounded corpus и явная индикация ограничений. Изоляция профилей до индексирования; отсутствие долговременного индекса, запросы параметризованы, прежний поиск экранирует wildcard. 8 новых регрессионных тестов и обновлённый HTTP integration: локально 144 Python + 9 JS. Никакой внешней модели, рабочей памяти или VPS. CI проверяется отдельно.


[PR #17](https://github.com/ser121/ksusha-jarvis-/pull/17), commit `347a1ed`: на 04:45 МСК GitHub CI пока не отображается; 144 Python + 9 JS прошли локально в закреплённом окружении.

## Интерфейс — ранжированный MEMORY

Подключён защищённый серверный поиск в PWA. Debounce 300 мс, до 20
результатов в порядке сервера, движок/число индексированных/усечение,
явный локальный fallback без ложной полноты. Отмена запроса при смене
поиска, раздела, logout и pagehide; устаревший 401 не прерывает новую
сессию. При 403 локальный снимок не показывается. Service worker v4
кэширует только статическую оболочку, не API и не запросы.
6 новых JS-регрессий; локально в закреплённом окружении 144/144 Python и
15/15 JS. Проверено через mock DOM/fetch; реальный iPhone, VPS и модель не использованы.


[PR #18](https://github.com/ser121/ksusha-jarvis-/pull/18), commit `86d749a`:
144 Python + 15 JS в закреплённом окружении. GitHub CI №17–18 на
05:15 МСК пока не отображается.

## AGENT — явное разрешение прерванной задачи

Защищённый API записи interrupted: только running с точным started_at,
возраст не меньше 15 минут, явное подтверждение остановки worker.
CAS переводит в failed с коротким кодом owner_marked_interrupted,
без автоматического retry, исполнения инструмента или изменения схемы.
Поздний finish не перезаписывает решение; обычный finish может победить
в гонке. Проверены несовпадающий claim, молодая/неподтверждённая задача,
конкурентные запросы и переносимый backup. Никаких реальных worker,
серверных изменений, прав или SSH.

Локально: 152/152 Python (8 новых регрессий) в hash-locked venv, 15/15 JS; синтаксис и ссылки документации проверены. CI отдельно.


[PR #19](https://github.com/ser121/ksusha-jarvis-/pull/19), commit `dfa0d5d`:
152 Python + 15 JS локально; GitHub CI №17–19 на 05:45 МСК не отображается.

## SECURITY / MEMORY — приватный POST-поиск

Ранжированный маршрут POST принимает ограниченное JSON-тело (8 KiB,
строгая схема и типы), проверяет авторизацию до чтения, не отражает
приватный текст в ошибках, выполняет тот же локальный поиск вне async
loop. GET оставлен для совместимости; PWA использует только POST
без query в URL, при недоступности — прежний явно отмеченный локальный
fallback, а не GET. Service worker v5 сохраняет только статический shell.
Проверены паритет, cookie/token auth, logout, пределы, ошибки,
синтетический access log, отмена и no-store. Это не гарантия приватности
при логировании тел/заголовков прокси или APM; реальный VPS не менялся.

Локально: 156/156 Python (4 новых HTTP-регрессионных теста) в hash-locked venv, 15/15 JS; синтаксис и ссылки документации проверены. CI отдельно.


[PR #20](https://github.com/ser121/ksusha-jarvis-/pull/20), commit `737d488`:
156 Python + 15 JS локально; GitHub CI №17–20 на 06:15 МСК не отображается.

## MEMORY — предохранитель параллельной нагрузки

Два in-flight ranked HTTP-поиска на процесс, один общий nonblocking
семафор для GET и POST, при занятости 503 / Retry-After 2 / no-store
до обращения к SQLite, освобождение в finally. Проверено на
синтетической SQLite и настоящем loopback API с двумя удержанными
запросами, параллельным запросом обоих методов, закрытым доступом
и последующим успешным запросом. Ограничитель не распределённый,
не ограничивает ожидающие ASGI/threadpool запросы или байты ответа;
инфраструктурный rate limit и byte budget требуют отдельных этапов.
Рабочий VPS и права доступа не изменены.

Локально: 159/159 Python (3 новых регрессии) в hash-locked venv, 15/15 JS; синтаксис и ссылки документации проверены. CI отдельно.


[PR #21](https://github.com/ser121/ksusha-jarvis-/pull/21), commit `e13cc28`:
159 Python + 15 JS локально; GitHub CI №17–21 на 06:45 МСК не отображается.

## MEMORY — предохранитель объёма ответа

Успешные ranked GET/POST ограничены 256 KiB compact JSON UTF-8. SQL
проверяет полный объём текстовых полей перед переносом строки в Python;
точный wire budget учитывается общим сериализатором. Слишком большие
записи не режутся, а целиком пропускаются. Сохраняется порядок включённых;
corpus_truncated и response_truncated различаются, старый truncated —
консервативный агрегат. PWA v6 показывает причину неполного результата,
совместим со старым форматом. Проверены Unicode/escaping, пропуск до
декодирования, byte cap настоящего HTTP и полное восстановление исходной
записи из backup. Ограничитель не относится к остальным маршрутам,
объёму самого SQLite или памяти процесса. VPS без изменений.

Локально: 163/163 Python (4 новых регрессии) в hash-locked venv, 16/16 JS (1 новая регрессия); синтаксис и ссылки документации проверены. CI отдельно.


[PR #22](https://github.com/ser121/ksusha-jarvis-/pull/22), commit `838f5eb`:
163 Python + 16 JS локально; GitHub CI №17–22 на 07:15 МСК не отображается.

## SECURITY / MEMORY — аудит решения предложения

Аудит выявил SELECT ожидающего предложения по ID без owner scope,
coercion поля approve и гонку чтения/записи. Исправлено: профиль
серверного владельца в SELECT и CAS, BEGIN IMMEDIATE, strict bool,
ограниченное JSON-тело создания/решения, generic validation, 404
для чужого ID, 409 для повторного решения. Добавлен отдельный pending
review API (до 20 полных записей, SQL preflight 32 KiB, wire 256 KiB,
явные пропуски); unsafe legacy approval закрыт. Прежний список
оставлен совместимым, не предназначен для PWA review. Проверены
конкурентные решения, отсутствие чужого изменения/аудита, no-store,
границы, malformed/oversize; реальные данные и VPS не использованы.

Локально: 168/168 Python (5 новых регрессий) в hash-locked venv, 16/16 JS; синтаксис и ссылки документации проверены. CI отдельно.


[PR #23](https://github.com/ser121/ksusha-jarvis-/pull/23), commit `eae73fa`:
168 Python + 16 JS локально; GitHub CI №17–23 на 07:45 МСК не отображается.

## INTERFACE — явное review MEMORY

Добавлена панель ожидающих предложений на MEMORY. Только bounded review,
показ полного содержимого и происхождения, счётчик/явные пропуски.
Выбор решения не мутация; отдельное подтверждение отправляет strict bool.
Защищены повторный клик, detached row, stale request/session/view,
logout/pagehide; после success/409/uncertain перечитываем сервер, не
повторяем decision. Service worker v7. Проверены mock DOM/fetch и
cookie loopback, реальные данные и рабочий VPS не использованы.

Локально: 169/169 Python (1 новый HTTP regression) в hash-locked venv, 21/21 JS (5 новых); синтаксис и ссылки документации проверены. CI отдельно.


[PR #24](https://github.com/ser121/ksusha-jarvis-/pull/24), commit `a5d0e6d`:
169 Python + 21 JS локально; CI №17–24 на 08:15 МСК не отображается.

## MEMORY — безопасное редактирование активной записи

Изучены update_item, legacy upsert, archive, существующие таблицы
версий и audit. Добавлены owner-only bounded GET/PATCH edit,
полный исходный content_json (без округления больших чисел), строгий
JSON, CAS по revision, 404 чужой ID, 409 архив/конфликт/unsafe row.
BEGIN IMMEDIATE, owner/active/revision UPDATE, snapshot и audit атомарны;
повтор текущего неизменённого текста — no-op, stale — конфликт.
Legacy upsert и доверенный update сериализованы; update/archive
ограничены владельцем. Проверены гонки, rollback при сбое audit,
no-op, точное content_json, запрет переписывания oversized/invalid
legacy, backup/restore, реальный loopback HTTP. Не изменены схема,
рабочий VPS или полномочия; UI отдельным PR.

Локально: 178/178 Python (9 новых тестов) в hash-locked venv, 21/21 JS;
синтаксис и ссылки документации проверены. CI отдельно.


[PR #25](https://github.com/ser121/ksusha-jarvis-/pull/25), commit `fb99674`:
178 Python + 21 JS локально; обнаружен [CI failure](https://github.com/ser121/ksusha-jarvis-/actions/runs/51730724735).

## CI — диагностика и устранение YAML-сбоя

25.12 в 08:18 МСК обнаружено: поиск только по event pull_request
не показывал прерванные на этапе парсинга workflow; они зарегистрированы
как push, jobs отсутствуют. Независимый публичный список CI и страница
run 51730724735 показывают Invalid workflow file / YAML syntax line 29.
Причина — команда pip с --only-binary=:all: в некавыченном YAML scalar;
PyYAML воспроизвёл ScannerError mapping values are not allowed here.
Сбой начался в #16, где был добавлен lock install; Docker candidate #16
успешен, потому что его команда уже в block scalar. В исправлении CI
используется block scalar, хеши и read-only permissions сохранены.
Добавлен тест синтаксиса всех workflows, строк команд и pinned install.
Старые неудачные runs не выдаются за зелёные; проверка нового SHA отдельно.

Локально: 179/179 Python (новый regression YAML), 21/21 JS;
синтаксис workflow и документация проверены. CI нового SHA отдельно.


[PR #26](https://github.com/ser121/ksusha-jarvis-/pull/26), commit `e6f7347`:
[CI #122 success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51730947515),
179 Python + 21 JS, pinned dependencies, синтаксис и импорт; старые
незапущенные jobs не переопределены.

## Интеграционный кандидат и расширенный smoke

Изолированная integration ветка берёт проверенный #26 (e6f7347);
main 39bbc0435ee2bf88ab19b6652bf00b1090cbea37 остаётся неизменён.
Проверено ancestry: #1, #3, #4, #5 входят в историю (через #6 и
последующие PR); #2 не прямой ancestor, но его PWA shell/manifest,
стили, JS, service worker и расширенный PR trigger функционально
интегрированы #4 и последующими ветками. Устаревший код #2 не
переносится поверх обновлённого интерфейса. Проверен состав дерева.
Smoke дополнен private ranked POST, полным pending review, решением,
owner edit, stale/no-op, точным JSON, защитами и переживанием двух
фаз; проверены оба read-only инструмента, в том числе результат
memory.search_count после пересоздания контейнера.
Тот же smoke запускается тестом на двух изолированных HTTP процессах.
Внесён отдельный список «Требуется участие Сергея».
Интеграционный draft PR к main используется для полного CI/Docker,
не сливается и не развёртывается. Все данные тестовые; новых прав нет.

Локально: 180/180 Python (новый regression smoke), 21/21 JS.
Проверены bash syntax, Python compileall, документация и diff.
Полный CI/Docker по новому SHA запрашивается отдельно.


[PR #27](https://github.com/ser121/ksusha-jarvis-/pull/27), commit `4bf5204`:
[CI #123](https://github.com/ser121/ksusha-jarvis-/actions/runs/51731225215) и
[Docker #8](https://github.com/ser121/ksusha-jarvis-/actions/runs/51731224911)
success — 180 Python, 21 JS, smoke before/after, archive reload и checksum;
artifact 17827351137, 55823173 bytes, ZIP SHA256
451f09e6e8dc51a138ad94c20a6eb9f5b447743c583fd8f43d0eb7604e4f3349.
Main и VPS без изменений. Предупреждение CI: Node 20 actions сейчас
выполняются на Node 24, планово проверить новые pinned actions.

## CORE — подготовка Yandex AI Studio

Сверена официальная документация (Completions, auth, billing,
модели, data logging). Внимание: имеющаяся подписка не покрывает
обычный PAYG endpoint. Добавлены отдельные yandex_subscription
(IAM, apps endpoint) и yandex_payg (API-Key, отдельный явный флаг).
Фиксированный HTTPS host/project/model, no redirect/retry/fallback,
logging opt-out, не используется environment proxy, память выключена
для передачи по умолчанию, отдельный opt-in, лимит 64 KiB/512 tokens.
Generic адаптер совместим. Health проверяет только локальную
конфигурацию, не вызывает API. Сравнение вариантов, пример расчёта
и точные действия владельца в CORE_RUSSIA.md. Все проверки mocked,
не совершалось внешних или платных запросов.

Локально: 186/186 Python (6 новых mock/regression), 21/21 JS;
compileall, docs links и diff проверены. CI нового SHA отдельно.


[PR #28](https://github.com/ser121/ksusha-jarvis-/pull/28), commit `6cfa7bc`:
[CI #124 success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51731566713),
186 Python +21 JS.

## VOICE — узкий русский TTS, безопасные границы

Официальный SpeechKit v1: фиксированный HTTPS, form-urlencoded,
Api-Key отдельный от CORE, ru-RU женские marina/jane/omazh, MP3 output.
Отдельный flag PAYG и строгий confirm_external для каждого запроса;
по умолчанию выключено. 500 chars, 8 KiB JSON/form, 2 MiB output,
6 attempts/min и 1 in-flight process-local. Generic errors, no
redirect/retry/env proxy, no-store, nosniff, logging opt-out.
Синтетические mock/HTTP fixtures, нет реального аудио или сторонней
связи. Проверены ограничения и официальный тариф; STT и PWA playback
следующим PR, реальные аккаунт/бюджет/iPhone/качество в списке владельца.

Локально: 192/192 Python (6 новых regressions), 21/21 JS;
compileall, docs links и diff проверены. CI нового SHA отдельно.


[PR #29](https://github.com/ser121/ksusha-jarvis-/pull/29), commit `876e24b`:
[CI #125 success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51734508171),
192 Python +21 JS.

## VOICE — узкий русский STT, проверка контейнера

SpeechKit v1 fixed HTTPS ru-RU/general raw LPCM. Canonical 44-byte
WAV mono 16 kHz signed 16-bit, exact RIFF/data length, 30s/960044
bytes max, no extra chunks or guessing formats. Auth POST binary
audio/wav, exact X-Voice-Confirm:true, STT flag additional to PAYG
and explicit provider mode; disabled mode rejects before reading body.
Bounded JSON 32KiB/2000 chars, generic errors, no storage or forwarding,
shared rate limiter across STT/TTS, no redirects/retries/env proxy,
no-store, logging opt-out. Mock transport and HTTP synthetic PCM only.
No actual audio or paid provider. Docs tariff and owner actions updated.

Локально: 197/197 Python (5 новых regressions), 21/21 JS;
compileall, docs links и diff проверены. CI нового SHA отдельно.

[PR #30](https://github.com/ser121/ksusha-jarvis-/pull/30), commit c55faa4:
[CI #126 success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51734760600),
197 Python +21 JS.

## VOICE — PWA явный STT и локальный PCM

Отдельное согласие на отправку, точная capability проверка, локальная
конвертация 16 kHz mono signed16 WAV с ограничениями размера/длительности
и finite samples. Нет fallback upload исходного контейнера. Редактируемый
черновик добавляется к существующему composer только вручную, без
auto-send. Abort/stale guards на смену записи, раздела, скрытие, logout
и pagehide. SW v8, только static. Синтетические PCM/DOM fixtures;
настоящего микрофона, провайдера и платежей нет, iPhone не проверен.
TTS интерфейс следующий. Локально 197/197 Python и 28/28 JS (7 новых);
compileall, JS syntax, docs links и diff проверены. CI нового SHA отдельно.

[PR #31](https://github.com/ser121/ksusha-jarvis-/pull/31), commit e698d67:
[CI #127 success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51738208915),
197 Python +28 JS.

## VOICE — явное PWA TTS

Выбор фактического ответа, полный редактируемый текст, лимит 500
code points без скрытого усечения; отдельное согласие, проверка
capability, same-origin no-store redirect:error для STT/TTS.
MP3 stream reader ограничивает фактические bytes до 2 MiB,
проверяет MIME/length/signature; Blob URL с ручным воспроизведением,
без autoplay, отмена/очистка и stale guards. SW v9 static only.
Mock fixtures без реального аудио/провайдера/платежей; iPhone не проверен.
Локально: 197/197 Python и 34/34 JS (6 новых); compileall, JS syntax,
docs links и diff проверены. CI нового SHA отдельно.

[PR #32](https://github.com/ser121/ksusha-jarvis-/pull/32), commit 022f257:
[CI #128 success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51738451267),
197 Python +34 JS.

## SERVER — read-only offline verifier

Verifier принимает независимо сверенные commit, archive/manifest SHA,
image ID/platform; фиксированный состав, strict manifest/checks,
deployment_authorized:false, streaming ≤1 GiB, no symlink/hardlink/FIFO
и metadata bounds; ничего не извлекает, не запускает и не изменяет.
Producer self-check и отдельный JSON в журнале будущего CI; это
согласованность, не подпись и не разрешение на VPS. Синтетические
тесты, новый Docker-кандидат ещё не собирался. Документы обновлены.

Локально: 204/204 Python (7 новых), 34/34 JS; bash syntax, compileall, diff.
CI нового SHA отдельно.

[PR #33](https://github.com/ser121/ksusha-jarvis-/pull/33), commits ed2d5c5,
7b10e26 (сохранён исходный mode 100644):
[CI #130 success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51742106695),
204 Python +34 JS.

## SERVER — синтетическая репетиция резервирования и отката

Команда без пользовательских путей, хостов, Docker/SSH, сети и секретов:
только созданные fixture в /tmp, реальные MEMORY+legacy+AGENT
export/verify/restore в новый staging, queue не запускается,
session allowlist не переносится, source и backup byte-for-byte preserved.
Фазы quiesce/health/switch/rollback/traffic моделируются. Девять
сценариев включают повреждение кандидата/backup, нехватку диска,
неостановленных writers, чужую schema, staging/post-switch/rollback
health failure, closed traffic gate при неудаче. Реальный план требует
точной инвентаризации, отдельного согласия, сохранения старого
image/config/data и нового входа. Документы и SERGEY_ACTIONS обновлены.

Локально: 209/209 Python (5 новых, 9 сценариев), 34/34 JS; compileall,
CLI exit status и diff проверены. CI нового SHA отдельно.

[PR #34](https://github.com/ser121/ksusha-jarvis-/pull/34), commit d2838e8:
[CI #131 success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51742319997),
209 Python +34 JS.

## AVATAR — архитектура и входной профиль модели

Новое самостоятельное направление по поручению Сергея от 10:02 МСК.
docs/AVATAR.md и avatar/profile.json фиксируют GLB/glTF, rig/bones,
эмоции/morphs, visemes, русскую speech timing, immersive PWA и fallback,
mobile LOD/size/FPS targets, lifecycle, no background and private model
ingestion. Не создана внешность, не подключены renderer/провайдеры,
реальный iPhone ещё не проверен. Генплан, статус, INTERFACE и
owner actions обновлены.

Шесть фактических скриншотов #34 получены в Chromium 131, viewport
390×844 DPR 2, local FastAPI fixture из hash-locked dependencies,
реальный cookie вход; data synthetic, без внешнего API. Переданы
владельцу отдельно. Реальный iPhone ещё не проверен. Выявлены задачи
mobile sticky navigation/scroll и русское склонение счётчиков.
211 Python (2 новых проверки профиля) +34 JS локально; docs links
и diff пройдены, CI нового SHA отдельно.

[PR #35](https://github.com/ser121/ksusha-jarvis-/pull/35), commit 95d593c:
[CI #132 success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51744814479),
211 Python +34 JS.

## INTERFACE/MEMORY — явное активное редактирование

GET полной записи с ID/revision, bounded stream 64 KiB, same-origin
no-store redirect:error. Raw JSON и большие целые не преобразуются;
неизменённые поля сохраняют CR/CRLF, без скрытого trim/усечения.
Два шага подтверждения точного snapshot; PATCH only expected_revision,
title/content_json. Проверка changed/revision/точных возвращённых полей.
409/404/unknown блокируют до явного reload, нет auto-retry; refresh
актуальной памяти/поиска. Abort/stale guards на смену строки/папки,
view/hidden/logout/pagehide, очистка черновика. SW v10 static only.
Mock DOM/fetch, real backend CAS ранее проверен loopback. Реальный
iPhone/production data не использовались.

Локально: 211 Python, 42 JS (8 новых); JS syntax/docs/diff проверены.
CI нового SHA отдельно.

[PR #36](https://github.com/ser121/ksusha-jarvis-/pull/36), commit f878f8a:
[CI #133 success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51746142680), 211 Python +42 JS.

## AVATAR — bounded offline GLB preflight

Первый узкий self-contained GLB 2.0 subset, no URI/extension/sparse,
exact chunks, JSON strict/finite, embedded buffers/views/accessors,
bounded float/index inspection, draw/triangle instances, tree, joints,
morphs и animation times; PNG signature/IHDR size only, demand budget.
No decode, network, extraction, writes, renderer approval or rig verification.
Семь synthetic fixture tests, ни одной модели или внешности владельца.
Полный Khronos validator, glTF package и реальный renderer ещё впереди.

Локально: 218 Python +42 JS, 7 новых Python; compileall, docs links и diff.
CI нового SHA отдельно.

[PR #37](https://github.com/ser121/ksusha-jarvis-/pull/37), commit 4c2d9de:
[CI #134 success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51746410113),
218 Python +42 JS.

## Комплексное распоряжение / INTERFACE mobile polish

Владелец утвердил три приватных референса будущего человеческого
аватара. Не публиковать фото и не изменять образ. ТЗ отдельным
документом, AVATAR, NEURAL VISUALIZATION и VIRTUAL ENVIRONMENT —
отдельные направления. Все новые приоритеты, условия, blockers и
возможные расходы отражены в MASTER_PLAN/SERGEY_ACTIONS.
Fix: отдельная scrollable view и nav flex row, русский plural count,
экономичный/стандартный/максимальный режим (только локальные
декоративные эффекты), no network/API/AVATAR renderer, SW v11.

Actual Chromium131 test: 15 combinations (5 views × 3 viewports), exact
view/nav bounding geometry and internal scroll, graphics mode buttons.
Fixture local pinned FastAPI/synthetic only; no real phone/VPS.
Local tests: 218 Python +44 JS (2 new), JS syntax/docs/diff.
CI нового SHA отдельно.

[PR #38](https://github.com/ser121/ksusha-jarvis-/pull/38), commit 0b35bfe:
[CI #135 success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51747881373),
218 Python +44 JS.

## AVATAR / VIRTUAL — нейтральная интерактивная сцена

CSS 3D test cube (не образ Ксюши), локальная orbit 360/pinch zoom,
кнопки rotate/zoom/reset, нейтральный CSS room toggle. Один DOM stage
перемещается из home в existing chat при явном immersive mode,
без nav/header overlay; voice/text controls/confirm сохранены,
no autoplay/mic/network/assets, без frame loop. Actual recording,
pending request, media playing/waiting/pause, hidden cleanup,
exit/Escape/logout. CSS immersive не native fullscreen, не
GLB/WebGL и не финальная сцена. SW v12, synthetic test only.

Actual Chromium 131: 390×844, 320×568, 844×390; home/immersive camera, room,
quick message/stage navigation, exit, zero extra network requests; synthetic
local pinned backend. Screenshots private, not Safari/iPhone.
Local tests: 218 Python +50 JS (6 new), syntax/docs/diff. CI отдельно.

[PR #39](https://github.com/ser121/ksusha-jarvis-/pull/39), commit 4f4bf0c:
[CI success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51748351797),
218 Python +50 JS.

## NEURAL — интерактивная карта фактических категорий

Bounded local model: 1500 полученных active rows, 20 ranked results,
dedup/unknown exclusion, unknown while loading/error, actual loaded counts,
нет текстов/ID в графике. Шесть узлов открывают существующий список,
360°/zoom/pinch и клавиатура, подтверждённый save, safe cleanup,
нет frame loop и новых API. SVG/CSS карта/декоративные связи,
не 3D мозг, не нейронные вычисления. Папки/файлы ещё не реализованы.
SW v13.

Actual Chromium 131: 390×844, 320×568, 844×390, 14 synthetic records,
rotation/zoom/no overlap/actual ranked highlight/category navigation/cleanup.
Локально: 218 Python +57 JS (7 новых), CI отдельно. Скриншоты
синтетической памяти; не реальный iPhone, не VPS.

[PR #40](https://github.com/ser121/ksusha-jarvis-/pull/40), commit d04bfa7:
[CI success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51750399953),
218 Python +57 JS.

## NEURAL — первый объёмный WebGL режим

Владелец утвердил существующую карту как экономичный fallback.
Локальная процедурная полупрозрачная 3D сетка полушарий, мозжечка
и ствола; 6 скоплений из owner snapshot, максимум 24 points/area,
рост радиуса по числу записей, декоративные импульсы по сегментам;
нет новых API, внешних assets, текстов/ID в графике. Перспективная
камера, yaw 360/pitch ±85/pinch, выбор скопления/доступной кнопки,
плавное приближение и фактический список ниже. Статика при reduced
motion; 720px framebuffer cap, DPR≤1.5, 45ms frame throttle,
stop при скрытии/выходе/смене режима/offscreen, очистка GPU.
WebGL context loss/unavailable → прежняя карта. SW v14.
Стилизованная модель, не медицинская анатомия/вычисления нейросети;
папки/файлы и явные связи требуют отдельной схемы.

Actual Chromium 131 software WebGL: 390×844, 320×568, 844×390,
56 synthetic records, действительный pointer touch drag/pinch в
390px, покадровый cap 60 draw calls за 600ms (5 draw calls/frame),
category navigation, context-loss fallback, остановка/очистка,
zero extra orbit API requests, reduced motion: 0 continuous draws. Desktop WebKit загрузился, но запуск
блокирован отсутствующими libgtk-4 и libgraphene; физический Safari,
FPS/батарея/нагрев на iPhone не проверены. Скриншоты синтетические.
Локально: 218 Python +64 JS (7 новых); syntax/docs/diff. Новый CI — отдельно по точному SHA.

[PR #41](https://github.com/ser121/ksusha-jarvis-/pull/41), commit b1ad0ae:
[CI success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51752036925),
218 Python +64 JS.

## Интеграционный аудит и точный Docker-кандидат

[Аудит 11 направлений](READINESS_AUDIT.md), измеряемая шкала готовности
кода отдельно от интеграционной и установленной системы. Доработан
release smoke: побайтово сверяет 13 публичных runtime assets с
чистыми исходниками точного SHA в обеих фазах, в т.ч. SW и WebGL;
регрессия stale/missing/redirect. Изолированная сборка, no deployment.
Полный CI/Docker и артефакт проверять именно для нового коммита.

[PR #42](https://github.com/ser121/ksusha-jarvis-/pull/42), 6f3c9ad:
[стандартный CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51752473304)
и [Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51752473256)
success, 219 Python +64 JS, 13 exact assets/Persistence before/after,
archive reload + verifier. Artifact 17834548848, ZIP SHA256
02ccb6b4672f3f205fde73d431e1d11411952305d7f777dee7d496d199c55e36,
expires 2027-01-01. No deployment.

## VOICE: SPEAKER VERIFICATION — режим «Только Сергей»

По запросу владельца в голосовом звонке: консервативный pure routing
contract; trusted local calibrated evidence, session/utterance binding,
active, consented, allowed enrollment, single speaker/quality/replay
checks. Result IGNORE/DRAFT_ONLY, никак не auth или разрешение tools.
Шесть unit-тестов на синтетических verdicts, capability false и UI
пометка, SW v15. Модель/регистрация/интеграция не реализованы;
не использованы реальные записи, биометрия, платные API или VPS.

[PR #43](https://github.com/ser121/ksusha-jarvis-/pull/43), e437484:
[CI success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51753175045),
225 Python +64 JS.

## MEMORY — bounded preview pages и реальные агрегаты

Найден unbounded /v2/memory initial PWA load. Новый owner-only
page route: 20 records, 96 KiB wire/stream, projected short previews
до Python, server counts из read snapshot, explicit pagination/omitted,
exact editor отдельно, никакого полного legacy fallback. Карта
считает все server-confirmed active counts без полной памяти на
телефоне; графика не получает тексты/IDs. Abort/cleanup on hidden/
logout/navigation, narrow fallback search. SW v16. Docker smoke
добавляет bounded/auth/preview persistence checks; Docker нового
SHA ещё не запущен. [Контракт](MEMORY_PAGES.md).
Actual Chromium 131 + synthetic loopback, three viewports (390×844,
320×568, 844×390): 60 generated records, category 45 -> pages 20/20/5,
back, separate full edit >4000 chars, exact aggregate counts, no full
legacy requests, clear on leaving. Actual comparison initial payload
for that fixture: legacy 493266 bytes; bounded 16349 bytes (96.7%
smaller; not a universal compression estimate). No live iPhone/VPS.

[PR #44](https://github.com/ser121/ksusha-jarvis-/pull/44), 788125e:
[CI success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51754083897),
231 Python +68 JS.

## MEMORY — реальная вложенная иерархия backend v2

[Контракт папок](MEMORY_FOLDERS.md): отдельные owner folders/placements
в SQLite, depth≤8/500 folders per profile, normalized unique sibling
names, CAS rename/move/archive(empty only)/assign, transaction+audit,
no content rewrite/deletion. Auth и strict confirm, bounded child/entry
list. Migration только read-only verified v1→new staging copy, v1
capability false, no implicit startup migration or downgrade; backup
verifier признаёт обе схемы, exact table counts+FK+tree semantics.
10 synthetic regressions including source hash, failed DDL rollback,
real HTTP owner scope, backup/export/restore v2, concurrency/CAS.
UI real folders, attachment/files/links и live rollout остаются дальше.
Новое CI отдельно для SHA; никакого VPS изменения.

[PR #45](https://github.com/ser121/ksusha-jarvis-/pull/45), 058931e:
[CI success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51754775342),
241 Python +68 JS.

## INTERFACE — настоящий проводник папок

Отдельный PWA workspace из раздела памяти/категории, v1 capability
disabled без auto migration, v2 breadcrumb и bounded folders/entries
pages, create/rename/move/archive empty, выбор target для folder/item
move, exact owner editor. Каждая мутация — сводка + отдельное
подтверждение, CAS и проверенный результат, отказ/неопределённость
без auto retry, cleanup/abort на hidden/exit/logout. Добавлены
folder-browser.js, SW v17, 14 exact runtime assets в release smoke.
8 новых JS regression tests (strict response, explicit confirm,
disabled v1, stale response, failed read refresh, cycle, result check).
Никакого реального v2 rollout или данных владельца.
Actual Chromium 131 loopback 390×844, 320×568, 844×390 on a synthetic
new v2 copy: create/rename/nested navigation, move record twice,
move folder, archive empty, full original edit, exit cleanup; all
mutations explicit confirm:true, no folder request before open.
Private screenshots generated. Actual iPhone and live VPS untested.

[PR #46](https://github.com/ser121/ksusha-jarvis-/pull/46), fcd830d:
[CI success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51755313165),
241 Python +76 JS.

## AGENT: внутренние напоминания и bounded local runner

По разговору владельца: [напоминания](AGENT_REMINDERS.md) внутри
K-01, старые Notes не менялись. Explicit confirmed POST, text/time
bounds/timezone, local reminder task queues and persists, future
не запускается, due result only in_app, cancel status; bounded read list
и UI confirmation с локальным/UTC временем, next-due refresh only while
Work visible, cleanup and no auto retry. Opt-in bounded --poll runner,
one task/tick, duration/tick bounds/deadline/stop, no auto deployment,
no external notifications. 8 new Python, 6 JS regressions, SW v18,
15 exact runtime assets, release smoke future reminder persists.
Actual Chromium 131 synthetic three mobile viewports: create explicit
confirm, Moscow local→UTC, cancel preserved, no extra notification,
actual local persistence and exit cleanup. Real iPhone push, Siri,
voice intent and permanent worker unimplemented.

[PR #47](https://github.com/ser121/ksusha-jarvis-/pull/47), b6c0369:
[CI success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51756058497),
249 Python +82 JS.

## RELEASE — актуальный интеграционный кандидат v1 + v2

Disposable runner: прежний v1 Docker smoke/recreate, bounded preview и
future reminder persistence, затем явная staging migration в новую
v2 SQLite копию внутри синтетического volume. V2 HTTP folder smoke
до/после recreate: auth, create+nest, cycle/CAS/placement, empty archive,
точная неизменённая версия исходной записи. V2 memory+AGENT backup/restore
в новые каталоги внутри ephemeral volume. Format_version 2, strict
v2 check set, verifier сохраняет v1 compatibility. Новая regression
полностью повторяет оба v2 HTTP smoke + recovery локально (без Docker);
CI Docker подтверждать только после exact candidate run.
Обновлён [аудит](READINESS_AUDIT.md): код 69,1% по 11 направлениям;
интеграция и установленная система отдельно. No deployment.

Дополнительно один явно разрешённый bounded worker tick внутри
синтетического контейнера должен быть idle, future reminder не due.
Первый полный regression run выявил несовпадение: synthetic
rehearse_release fixture всё ещё писала manifest format 1 вместе с
новым списком v2 checks. Верификатор правильно отказал; сценарии
rollback блокировались раньше нужной проверки. Исправлен fixture
на format 2, отдельный legacy format 1 test сохранён. Затем
повторный полный тест (результат CI по точному SHA).

Фактическая проверка exact SHA 3098bc68aff5c09855446be2e4df6c57c30607db:
[PR #48](https://github.com/ser121/ksusha-jarvis-/pull/48),
[CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51756476000)
и [Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51756475938)
success, 251 Python + 82 JS = 333 теста; v1/v2 staging/recreate,
worker idle, memory+AGENT backup/restore, archive verifier passed.
Рабочий VPS и main не изменены.

## AVATAR — нейтральный встроенный GLB

Добавлены воспроизводимый fixture, bounded WebGL decoder/renderer,
выбор режима, lifecycle, context-loss fallback и regression tests.
Реальный GLB 11 392 bytes/880 triangles, один draw call; не внешний
вид Ксюши, не rigged model. Локальный Chromium 131 software WebGL
в трёх размерах, orbit/zoom, real CDP touch drag/pinch, immersive,
fallback, отсутствие постоянного render loop и дополнительных запросов.
Не проверено на физическом iPhone, батарея и реальная модель.
Release smoke расширен до 17 точных static assets, Docker для этого
коммита ещё предстоит проверить.


Exact [PR #49](https://github.com/ser121/ksusha-jarvis-/pull/49)
1682fac648655a0a90e989a2aed1da9e96a1629c:
[CI success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51757210082),
252 Python +86 JS = 338, 17 runtime assets. Docker нового SHA не запускался.

## NEURAL + MEMORY — переход из области к реальным вложенным папкам

Опциональный category в существующих GET: owner-scoped active counts,
реальные предки matching leaves, bounded page, category attestation,
никакого изменения схемы/contents. Из 2D/3D области по явной кнопке —
scope breadcrumb, nested path, real exact editor. Структурные мутации
только после явного переключения на весь проводник; old API, неправильный
тип и stale scope не раскрывают broad list. Устранена устаревшая подсказка
UI о несуществующих папках. Local Chromium 131 три viewport, mixed
synthetic records, вложенность и scope-to-full; no folder POST в
отфильтрованном режиме, v1 честно недоступен. Расширен existing release
smoke с category projection до/после recreate; CI/Docker по точному SHA
подтверждаются отдельно. Файлы, связи и 3D-внутренние узлы ещё не готовы.

Первый полный JS regression обнаружил устаревшее ожидание SW cache v19
после bump v20: v19 правильно удалялся, тест ещё считал его текущим.
Обновлён fixture, проверены сохранение v20 и непрехват scoped GET private API.


Exact [PR #50](https://github.com/ser121/ksusha-jarvis-/pull/50)
e1a3056714050ba5b534df789e6331742136553a:
[CI success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51757934317),
255 Python +90 JS = 345; 17 assets; Docker нового SHA не подтверждён.

## MEMORY — фактические подтверждённые межзаписные связи v3

Отдельная new-only v2→v3 staging migration (source read-only);
обычный startup не мигрирует, старые v1/v2 совместимы,
папочный API сохраняется на v3. Симметричная owner-scoped relation
с уникальной парой/composite FK, no inference, active/archived,
CAS archive/restore, 2000 owner limit including archive, bounded
20 rows/96 KiB, строгий 4 KiB HTTP JSON/confirm и no-store.
Архив endpoint скрывает, но не удаляет relation; restore требует
активные записи. Backup verifier v3 checks indexes, uniqueness, FK,
canonical pair/revision parity, unchanged source; v3+AGENT synthetic
export/restore. Mutation/backup/HTTP tests прошли локально, CI точного
SHA отдельно. Записи/versions/placement не меняются. UI/3D links,
attachments и Docker v3 остаются открытыми задачами.


Exact [PR #51](https://github.com/ser121/ksusha-jarvis-/pull/51)
afa2a86cfd4c23bf74be7c8959c8707ec6f63d2b:
[CI success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51761933641),
265 Python +90 JS = 355; Docker нового SHA не подтверждён.

## MEMORY — PWA связанных записей v3

Отдельный интерфейс из exact owner editor. Explicit capability read;
v1/v2 unavailable без миграции. Bounded active/archive pages с точным
attested scope, canonical pair, counterpart, revisions, uniqueness;
выбор цели из bounded owner page, self исключён, тип и preview.
Только явный confirm; archive/restore exact CAS. Ошибка/неподтверждённый
результат требует ручного refresh; не повторять POST. Переход на exact
counterpart editor; смена record/view/folder scope/hidden/logout
сбрасывает состояние; SW v21 только статические assets.
Локально: 265 Python +99 JS = 364; 18 runtime assets. Реальный
Chromium 131 + loopback HTTP синтетическая v3: 390×844, 320×568,
844×390, create/archive/restore, exact navigation, cleanup,
ровно 3 POST. v1 unavailable 390×844. Не реальный Safari/iPhone,
не Docker нового SHA. Вложения, фактическое 3D представление связей
и новый Docker candidate остаются открытыми задачами.


Exact [PR #52](https://github.com/ser121/ksusha-jarvis-/pull/52)
5a485885f02ed9e24dd32599ca53f90749684ac8:
[CI success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51765774954),
265 Python +99 JS = 364, 18 assets, Docker этого SHA не подтверждён.

## SERVER — интеграционный кандидат v3 с проверкой реального восстановленного снимка

Дополнены v1/v2 unavailable checks; v3 staged copy только из synthetic
v2 в новый path; v3 folder/category/placement/read-only original revision,
две явные симметричные пары, одна active revision 2 и одна archived
revision 1, CAS/ACL/invalid confirm/duplicate/self и exact counterpart.
Проверяются оригинальный legacy record, edit, placement, AGENT queue,
queued future reminder, digest точной синтетической фикстуры
before/after и новый restored v3+AGENT boot. Restore использует
новую сессию; никакой повтор task. SHA исходных v1/v2 файлов и непустых
WAL/journal сохраняются. Первый локальный regression обнаружил
служебный пустой WAL, создаваемый при SQLite read-only access;
fingerprint теперь нормализует только absent/empty sidecar, но не
изменение main DB или непустого journal. Повторный локальный regression
включая реальную копию/restore прошёл; manifest format 3 со строгим
legacy V1/V2 verify и synthetic rollback rehearsal.
Docker exact SHA подтверждается только результатом runner; не deploy.

Exact [PR #53](https://github.com/ser121/ksusha-jarvis-/pull/53)
2f90606c9a1bc7647501d43904a6469a80672f7e:
[CI success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51769311311)
и [Docker success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51769311364),
267 Python +99 JS = 366; 18 exact assets; v1/v2→v3 synthetic copy,
v3 recreate and independent restored v3+AGENT snapshot exact digest match,
archive/reload/hash verifier. Только runner.

## MEMORY — staged v4 opaque attachment storage

Добавлены explicit new-copy staging, owner/item FK, подтверждение,
2 MiB/file, 20 MiB/200 entries per owner включая архив, SHA-256, CAS,
нормализованные имена, базовые envelope checks (без malware scanning).
Metadata page без BLOB, отдельное exact owner read, inactive parent hides
bytes, архив/restore, транзакционный quota/duplicate, без HTTP upload,
UI, внешнего provider или реальных данных. Synthetic v4+AGENT export/verify/
restore и отказ повреждённого digest/FK/revision/schema проверяются тестами.
См. [MEMORY_ATTACHMENTS](MEMORY_ATTACHMENTS.md).

Exact [PR #54](https://github.com/ser121/ksusha-jarvis-/pull/54)
43defb1051f5ba6ca3e1bed7d21a3c08c3bf48e5:
[CI success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51773010629),
277 Python +99 JS=376, 18 assets. v4 synthetic store and restore, без нового Docker.

## MEMORY — закрытый HTTP attachment API

Owner-authenticated capability, bounded metadata list, upload canonical base64
с explicit confirm/size/SHA256, 2 MiB raw и hard streaming cap до decode,
2 upload slots per process, 120s body timeout; exact opaque download
octet-stream/attachment/nosniff/no-store и CAS archive/restore. Auth до чтения
request body, strict JSON, ошибки без содержимого. Проверки loopback HTTP
на синтетических файлах; service worker не кэширует private routes.
Реальные файлы, PWA picker, exact v4 Docker и VPS не использовались.

Exact [PR #55](https://github.com/ser121/ksusha-jarvis-/pull/55)
2fc01b0bceadab4fc963ba15a8fa76660b625a6d:
[CI success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51776694677),
285 Python +99 JS=384, 18 assets. Закрытый synthetic HTTP, не новый Docker.

## MEMORY — PWA вложений

Отдельная панель внутри exact owner record editor, проверенные capability/
scoped metadata pages, выбор файла локально без чтения/отправки до confirm,
2 МиБ UTF-8 TXT/PDF/JPEG/PNG, Web Crypto SHA-256, canonical base64, exact
mutation attestation и CAS archive/restore. Download только явный и inert,
проверка длины, digest и headers, short-lived blob URL; cleanup на view/
record/folder/hidden/logout, без preview/cache/real files. Chromium 131
actual loopback synthetic upload/download exact bytes, CAS archive/restore,
cleanup 3 viewport sizes (390×844/320×568/844×390); v1 unavailable.
SW v22, 19 exact assets. Не физический Safari/iPhone, не Docker этого SHA.

Exact [PR #56](https://github.com/ser121/ksusha-jarvis-/pull/56)
08f174422537060a726daa49a3d6a81157581ab2:
[CI success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51780247946),
285 Python +107 JS=392, 19 assets. Chromium synthetic tests на трёх
viewport sizes, физический iPhone и Docker этого SHA не проверены.

## Интеграционный кандидат MEMORY v4

Расширен disposable Docker smoke и manifest format 4: v1–3 refusal без
неявной migration, v4 staging из v3, synthetic active TXT и archived PNG,
strict metadata/auth/confirm/digest/CAS, exact opaque download, сохранение
после recreate и независимого v4+AGENT backup/restore boot. На восстановленной
копии дополнительно подтверждается явное восстановление PNG и точные байты.
Прежние v3 fixture digest и fingerprints источников v1–3 сохраняются.
Добавлена реальная loopback HTTP регрессия в локальный/CI набор, старые
форматы verifier остаются строгими. Docker результат фиксируется в PR
только после точного запуска; рабочий VPS/main не изменяются.

Первый [Docker run #57](https://github.com/ser121/ksusha-jarvis-/actions/runs/51783815930)
собрал образ и прошёл v1/v2/v3-before, но v3 legacy capability smoke начал
login раньше готовности нового контейнера (connection reset). Исправлено:
перед login bounded read-only health wait, без повтора login/mutations;
добавлена проверка, что при неготовности login не вызывается. Новый exact
Docker run требуется отдельно.

Exact [PR #57](https://github.com/ser121/ksusha-jarvis-/pull/57)
c0a984ecd9e1a5047777098c2577068a43f9235f:
[CI success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51784055134)
и [Docker success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51784055139),
286 Python +107 JS=393, 19 exact assets. Первый Docker запуск выявил
race readiness перед login; второй исправил и повторно проверил. v4
synthetic TXT и archived PNG, v1/v2/v3 source fingerprints, exact fixture
digest before/recreate/restored, v4+AGENT backup/restore и PNG bytes.
Никакой установки, code rubric 69.1%, интеграция 4/5=80%, live неизвестна.

## AGENT — staged controls

Отдельное staging AGENT v2 из legacy, read-only snapshot в новый файл,
старый worker не может писать через legacy view. Priority 0..2, pause/resume
queued CAS с explicit confirm и strict типами (без изменения running задач),
claim учитывает due/paused, стабильный порядок/aging один час; due reminders
в верхнем tier, без изменения reminder delivery. Bundle format 3 для AGENT
v2, legacy format 1/2 остаются совместимы, verifier strict и exact restore.
HTTP принимает только прежние поля schedule, list/run-one видят staged
состояние; control mutation route отсутствует. Синтетические тесты storage,
гонок, legacy guard, actual HTTP, recovery. Зависимости и UI — следующие
этапы; новый точный Docker пока не проведён.

Exact [PR #58](https://github.com/ser121/ksusha-jarvis-/pull/58)
5c9f6cf61f3f71a32e80ef129a1c4c4207b57426:
[CI success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51787460333),
296 Python +107 JS=403, 19 exact assets; local same. Staged AGENT v2 controls,
legacy writer guard, CAS и очередь, exact backup/restore. Docker остаётся #57.

## AGENT — зависимости задач (staged v3)

Отдельный staged v3 snapshot только из v2; writable table переименована
для защиты от старого v2 SQL, legacy guard read-only. Bounded DAG до 8 на
задачу и 1000 всего, только локальные clock.now/memory.search_count, strict
UUID/CAS/explicit confirm, полный набор меняется только у paused queued.
Claim gate требует все predecessors succeeded; waiting/blocked metadata;
failed/cancelled не вызывают retry или bypass. Cycle/orphan/unknown/oversize
fail closed, concurrent resume/CAS/claim и corrupt graph проверены.
Владелец может отдельно заменить набор после pause и возобновить по новой
revision. Actual HTTP list/run-one synthetic тесты без нового mutation
route; manifest format4 для AGENT v3 и точный MEMORY v4+AGENT v3 restore,
старые форматы 1–3. UI/API mutation и Docker exact head отдельно.

## AGENT — защищённый HTTP управления существующими задачами

[PR #59](https://github.com/ser121/ksusha-jarvis-/pull/59) exact
f95b35c81d777194b3128cbc606e89da16d2a941:
[CI success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51791205799),
307 Python +107 JS=414. Последняя точная Docker сборка пока #57.

Новая ветка: [контракт](AGENT_CONTROL_HTTP.md) capabilities для v0/v2/v3,
metadata-only GET, 20 candidate records/cursor и exact paused target
revision, strict 4KiB UTF-8 JSON confirm CAS для priority/pause/dependencies,
auth-before-body, timeout, no-store, sanitized errors. Никаких аргументов,
результатов или чужих данных в ответе. Ошибки stored schema/graph/payload
и stale/no-op/cycle отклоняются; отдельное resume, без запуска worker.
Исходные synthetic v0/v2 остаются byte-identical; loopback token/cookie,
race и blocked/ready, rollback и bounds. PWA и Docker следующими.

## VOICE — дефект реального браузера исправлен

Базовая [PR #60](https://github.com/ser121/ksusha-jarvis-/pull/60)
ad1a1d092fd55bfb3053556146b50daf63a39628:
[CI success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51795100448),
316 Python +107 JS=423, 19 exact assets. Закрытое управление AGENT прошло
синтетический HTTP; PWA управления и новый Docker отдельно.

В фактическом видео #59 найдена ошибка начала локальной записи на
Chromium, хотя native getUserMedia/MediaRecorder работали. Причина:
незавязанный Window.setTimeout с receiver экземпляра класса, Illegal
invocation. Исправлены default timer wrappers, SW cache v23, strict
receiver unit regression и genuine Chromium synthetic mic smoke на трёх
размерах: запись, decode и playback, discard, release, выход из диалога,
без отправки. Реальные STT/TTS/голос владельца/iPhone не проверены.

[PR #61](https://github.com/ser121/ksusha-jarvis-/pull/61) exact
9a672e5d74607cd2e079e8c1b1f7b764823c75f8:
[CI success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51795562626),
316 Python +108 JS=424; 19 exact assets. Новый Docker не проводился.

## AGENT PWA — приоритет, пауза, зависимости

[Контракт интерфейса](AGENT_CONTROLS_PWA.md). В «Работа» queued tasks
под открытым owner session доступны exact controls; capabilities v0/v2/v3,
metadata-only GET, bounded keyset page до 20 на exact paused target.
Выбор до 8 из реальной страницы/существующего набора, черновик отмечен,
на несохранённом наборе priority/pause/resume блокируются (явный reset).
Отдельные подтверждения, strict revision+1/target/status/priority/paused/
dependency set; после неоднозначного ответа только явная проверка, no
implicit retry. Run/add/cancel выключены при панели; close/nav/hidden/logout
clear/abort. SW v24 и 20 exact runtime assets. Actual Chromium synthetic
v0/v2/v3, 3 mobile sizes, four CAS then 2 explicit runs predecessor → target,
draft cleanup и source unchanged. Новый exact Docker и physical iPhone
отдельно; live changes отсутствуют.

## Интеграционный кандидат AGENT controls + полный аудит
[PR #62](https://github.com/ser121/ksusha-jarvis-/pull/62) exact
dcee7a9d8ccba99de90d007d6481877d267edf7e:
[CI success](https://github.com/ser121/ksusha-jarvis-/actions/runs/51798910676),
316 Python +116 JS=432, 20 exact assets. Новый candidate extends
MEMORY v1–4 legacy smoke, AGENT v0→2→3 explicit copy, v2/v3
exact digest across recreation/restore with MEMORY v4, original
fingerprints, interrupted claim fixture and failed/cancelled dependency
gate, explicit run-one order. Предыдущий v4 digest включал legacy queue;
локальный smoke обнаружил, что с v2/v3 staged это несовместимо.
Добавлен отдельный memory-only read-only digest, исходный mixed digest
сохранён для прошлых ворот. Manifest format5, strict legacy 1–4.
[Полный аудит](MODULE_AUDIT_2026-12-25.md): корректировка 69,1→68,2% по
строгому SECURITY критерию, выявлены P0 generic remote consent/bounds,
следом bounded persistent worker/restart. Установленная система не
измерена. Docker результат сообщать только по exact CI.

Полный локальный suite также выявил старый синтетический rehearsal manifest:
он называл format4, но импортировал актуальный CHECKS format5. Обновлён fixture до
format5, прежние checksets проверяются отдельно. Это только synthetic
rehearsal, не реальная сборка или deploy.

Remote #63 initial Docker [run 51800840130](https://github.com/ser121/ksusha-jarvis-/actions/runs/51800840130):
image built, v1/v2/v3 smoke/recreate/restore passed; v4 CLI failed before
mutating attachments because parser did not register memory-only flag
(AttributeError). Added flag with explicit read-only-after guard, actual
loopback subprocess tests for both CLI modes and dispatch invalid combinations,
no retry of failed mutation and no deployment. New exact candidate retested.

#63 final f3d86e851adaea71054ef9228ffe24ba2b7cf0b2:
[CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51801114557)
и [Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51801114462)
success, 318 Python +116 JS=434, exact 20 assets. v2 digest
5d190f58cf279c8ecbc16649fc1c30feb14ab225bb8b64db1e6f25c77e3db7d6,
v3 08e1c59022b0860adcd30214b88eb756dca68c0919bb4a551282fb5b28e3f055
before/recreate/restored match, sources unchanged.
[Artifact](https://github.com/ser121/ksusha-jarvis-/actions/runs/51801114462/artifacts/17855135548)
56016045 bytes archive ZIP SHA256
ee8be197c7718c5844ddcc212265bca1c6aaca3382d51f9476b287b30a4b4135.
Same-run offline verifier, image reload, no deployment.

## CORE P0 — согласие и сквозные ограничения
Generic remote требует distinct false-default consent/possible charges
и отдельный DB memory opt-in; numeric loopback only exemption, no ambient
proxy, 64KiB request/512 token limit/response caps. Owner-auth-first
strict raw JSON body 64KiB/15s, history<=20, text<=40KiB, no-store.
Bounded owner-only context <=256 projected candidates, skip if off-consent,
remote positive relevance, local fallback; PWA complete recent suffix
wire budget and no current clipping, SW v25. Synthetic/loopback tests;
не вводились реальные ключи и не выполнялись внешние запросы.

## AGENT — постоянный локальный opt-in worker
[Local service](AGENT_LOCAL_SERVICE.md) для существующей v3 очереди
(не создание/миграция), POSIX stable inode lock служебных auto worker,
0600 atomic bounded heartbeat/status, separate success/fail/idle/ticks,
bounded backoff and graceful stop, fail-closed DB/lock/status.
Реальные синтетические subprocess: duplicate refusal, SIGTERM,
SIGKILL/restart eligible queued, interrupted running untouched.
Симметрично защищены SESSION/MEMORY/legacy и sidecar aliases, reconnect
mode=rw не создаёт исчезнувшую базу. Manual run-one сохраняет SQLite
atomic claim; отсутствие heartbeat не разрешает resolve/retry.
Никакой установки, service startup, уведомления OS или VPS.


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


## 25.12.2026 18:36 МСК
[Контрольная точка #76–85](CHECKPOINT_2026-12-25_1836.md): фактические новые CI, изолированное staged v5 исполнение, UI preview, CORE budget и 3D прототипы. Последний verified Docker #80, новый format8 кандидат отдельно; готовность кода, установки и независимости не смешивать.


## 25.12.2026 18:47 МСК
[Контрольная точка #80–90 на 18:45](CHECKPOINT_2026-12-25_1845.md) — описание и отдельные evidence gates. После среза exact CI подтверждены [#88 559](https://github.com/ser121/ksusha-jarvis-/actions/runs/51808913745), [#89 565](https://github.com/ser121/ksusha-jarvis-/actions/runs/51809017025), [#90 569](https://github.com/ser121/ksusha-jarvis-/actions/runs/51809080208). #88 default-off owner HTTP staged-v5, observe/confirmed раздельная активация/разовый run-one exact digest; #89 auth-first bounded VOICE, 15/30s read deadlines, shared cancellation-safe admission; #90 явный локальный анализ амплитуды завершённой synthetic recording (не speaker identity, STT или непрерывный диалог), 27 assets. [#91](https://github.com/ser121/ksusha-jarvis-/pull/91) новый format9 Docker кандидат, added isolated v5 owner HTTP smoke, [CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51809380464) и [Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51809380422) выполняются. [#92](https://github.com/ser121/ksusha-jarvis-/pull/92) — явные owner runtime UI controls, отдельно status/activation/run-one, подтверждение и защита stale state; actual Chromium на 3 размерах с отдельными synthetic staged copies; локально JS155, CI pending. Не auto-run, не автоматический planner, не VPS.

В рубрике A принято обоснованное +10 за второе направление VIRTUAL: нейтральная actual WebGL room toggle с проверенными ресурсными lifecycle тестами #87, отдельный критерий финальной комнаты всё ещё 0. **760/1100 = 69,1% кода**, VIRTUAL 50%, другие модули без повышения. B/C не измерены (0/10 known, 10 unknown каждого); последняя проверенная вспомогательная интеграция #86 4/5=80%, не переносить до exact нового Docker. Ни VPS, ни main, ни реальные данные/права/расходы не менялись. Следующий приоритет: подтвердить #91 Docker/#92 CI, staged runtime metadata reports/notifications, приватное добровольное speaker enrollment и реальные e2e лишь с согласованием. [Требуется участие Сергея](SERGEY_ACTIONS.md).


## 25.12.2026 19:14 МСК
[Контрольная точка #102–109 на 19:12](CHECKPOINT_2026-12-25_1912.md). После среза [#107](https://github.com/ser121/ksusha-jarvis-/pull/107), exact `aebeaf8b0152f9af7eb04a041b51958019357125`: [CI](https://github.com/ser121/ksusha-jarvis-/actions/runs/51812154326) и [Docker](https://github.com/ser121/ksusha-jarvis-/actions/runs/51812154243) SUCCESS 466 Python+168 JS=634 и 9 worker tests отдельно; [artifact17858926825](https://github.com/ser121/ksusha-jarvis-/actions/runs/51812154243/artifacts/17858926825), format12 actual synthetic reviewed chat draft и finite scheduler/stop/restart/no-replay. [#108 CI 637](https://github.com/ser121/ksusha-jarvis-/actions/runs/51812276155): create-only отдельная синтетическая v1 MEMORY SQLite copy, dedicated profile, default owner empty, no merge. [#109 CI 641](https://github.com/ser121/ksusha-jarvis-/actions/runs/51812342127): 470 Python+171 JS, 31 assets, actual neutral 22,032-byte GLB, 880 triangles, two joints / real weighted deformation and 2.4s bounded clip, Chromium 3 sizes. Это только synthetic skeletal prototype, не general importer, полноценная мимика/виземы/реалистичная внешность. #110 pure local text.stats без runtime grant; #111 optional explicit browser-reported local Russian TTS (только localService=true/ru, native headless Chromium no voice, injected synthetic readiness/play/stop; не доказательство реального русского звука). Exact CI #110–111 pending.

Принята точечная корректировка A +10 по AVATAR criterion4 0→½ за actual neutral skeleton/animation #109: AVATAR 50%, общий **770/1100 = 70,0% кода**; остальные оценки прежние. Финальная модель/полный rig/мимика/visemes и фактический iPhone не начислены, B/C по-прежнему не измерены (0/10 known, 10 unknown каждого), latest auxiliary integration #107 4/5. Рабочие данные, VPS/main, затраты и доступы не изменены. Следующий этап: format13 isolated synthetic MEMORY stage+backup/restore отдельно от реальной истории, optional local voice/TOOLS testing; внешняя модель, денежный лимит, реальный перенос и iPhone только с отдельным согласием. [Требуется участие Сергея](SERGEY_ACTIONS.md).


## 25.12.2026 19:36 МСК

[Текущая проверенная контрольная точка #113–123](CHECKPOINT_2026-12-25_1936.md).
#120 exact CI/Docker SUCCESS 673 + 9 worker checks; format14, 33 exact static assets.
Исправлена локальная offline-logout privacy issue, проверены локальный русский
reminder draft и изолированное сопоставление памяти. #121–123 отдельные draft PR
с local diagnostic, private provenance ledger и bounded receipt draft; combined
candidate проходит отдельные проверки. A 70,0%, B/C не измерены.
Не устанавливать на VPS, не менять main, не использовать реальные данные/провайдеры
до отдельных согласований. [Требуется участие Сергея](SERGEY_ACTIONS.md).

## 26.12.2026 — следующая разработка

[#125 remains frozen](NEXT_RELEASE_2026-12-26.md): portable non-private
CORE style, real mobile VOICE stop/exclusivity fix, restricted offline
static project starter + create-only revisions, local WORK draft/export,
and network-none staging template. Exact independent integration
verification pending. Code rubric remains 70%; installed/independent
unknown. No publication, real user-data transfer, paid requests, main
merge, or VPS modification.

## 26.12.2026 01:10 МСК

[New work after verified #126](CHECKPOINT_2026-12-26_0110.md): CORE
failure UX and manual restore; explicit pending memory creation with
fresh-review recovery of uncertain response; real isolated offline
terminal acknowledgement persisted across subprocesses. No retry,
delivery, overwrite of any real data, API expansion or deployment.
Current separate candidate tests pending. Stable #125 unchanged.
