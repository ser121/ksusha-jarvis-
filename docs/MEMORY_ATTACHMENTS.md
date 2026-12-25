# MEMORY — закрытые вложения (staged v4)

**Статус:** только локальный backend storage и synthetic verification. Маршрутов
загрузки/скачивания, интерфейса и реальных пользовательских файлов пока нет.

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

Отдельная задача: owner-authorized bounded HTTP upload/download с подтверждением,
строгим stream limit до декодирования; download только attachment,
application/octet-stream + no-sniff + no-store. Не отображать inline, не
использовать remote URLs. Затем PWA/PDF/photo filename picker, ручной download,
archive/restore и exact Docker smoke/backup/restore. Перед использованием
реальных данных требуется отдельное решение о защите базы и резервных копий,
политике проверки файлов, доступном диске и согласованной миграции.
