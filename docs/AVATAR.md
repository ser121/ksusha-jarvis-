# AVATAR — интерактивное визуальное воплощение K-01

Дата решения: 25.12.2026. По поручению Сергея это самостоятельное
направление параллельно CORE, MEMORY, AGENT, VOICE, TOOLS, SECURITY и
INTERFACE. **Окончательный облик определяет Сергей.** 25.12.2026 владелец утвердил три приватных референса (портрет,
рост, ракурс сзади). Финальная 3D-модель пока не предоставлена;
нейтральное светящееся ядро/тестовая геометрия допустимы временно.
[ТЗ окончательного образа](AVATAR_MODEL_SPEC.md). Не изменять внешность,
не публиковать его изображения/модели в публичном GitHub. 3D runtime,
импорт GLB и синхронизация пока не реализованы. [Профиль требований](../avatar/profile.json)
— машинно читаемые начальные лимиты, не измерения iPhone.

## Архитектура

```
CORE (ответ + ограниченная метка эмоции)     VOICE (STT/TTS)
             |                                    |
             +------ локальные события ----------+  audio.currentTime
                              |                   |       |
                  AVATAR state controller         |  lip adapter
         idle/listening/thinking/speaking/paused  |       |
                              +-------------------+-------+
                              |     blend/clip mixer
                              v
         rendering adapter (WebGL2, one canvas, one frame loop)
            |                                 |
  same-origin validated GLB + mapping         2D logo fallback
            |                                 |
            +-------- INTERFACE/PWA -----------+
```

- Интерфейс остаётся существующим PWA; AVATAR не становится новым
  серверным агентом. Его контроллер потребляет только события UI,
  состояние записи, обработки и **реального** проигрывания VOICE.
  Смена голосового провайдера не требует менять модель.
- Слой загрузки модели: glTF 2.0 с skin/joints, animation channels,
  morph targets. Предпочтительный runtime GLB: один проверенный
  self-contained binary. glTF (.gltf + .bin + textures) поддерживается
  как входной offline-пакет, преобразуется в GLB после проверки;
  не загружать URL из модели. В перспективе GLTFLoader/Three.js либо
  другой WebGL2-адаптер после проверки версии, лицензии, ресурсов и
  фиксирования зависимостей. Сейчас библиотека не подключена.
- Проверка актива до публикации: Khronos validator локально, hash,
  bounds, accessors/indices и размер, число мешей/материалов/joints/
  morphs/клипов и декодированные размеры текстур. Не выполнять
  embedded scripts, неизвестные required extensions, произвольные
  внешние/data/file URI, пути ../ или архивы с traversal. Допускать
  только явно поддержанные extension/codec; исключить сетевые загрузки
  ресурсов. Публичный репозиторий хранит только код, профиль требований
  и синтетические геометрические fixtures; модель/исходники в приватном
  хранилище владельца. Одобрение и versioned hash перед загрузкой.
- Анимация: mixer слоёв body idle/listen/think/speak, additive face
  эмоция/взгляд/моргание, отдельный mouth layer. Состояние/эмоция —
  закрытый enum из профиля, без выполнения команд из ответа модели,
  clamp весов [0,1], плавные переходы, stop/release on hide/logout.
  Не выбирать эмоцию по приватным данным, не вести фоновую запись.
- Один render loop только в видимом активном AVATAR; явные pause и
  disable. При context lost, нехватке ресурсов, ошибке загрузки,
  отсутствии WebGL2 — переключиться на 2D/текст, чат и голос продолжают
  работать. Повтор загрузки только вручную. Не блокировать CORE/MEMORY.
- Клиент не передаёт модель, текст, аудио или метрики внешним CDN.
  Не загружает модель до явного входа в AVATAR; не кэширует её в
  существующем статическом SW автоматически. Локальное хранение
  выбранного versioned asset — отдельная опция с очисткой, без истории
  речи или фотографий. Никаких новых разрешений.

## Русская речь и синхронизация губ

