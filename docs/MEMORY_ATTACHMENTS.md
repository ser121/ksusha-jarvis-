# MEMORY — закрытые вложения (staged v4)

**Статус:** staged v4 backend, owner-authorized HTTP и PWA редактора записи. Проверка только на синтетических файлах; реального Safari/iPhone, файлов владельца и нового Docker пока нет.

- v1–v3 работают без неявного повышения версии. v4 явно создаётся в новый
  staging-файл из исходного v3 (read-only SQLite snapshot). Не запускать на VPS.
- SQLite BLOB вместе с owner/item FK, filename, media type, размером, SHA-256,
  статусом и CAS revision. Общая атомарная транзакция с audit без содержимого.
- Только активная запись этого владельца, явное подтверждение (boolean true),
  2 MiB на файл, 20 MiB и 200 вложений на владельца, включая архивные.
  Одно и то же содержимое в одной записи не добавляется повторно: restore.
- Нормализованные имена, без пути и управляющих символов; только PDF, JPEG,
  PNG, простой UTF-8 text. Проверяются размер, расширение и базовый envelope
  (сигнатура/окончание), **не** внутренние структуры, безопасность или вирусы.
  Вложения непрозрачны, не исполняются, не индексируются в модель и не
  отправляются наружу. Хранение SQLite не означает шифрование at rest.
- Метаданные выдаются страницами максимум 20, тело читается отдельно по
  точному owner/id только у active attachment к active record, проверяется
  SHA-256. Архив сохраняет байты; восстановление требует CAS и активную запись.
- Backup verifier проверяет schema/FK/unique index, scope, лимиты, размер,
  digest, revision parity и базовый envelope, включая архив. Synthetic
  v4+AGENT bundle проверяется до/после восстановления в отдельный каталог.

## Только synthetic staging
```sh
python -m memory.attachments --source /tmp/synthetic-v3.sqlite3 --staging /tmp/new-synthetic-v4.sqlite3
```

Следующий этап: exact Docker v4 smoke/backup/restore и отдельная согласованная проверка физического iPhone. Перед использованием
реальных данных требуется отдельное решение о защите базы и резервных копий,
политике проверки файлов, доступном диске и согласованной миграции.

## HTTP (авторизованный owner, только v4)

Все пути под `/v2/memory/attachments`, не кэшируются. Существующий API key
или текущая защищённая сессия; owner только из конфигурации сервера.

| Метод / путь | Контракт |
|---|---|
| GET /capabilities | enabled, migration_required, max_file_bytes, max_owner_bytes, max_owner_attachments. v1–3 не изменяются. |
| GET /?item_id=...&status=active&offset=0&limit=20 | bounded metadata page, exact item scope, без байтов. |
| POST / | JSON: item_id, filename, media_type, size, sha256 (lowercase hex), contents_base64 (canonical standard base64), confirm:true. |
| GET /{id}/download | Только active attachment у active owner record; application/octet-stream, attachment + RFC5987 filename, nosniff, no-store, Content-Length и X-Content-SHA256. |
| POST /{id}/archive или /restore | JSON: expected_revision, confirm:true; точный CAS, restore только к active record. |

Auth до чтения тела; 2 MiB raw, encoded limit 4*ceil(2MiB/3)+4096
request bytes (включая JSON), actual streaming cap независимо от Content-Length,
120 секунд на тело, максимум 2 upload в одном процессе, без request compression.
Строгий UTF-8/JSON без duplicate keys, type coercion и дополнительных полей;
size и SHA-256 сравниваются с декодированными байтами. Невалидные ответы
не возвращают содержимое/filename; 401/404/409/413/415/422/429/503,
408 на stream timeout. Не повторять мутацию автоматически после
неопределённого ответа — перечитать metadata. Нет inline render, URL fetch,
provider transmission, выдачи общего каталога или публичных ссылок.
Это не malware scan или проверка внутреннего формата, не encryption at rest.
Фактические тесты на loopback HTTP и временной SQLite: токен/cookie,
отказ неавторизованной и чужой записи, exact bytes/headers, stream без
Content-Length, quota включая archived, stale CAS, corrupt download, timeout.

## PWA: файлы внутри точной записи

Из редактора конкретной записи открывается раздел «Вложения». Capability
проверяется первым: на v1–3 честное сообщение, без fallback и миграции.
Страницы по 20 метаданных, строгая проверка item_id/status/UUID/name/size/hash,
revision parity и уникальности. Активные / архив / обновить / переход страниц.

Локальный файловый picker — PDF/JPEG/PNG/TXT, 2 МиБ. Выбор **не** читает
содержимое и не отправляет его; только отдельное подтверждение запускает
arrayBuffer + Web Crypto SHA-256 + canonical base64. Пустой MIME выводится
только из allowlisted расширения; сервер проверяет базовый envelope.
Скачивание только по явной кнопке, через fetch no-store: сверяются
octet-stream, attachment filename, nosniff, no-store, Content-Length,
SHA-256 и фактические байты под жёстким лимитом. Браузеру передаётся
inert Blob URL, который удаляется через 10 секунд или при закрытии/навигации.
При отсутствии secure Web Crypto загрузка и скачивание отключены.
Архив/restore подтверждают видимую точную CAS-версию; неопределённый ответ
блокирует повтор до ручного обновления. Смена записи/раздела/папки,
скрытие страницы и logout сбрасывают метаданные, файловый выбор,
черновики и URL, отменяют контроллеры. Уже переданная мутация может
завершиться на сервере. Никакого inline preview и private SW cache.

Chromium 131 synthetic loopback, размеры 390×844, 320×568, 844×390:
реальный login/upload (сначала выбор без POST), точное скачивание файла,
архив/restore, очистка при навигации, ровно 3 mutation POST на проход;
v1 unavailable. Это не физический Safari/iPhone; нативный iOS picker,
поведение при скрытии страницы и download требуют отдельного теста.

Опциональный воспроизводимый smoke (уже установленный Playwright +
локальный Chromium; без внешних сервисов и реальных файлов):
```sh
python scripts/attachment_browser_smoke.py --chromium /path/to/chromium
```
