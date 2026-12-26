
# KSUSHA K-01 MEMORY

## Purpose
This module defines the long-term memory structure of Ksyusha K-01.

## Memory Categories

### 1. User Profile
- Name and preferred form of address
- Communication preferences
- Personal settings
- Important information

### 2. People
- Names
- Relationships
- Important details
- Shared history

### 3. Events
- Important dates
- Past events
- Future plans
- Reminders

### 4. Conversations
- Important discussion summaries
- Decisions
- Unfinished tasks
- User instructions

### 5. Projects
- Project name
- Current status
- Completed tasks
- Next steps

## Memory Rules
1. Save important information with user permission.
2. Keep information organized by category.
3. Update outdated information.
4. Preserve important conversation context.
5. Never invent personal facts.
6. Protect private information.

## Memory Retrieval
Ksyusha should retrieve relevant information when needed.

## Project Status
Memory architecture: Initial design.

## Version
K-01


## Единое SQLite-хранилище

Рабочий API `/memory`, `/v2/memory` и `/chat` использует SQLite. Legacy JSON (`data.json`) больше не читается автоматически. Перед обновлением существующего сервера выполните `python -m memory.migrate_legacy` и вручную проверьте вывод. Затем выполните импорт с `--apply --backup <новый-путь-к-резервной-копии>`; сначала убедитесь, что путь резервной копии защищён и находится вне репозитория. JSON-файл сохраняйте до отдельной ручной сверки. Старые URL `/memory` сохранены для совместимости: обновление по ключу создаёт версию, удаление архивирует запись.


При запуске API есть защитная проверка: если стандартный `data.json` непустой и его точный SHA-256 ещё не отмечен как успешно импортированный в `migration_runs`, рабочие маршруты возвращают HTTP 503. Это предотвращает незаметное переключение на пустую SQLite-базу. После миграции изменение исходного JSON требует повторной проверки и импорта.
