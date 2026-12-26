# AGENT — внутренние напоминания K-01

По разговору владельца 25.12.2026: сохраняем существующие папки Notes
как архив и «Позови Ксюшу» как временный запуск. Основная память,
задачи и напоминания должны жить в K-01. Важные напоминания пока
лучше оставлять в штатных iPhone Reminders.

## Реализовано (локальный режим)

- На странице «Работа» владелец вводит текст и дату/время в часовом
  поясе устройства. Отдельная сводка показывает местное время и UTC,
  затем явное «Подтвердить». Без него API не вызывается; изменение
  черновика сбрасывает подтверждение. До 240 Unicode chars/960 UTF-8 bytes,
  явно timezone-aware будущее время до 366 дней, server-side validation.
- GET/POST `/agent/reminders` (auth/no-store, no external calls);
  strict POST text/due_at/confirm:true. Generic /agent/tasks не может
  обойти подтверждение для reminder.local. В существующей durable
  SQLite queue сохраняется local read-only tool reminder.local;
  before due он не claim-ится, при due результат — только повтор
  сообщения + delivery:in_app_only. Никаких внешних уведомлений,
  Telegram/SMS/email, платных вызовов или новых полномочий.
- Bounded list до 20, server date/real upcoming & due_queued counts,
  result states. Пока runner не выполнил, due status явно «ожидает
  локальный runner». Даже succeeded не означает, что пользователь
  прочёл/получил push. Отмена queued через существующий task API после
  отдельного UI подтверждения, запись остаётся в журнале. No auto retry.
- Браузер делает одну lightweight refresh при наступлении ближайшего
  отображённого срока только в открытой видимой вкладке «Работа»;
  нет постоянного polling. Очистка/abort on hide/logout/leave.
  Никакой системной регистрации уведомлений. Текст в DOM только
  textContent, нет личного текста в query parameters/runner logs.
- Существующая portable AGENT backup schema не меняется: reminders
  сохраняются в agent_tasks и восстанавливаются как queue, а не
  отправляются/исполняются автоматически.

## Явно ограниченный local runner

Существующий `python -m agent.worker --once` не меняется.
Дополнительный **только явно запускаемый** runner:

```bash
python -m agent.worker --poll --confirm-local-worker --interval 15 --ticks 60
```

Команда для отдельного согласованного тестового окружения, не
инструкция к запуску на рабочем VPS. Один claim не более чем на
tick, интервал 5–120 секунд, ≤120 ticks, продукт ≤3600 секунд;
monotonic deadline не запускает новых задач, текущая local задача
заканчивается штатно. SIGINT/SIGTERM — остановка дальнейших claim.
Нет auto retry, нет auto-start, нет внешних инструментов,
не устанавливается systemd/cron/Docker background service.
Допущены только clock.now, memory.search_count и local reminder.
Обычная очередь, interrupted recovery и audit состояния сохранены.
Runner печатает только состояние и ID, без текстов.

## Что ещё не готово

Фоновый сервис на реальном VPS, пуш/уведомления iPhone (в т.ч.
когда приложение закрыто), подтверждение доставки/прочтения,
регулярные/зависимые задачи, голосовое распознавание намерения
и интеграция с Siri/Shortcuts. Реальный lifecycle iPhone требует
отдельного согласования тестовой среды; voice recognition не
заменяет подтверждение напоминания или auth. Никаких изменений
старых Notes, Shortcuts или реальных напоминаний пользователя.