Текущий SpeechKit v1 adapter возвращает MP3, не фонемную дорожку.
Значит, точный lipsync **ещё не подтверждён**. Независимый
`LipTrack` принимает ограниченный список интервалов
`{start_ms,end_ms,viseme,weight}` для конкретного audio ID.
Только finite числа, монотонный timing, 0 <= t <= duration,
weight 0..1, enum viseme, не более 1000 интервалов на 30 секунд
(начальный лимит), reject mismatched audio generation. Не хранить
личные аудио/текст. При воспроизведении читать часы
`HTMLMediaElement.currentTime`, а не задержку сети/таймер с момента
запроса. На pause/end/error/seek пересчитать/reset, neutral lips.
Старый ответ не анимирует новую речь.

- MVP: локальный амплитудный analyser при действительном проигрывании
  (открытие челюсти и затухание) — обозначать именно приближённым
  движением, не точной фонемной синхронизацией.
- Этап 2: проверенный alignment русских фонем и actual timestamps
  (локальный aligner или официально подтверждённые timing данные
  выбранного провайдера); не обещать наличие timing у SpeechKit v1.
  Никакой передачи дополнительного текста/аудио без согласия.
  Сравнить timestamps с записью, тесты пауз/ударений/быстрой речи.
- Viseme table: rest (тишина), A (а/я), E (э/е), I (и/ы),
  O (о/ё), U (у/ю), MBP (м/б/п сомкнутые губы), FV (ф/в),
  L (л), TDN (т/д/н), SZ (с/з/ц), SHCH (ш/ж/щ/ч),
  KG (к/г/х), R (р). Это начальная визуальная группировка,
  не механическое соответствие букв звукам; нужен русский
  phonemizer/aligner с учётом мягкости, редукции, ударения и контекста.
  Interpolation/coarticulation и neutral на паузах. ARKit-подобные
  channels — опциональное расширение, не обязательные 52 blendshapes.

## Полноэкранный диалог

Кнопка «Аватар» открывает immersive режим внутри PWA (100dvh,
viewport-fit=cover, env safe-area-inset, без перекрытия системных зон).
Canvas занимает сцену, крупные доступные кнопки запись/стоп/текст,
субтитры, индикаторы listening/thinking/speaking, пауза, выход.
Фактические voice consent и кнопка play остаются обязательными,
автозапись/автовоспроизведение не включать. Keyboard, VoiceOver,
нижний safe area, landscape; текстовый интерфейс не пропадает.
Использовать requestFullscreen только при явном действии и
фактической поддержке, с CSS immersive fallback; Safari iPhone
и standalone PWA не обещают истинный fullscreen без проверки
версии. Не пытаться скрывать браузерные/system UI обходами.

## Производительность iPhone

Профили (начальные целевые значения, не гарантии):

| Режим | GLB download | Треугольники | Текстура max | Draw calls | FPS / DPR cap |
|---|---:|---:|---:|---:|---:|
| Эконом | ≤3 MiB | ≤20k | 1024 | ≤15 | 24 / 1.0 |
| Баланс (выбор при хорошем соединении) | ≤8 MiB | ≤40k | 2048 | ≤30 | 30 / 1.5 |
| Качество (только явно) | ≤15 MiB | ≤80k | 2048 | ≤50 | 30 / 2.0 |

В эконом режиме модель загружается по отдельному согласию даже при
мобильной сети; без данных, тип соединения/low power не всегда доступен
Safari — явный переключатель предпочтительнее недостоверной автооценки.
Fallback logo загружается сразу без 3D. Бюджет материалов ≤8,
скелета ≤80 joints, до 4 skin weights/vertex, облегчённое освещение,
без постоянных теней/постобработки, один framebuffer, LOD.
Рассмотреть KTX2/Basis Universal (реально уменьшает GPU memory
только при поддержанном transcoder/формате), mesh compression только
после бенчмарка и проверки decoder. Ограничить декодирование и
GPU ресурсы; при frame-time > 42ms несколько секунд подряд снизить
DPR/LOD, при продолжающемся ухудшении перейти на 2D. Не работать в
background, pause on visibilitychange и pagehide, освобождать canvas,
geometry/material/texture/animation/audio analyser, не держать два
avatar instances. Уважать prefers-reduced-motion. Цель проверки:
30 FPS balanced / 24 economy, переходы без зависаний, 10 минут
на battery/thermal с сравнением 2D, загрузка ≤8MiB, тест плохой
мобильной сети/офлайн. Измерить на iPhone Сергея, не заявлять
проценты батареи до замера; пользователь может отключить 3D.

