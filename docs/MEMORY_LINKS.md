# MEMORY — подтверждённые межзаписные связи (schema v3)

Это первый backend-инкремент реального графа памяти. Связь создаётся
владельцем между двумя существующими активными записями его профиля,
а не моделью по предполагаемому сходству. Не выводит «мысли» или
вычисления нейросети. UI выбора/показа связей и 3D-линии по фактическим
данным ещё не реализованы; текущие декоративные линии не меняются.

## Миграция и совместимость

По умолчанию новая база остаётся v1. V1→v2 папки уже поддерживаются
отдельным staging-инструментом. Только после согласования backup и
инвентаризации, на отдельной **новой синтетической/staging копии**:

    python -m memory.links --source /safe/verified/v2.sqlite3 --staging /safe/test/v3-new.sqlite3

Исходный v2 открывается read-only, проверяется SQLite integrity/FK и
папочная семантика, snapshot 0600 создаётся exclusively new.
Транзакция добавляет одну таблицу, индексы и user_version=3.
Сверяются все прежние row counts, новые links пусты; не перезаписывает
исходник, существующий target или sidecars (включая symlink).
При DDL-ошибке новая staging копия остаётся v2, исходник неизменен.
Нормальный startup и HTTP **не мигрируют**. V1/v2 backup и restore
сохраняются; v3 поддерживает существующие папки, поиск, CAS editor.
Не открывать v3 старым backend: отдельный rollout/rollback plan с
сохранённым v2 snapshot. Рабочий VPS не изменён.

## Контракт

- memory_links: UUID, profile_id, item_a/item_b (канонически
  отсортированные ASCII path-safe IDs), active/archived, revision,
  created_at/updated_at. Composite FK на обоих endpoints с owner.
- Одна симметричная пара; создание A↔B и B↔A — одна связь.
  Self-link и дубли отклоняются. Циклы между разными записями допустимы:
  это граф отношений, не иерархия папок и не вычислительная сеть.
- Максимум 2000 связей на owner включая архив; 20 строк на страницу,
  offset до 100000; timestamps, row counts, уникальность и индексы,
  FK и revision проверяются read-only backup verifier.
- Изменения атомарны, BEGIN IMMEDIATE; create с уникальной парой;
  archive/restore exact CAS: stale revision или прежний status → 409,
  без удаления. Архив записи скрывает её relation из навигации,
  но не стирает саму связь. Restore связи требует активных endpoints.
- Audit: owner/action/entity ID/revision; не хранит текст записи.
  Контент, тип, версии записей и placements не меняются.
- GET отдаёт только короткий title, type, IDs, status/revision;
  полного текста, файлов, внешних URL, inference или calls to provider нет.
  No-store, bounded request 4096 bytes, response 96 KiB. Auth owner
  определяется на сервере, не из body/query; строгий JSON/boolean,
  отдельное confirm:true, неизвестные поля запрещены.

## HTTP API (v3, owner auth)

- GET /v2/memory/links/capabilities — enabled, migration_required.
  V1/v2: false/true; прочие операции 503 (не implicit migrate).
- GET /v2/memory/links?item_id=...&status=active&offset=0&limit=20
  (status active или archived; exact scope attestation item_id/status).
- POST /v2/memory/links — item_a, item_b, confirm:true.
- POST /v2/memory/links/{id}/archive — expected_revision, confirm:true.
- POST /v2/memory/links/{id}/restore — expected_revision, confirm:true.

## Проверки

Синтетические v1/v2/v3: source checksum, недоступность links на v1/v2,
new-only migration, DDL rollback, symlink sidecar refusal, папки на v3
и неизменность содержимого/версий; symmetric duplicate/self/owner,
graph cycle, concurrent create и CAS, archived endpoints, quota,
pagination; private backup/restore вместе с AGENT, corrupt schema/
FK/revision/index/downgrade rejected. Реальный loopback HTTP:
auth before body, strict JSON duplicate/extra fields/confirmation/
byte limit, scoped previews, no-store, archive/restore. Docker v3 и
UI ещё не подтверждены; никаких реальных пользовательских данных.
