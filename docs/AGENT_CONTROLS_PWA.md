# AGENT — мобильное управление очередью

Вкладка «Работа», рядом с queued задачами `clock.now` и
`memory.search_count` — кнопка «Управлять». Отдельная панель
запрашивает [owner-only HTTP](AGENT_CONTROL_HTTP.md) capabilities
и точные metadata выбранной задачи, а не использует аргументы или
результаты общей очереди для изменения. Legacy v0 честно недоступна,
v2 поддерживает priority/pause, v3 дополнительно зависимости. Никаких
автоматических миграций, новых прав, включения worker или внешних действий.

- Статус задачи, локальный срок (часы устройства), priority, pause,
  revision, сохранённый graph status и набор предшественников видны
  отдельно. Failed/cancelled dependency блокирует, waiting не означает
  что worker запущен. Terminal task не меняется.
- Priority и pause/resume подтверждаются отдельным действием.
  Сначала «Изменить приоритет» либо «Приостановить/Возобновить», затем
  «Подтвердить». Состояние до подтверждения остаётся прежним.
- В staged v3 у paused queued задачи можно выбрать **до 8** предшественников
  из фактической страницы (до 20, canonical UUID cursor, exact target
  id/control_revision и scope). Выбор сохраняется между страницами.
  Уже сохранённый набор доступен для удаления из черновика.
  Нельзя вводить произвольный ID или автоматически подобрать задачу.
  Черновик явно помечен как несохранённый; пока он отличается от сохранённого
  набора, кнопки priority/resume отключены. Можно явно сбросить черновик.
- «Проверить новый набор» → явное подтверждение **полной** замены.
  Сервер подтверждает exact CAS revision+1, scope, tool, due, priority,
  pause, status и полный набор. Циклы, stale и конфликт проверяет сервер.
  Задача остаётся приостановленной. Resume отдельно и явно.
- Run-one, добавление и отмена очереди заблокированы при открытой панели;
  закрытие/навигация/refresh/task switch/hidden/logout очищают DOM и
  abort запросов. При неподтверждённом результате mutation не повторяется:
  возможное сохранение требует явной проверки метаданных. Нет авто-run.
- Ответы строго проверяются по полям, допустимым состояниям, UUID,
  revision и cursor, wire ограничен 4 KiB metadata / 24 KiB candidate.
  Не показывать аргументы/результаты в панели, не сохранять private cache.
  SW shell v24, runtime asset agent-controls.js; API/данные не кэшируются.

Проверено синтетически: strict Node tests, actual owner cookie loopback
в Chromium 390×844, 320×568, 844×390. В v0 отказ без изменений, v2
priority/pause без dependency UI, v3 два candidate page, 4 отдельных
подтверждения (priority/pause/dependencies/resume), затем 2 явных run-one
в порядке predecessor → dependent. До подтверждения POST отсутствует,
черновик при уходе/hidden/logout не сохраняется. Исходные v0/v2
fingerprints неизменны. Physical iPhone/Safari, exact Docker и постоянный
runner отдельно. Запуск на VPS не согласован и не производился.

Локальный опциональный тест:
`python scripts/agent_controls_browser_smoke.py --chromium /path/to/chromium`.