## ТЗ на предоставляемую модель

1. Исходные reference images утверждены Сергеем; их не публиковать
   и не изменять. Финальная rigged 3D-модель ещё не предоставлена. Рабочий исходник .blend (опционально), .glb
   предпочтительно; .gltf + .bin/локальные текстуры в одном комплекте
   допускается для offline конвертации. Права на использование/изменение.
2. Полнофигурная модель или отдельный bust, в нейтральной T/A-pose,
   Y-up, метры, применённые transform, корректные normals/UV,
   PBR baseColor/metallicRoughness/normal (без bake лишних карт).
   Полнофигурная версия нужна для движений тела. Mobile LOD
   эконом/баланс, high-quality отдельно; фактический размер
   не выше согласованных профилей.
3. Rig: один armature, skin/inverse bind matrices, clean weights;
   кости hips/spine/chest/neck/head, arms/forearms/hands, legs/feet
   (имена могут отличаться, но приложить mapping из profile.json).
   Анимации отдельными loops/clips idle, listening, thinking, speaking,
   greeting; опционально agree, disagree, surprise, wave, nod, calm.
   Никакого непредусмотренного root motion (персонаж не уходит из кадра).
4. Лицо: отдельные morph targets для blink L/R, jawOpen, smile L/R,
   frown L/R, browUp/Down, eyeLookLeft/Right и visemes из профиля.
   Глаза и рот должны корректно двигаться в каждой комбинации,
   rest neutral. Имена в extras.targetNames и sidecar mapping
   (glTF не стандартизирует имена морфов), обязательная таблица
   canonical channel -> mesh/node/morph index; избегать наложения
   неподходящих shape keys и артефактов lip/teeth.
5. Sidecar metadata: asset version, GLB SHA-256, LOD,
   actual mesh/texture/material/joint/clip counts, mapping bones,
   expression/viseme и clip names, texture codec и лицензия.
   Preview скриншоты фронт/¾/профиль, нейтральный кадр и 5 эмоций;
   приложить небольшую анимацию idle/speak при наличии.
   Не присылать ключи/личную память; модель в приватный файл,
   не в публичный GitHub. Если сначала будут только изображения,
   согласуем создание 3D позднее; картинка не является rigged GLB.

## Этапы и критерии

- A0: документ, контракт профиля, актуальные скриншоты PWA.
- A1: offline GLB/glTF intake verifier; синтетическая модель без
  лица, state/lifecycle tests и storage/no network guards.
- A2: согласованный local renderer, полноэкранная оболочка, 2D fallback,
  реальные метрики mock geometric rig на iPhone.
- A3: только после предоставления материалов — import и настройка
  внешности, rig, emotions/motion; подтверждение визуального результата
  владельцем.
- A4: voice events, approximate jaw, затем реальный Russian
  viseme timing и согласованный provider test. Проверить паузу/seek,
  restart, stale generation, close/hidden/logout.
- A5: устройство, мобильная сеть, расход батареи/нагрев, 2D fallback,
  accessibility, privacy, CI. Никакой установки на VPS без согласия.

