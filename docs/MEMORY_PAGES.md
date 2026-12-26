# MEMORY — ограниченная загрузка и мобильная карта

25.12.2026. Проблема: старый PWA GET /v2/memory возвращал все строки,
полный content/metadata, хотя интерфейс показывал лишь первые 100 и
карта ограничивалась 1500 уже после загрузки. На медленной сети и
при росте памяти это лишний трафик и память браузера.

## Новый контракт, отдельный от совместимого legacy API

`GET /v2/memory/page?folder=all&offset=0&limit=20`
- Auth и owner profile определяются сервером как прежде, никаких
  запросов чужих профилей; только active, без shared/archived.
- Folder = all / people / projects / tasks / ideas / knowledge / notes
  (сопоставление существующих item_type; это не вложенные папки).
  Число строк 1–20, offset 0–100000; каждый запрос — единый SQLite
  read snapshot с total_active, counts по семи типам, page_total,
  scanned, omitted, next_offset, pagination_limited.
- Детерминированный ORDER importance DESC, updated_at DESC, id.
  Offset pages не образуют неизменяемый snapshot между запросами:
  при изменении данных нажать «Обновить память». Не скрывать
  предел страниц; ranked search остаётся доступен.
- SQLite сразу выбирает только ограниченную проекцию (название 160
  code points, key 80, JSON preview 320, validity 64 bytes, bounded ID).
  Полные metadata/source/документ/файл не передаются. Короткое
  строковое JSON-значение отображается как текст; иначе bounded
  JSON preview как plain text. Явный preview_truncated; не выдавать
  сокращение за полный исходник. Invalid historical ID/oversize
  projection не показывается, но включена в счётчик omitted.
- Canonical JSON, максимум 96 KiB реального тела, отдельная проверка
  wire budget/owner scope; no-store. UI читает response stream,
  считает bytes, декодирует strict UTF-8, проверяет schema,
  scope/counts/pages/IDs/preview length. При проблеме — ошибка,
  никакого fallback к полному legacy API. Редактирование всё ещё
  отдельное полное bounded owner GET + CAS revision.
- PWA загружает только первую preview page; при неполном общем
  ответе выбор категории запрашивает её страницу, Далее/Назад
  — явные действия, сохраняется только текущая страница. Если
  небольшой весь список помещается в одну page без omissions,
  категория открывается без повторного запроса.
- Карта/скопления используют подтверждённые server counts из
  того же snapshot, отдельно показывается число предпросмотров.
  Цвет подсветки поиска по-прежнему только по реальному ranked
  response, подтверждённый save highlight только когда запись
  реально возвращена. В графике нет содержимого и IDs.
  Локальный поиск при отказе сервера — только в коротких
  предпросмотрах текущей страницы, явно неполный.
- При выходе/скрытии/отзыве сессии данные страницы и состояние
  графики очищаются; in-flight page abort + generation guard.
  При возвращении — новый bounded request. Нет фоновой догрузки.
- Старые /v2/memory и legacy endpoints не изменены для
  совместимости; PWA больше не вызывает полный endpoint. Их
  отдельное ограничение/депрекация после проверки клиентов.
  Counts/sort остаются SQLite queries (не гарантируют предел CPU
  на очень большой БД; отдельные нагрузочные тесты/план индексов).

Проверки: unit+HTTP synthetic owner/shared/archived, invalid
offset/limit/ID/UTF-8/bytes, omitted and paging, exact original
сохранён и открывается отдельным editor, JS fake DOM/stream
(overflow, abort, real counts, no legacy request). Docker smoke
теперь сверяет авторизацию, bound и persistence saved preview
до/после recreate; новый Docker-кандидат проверяется отдельно.
