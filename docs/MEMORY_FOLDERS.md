# MEMORY — настоящие папки (schema v2, первый backend-этап)

Прежние шесть областей мозга остаются типами записей и счётчиками.
Добавлена независимая реальная owner-scoped иерархия папок и
размещение существующих записей внутри неё. Она не подменяет тип,
содержимое или историю MEMORY, и не представляет фиктивные данные
как реальные. Добавлен PWA-проводник реальных папок с отдельным capability check,
работающий на подготовленной v2 копии. Из карты/категории доступен
переход к проводнику; типы и дерево папок пока не являются одной
иерархией. Файлы и явные межзаписные связи — следующие этапы.

## Миграция только в отдельную новую копию

Обычное приложение/HTTP не мигрирует v1. На v1 capability
`GET /v2/memory/folders/capabilities` под auth возвращает
`enabled:false,migration_required:true`, folder API unavailable.
Только после отдельного согласования реальной инвентаризации, backup,
остановки записей и плана отката — на **новом staging-пути**:

```bash
python -m memory.folders --source /safe/verified/v1.sqlite3 \
    --staging /safe/test/v2-new.sqlite3
```

Команда открывает источник read-only, проверяет v1 snapshot, создаёт
новый файл 0600 через SQLite online backup (не overwrite), затем
транзакционно добавляет два tables/indexes + schema user_version 2.
Отказ при существующем target/sidecars, том же пути, неверном schema
или ошибке DDL. Не изменяет исходные записи или версии; сверяются
row counts до/после и пустые новые таблицы. При сбое новый staged
файл может остаться как v1 копия для проверки; исходный не меняется.
На v2 обычный startup **не понижает version** и не создаёт
отсутствующие folder tables. Неизвестный schema/несовпадающий набор
таблиц отклоняется. Не запускать старый image поверх v2 storage:
откат только по separately approved плану с сохранённой v1 копией.

`memory.recovery` и `MemoryStore.verify_backup` сохраняют поддержку
полных v1 снимков и явно проверяют v2 tables, exact row counts,
SQLite integrity/FK, папочную семантику (циклы, owner/parent,
depth, active ancestor, normalized sibling names, placements).
Снимок v2 включает обе дополнительные таблицы. Версия MEMORY SQLite
schema (1/2) отличается от версии recovery bundle (1/2 с optional AGENT).
При staging и rollback не удалять существующие пользовательские данные.

## Структура

- `memory_folders`: UUID, owner profile, nullable parent, name +
  canonical Unicode NFKC/casefold key, active/archived, revision,
  timestamps. Уникальность активных имён среди siblings. До 500 папок
  на owner (включая архив), depth ≤8, проверка всего дерева при move,
  запрет self/descendant/cross-owner и active→archived.
- `memory_folder_items`: одна placement на существующую запись,
  composite FK к owner и item/folder, nullable folder_id = корень,
  revision, timestamps. Назначение/перемещение не меняет content,
  item version, тип или статус записи. Root placement сохраняется
  после move, не удаляется. Active item only; чужая запись/папка
  не доступны. Архивируется только папка без активных дочерних папок
  и **без placements**, включая archived records, чтобы ничего
  не скрыть/не потерять; непустая папка явно блокируется.
- Mutations transaction BEGIN IMMEDIATE + expected revision CAS
  (rename/move/archive/placement); no-op не повышает ревизию.
  Audit owner/action/entity/placement-or-folder revision и parent
  ID без исходных текстов. При конфликте — 409 без изменений.
- Бounded child/entry pages (20 rows, offset max 100000,
  explicit scanned/omitted/next/cap), имена и записи представлены
  short title/id/type/revision; никакого полного content JSON.

## HTTP (только owner auth, no-store)

- GET `/v2/memory/folders/capabilities`
- GET `/v2/memory/folders?parent_id=...` (без parent — корень)
- GET `/v2/memory/folders/{id}`
- GET `/v2/memory/folders/entries?folder_id=...` (без id — записи
  без папки), GET `/v2/memory/folders/placement/{item_id}`
- POST `/v2/memory/folders` name, parent_id, confirm:true
- POST `/v2/memory/folders/{id}/rename` name, expected_revision, confirm:true
- POST `/v2/memory/folders/{id}/move` parent_id (null=root), expected_revision, confirm:true
- POST `/v2/memory/folders/{id}/archive` expected_revision, confirm:true
- POST `/v2/memory/folders/placement` item_id, folder_id (null=root),
  expected_revision, confirm:true

No caller profile IDs; auth is fixed server-side, strict requests
forbid extra fields. No external calls, no upload, no deletion.

## PWA-проводник

Кнопка «Настоящие папки» (и «Перейти к папкам» из типа записи)
явно открывает отдельный workspace: сначала capability, на v1 —
честная пометка о staging migration, без дополнительных запросов.
На v2 — breadcrumb корень→папки, независимые bounded child/entry pages,
названия и реальные counts, full existing owner editor. Можно создать,
переименовать, переместить папку или запись в выбранное место,
архивировать пустую папку. Ни одно изменение не выполняется при
выборе кнопки: отдельная видимая сводка + «Подтвердить», revision CAS,
никакого автоматического повторения при неопределённом результате.
Нельзя подготовить move в собственный видимый subtree, сервер
дополнительно проверяет всё дерево. При скрытии/выходе/закрытии/logout
отменяются запросы и очищаются snapshots/selection/confirmation;
отмена не гарантирует отмену уже переданного POST.
После ошибки явное обновление, не auto retry. Кнопки ≥44px и
bounded JSON stream до 96 KiB. Не загружает реальные папки автоматически
в карту мозга, не имитирует вложения.

## Что проверено

Синтетическая v1→new v2 copy, source SHA неизменен, отказ на существующем
target, DDL failure rollback/copy v1, startup сохраняет version,
вложенность, casefold duplicates, cycle/depth, owner ACL, concurrent
CAS, no-op, empty-only archive, placement move/null, неизменность
полного MEMORY item, bounded list, v2 manifest export/restore,
semantic verifier rejects damaged tree, actual HTTP v1 disabled
и v2 auth/confirm/owner/CAS. Реальный VPS не открывался,
staging user data и фактический iPhone ещё не проверены.