Источники: [glTF 2.0 Specification](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html),
[Khronos KTX](https://www.khronos.org/ktx/),
[WebKit fullscreen status](https://bugs.webkit.org/show_bug.cgi?id=206854),
[Yandex SpeechKit TTS](https://aistudio.yandex.ru/ru/docs/speechkit/tts/).

## A1 — первый offline GLB preflight

`python -m avatar.preflight /private/review/model.glb --profile economy`
читает один локальный обычный файл в пределах выбранного download
budget, не извлекает, не декодирует, не выполняет модель, не пишет
файлы и не обращается к сети. Проверяет GLB magic/version/length,
единственный JSON и BIN chunks, JSON ≤1 MiB strict duplicate-free,
finite values и complexity, embedded buffer/view/accessor bounds,
индексы вершин и finite float geometry, tree/scene/instanced geometry
и draw calls, joints/morphs/animations в пределах профиля, PNG IHDR
размеры (совокупно не более четырёх max-square textures). Ограничивает
общий объём сканирования компонентов. Не допускает URI любых видов,
extensions, sparse accessors и не-triangle primitives. Первый узкий
subset поддерживает только PNG header, MAT4 float и одну scene;
JPEG/KTX2/Draco/Meshopt/glTF offline package и mapping rig —
последующие отдельные этапы, не выдавать их за готовые.

Результат содержит SHA-256, подсчитанные размеры и
`preflight_only:true`, `renderer_approved:false`, `rig_verified:false`.
Это **не** полноценная Khronos validation, не проверка PNG декодером,
не проверка всех семантических animation/material fields, не
утверждение внешности/безопасности renderer. Нужен отдельный полный
validator, renderer compatibility, проверка веса/морфов/клипов и
согласование перед показом. Тесты только с синтетическим треугольником
и искусственным PNG header (не настоящая текстура); нет реальной
модели, изображений или личных материалов.

## A2a — интерактивная нейтральная сцена PWA

В главной появился временный **CSS 3D куб K-01** с шестью гранями,
локальный поворот пальцем на 360°, ограниченный pitch, pinch zoom
0,8–1,8 и доступные кнопки rotate/zoom/reset. Это техническая
геометрия для проверки камеры и interface lifecycle, не новая внешность,
не GLB/WebGL renderer, не реалистичный аватар. Переключатель «Тестовая
комната» показывает нейтральные CSS панели, а не утверждённую 3D-комнату.
Нет загрузок, дополнительного разрешения, сети или постоянного frame loop.

Явное открытие «На весь экран» перемещает **один** DOM stage в
существующий chat, освобождает место от header/bottom nav, сохраняет
реальные текстовые и voice consent/Play controls в том же scroll view.
Кнопки «К сообщению»/«Вернуться к сцене» прокручивают тот же
чат, «Остановить звук» вручную ставит уже полученный TTS на паузу
и сбрасывает позицию, не включает микрофон и не повторяет запрос.
Это CSS immersive mode внутри PWA, не обещание native fullscreen.
Обычный диалог / Escape / смена view / hidden / logout / pagehide
возвращают одну сцену домой, очищают gesture и локальные медиа при
явном выходе; уже отправленный запрос не отзывается. Показаны только
реальные состояния: recording→listening, pending actual request→
thinking, HTML media `playing`→speaking; play/buffering/pause/ended
не выдаются за произносимую речь. При hidden — paused. Нет lip sync,
имитации мыслей, автоматического звука или записи.

Mock camera/state/DOM tests покрывают wrap/clamp, pinch, cancellation,
room toggle, no network/auto mic, immersive exit/hidden/logout и
actual playing event. Полный renderer, rig, мимика и русский viseme
timing остаются дальнейшей работой.

## A2b — первый локальный GLB renderer (нейтральный манекен)

Детерминированный синтетический GLB 2.0: 1,73 м, 11 392 байта,
880 треугольников, один mesh/primitive, без изображения, рига и
внешних зависимостей. Генератор `python -m avatar.fixture` воспроизводит
локальный JS asset. Узкий WebGL 1 renderer принимает только ожидаемую
структуру; ограничивает размер, проверяет offsets/index/finite geometry,
отвергает расширения, внешние URI, анимации и morph targets.
Это **не** универсальный импорт и не утверждённая внешность.

По умолчанию остаётся CSS fallback; явный выбор «3D-манекен» включает
одну сцену с orbit/pinch, zoom и immersive диалогом. При hidden,
выходе из view или context loss GPU освобождается; экономичный режим
остаётся доступен, DPR ≤1,5, framebuffer ≤720 px, отрисовка по
событиям без непрерывного frame loop. Никаких внешних запросов.

Фактически проверено в Chromium 131 software WebGL при 390×844,
320×568, 844×390, включая CDP touch drag/pinch, immersive, потерю
контекста и fallback. Это не Safari/iPhone, не измерение батареи.
Полный Khronos validation, rig, мимика, анимация, viseme timing и
приватная финальная модель остаются открытыми задачами.
