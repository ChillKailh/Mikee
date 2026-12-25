# MIkee Unification Roadmap

Status: initial planning commit, 2026-12-01  
Base: `main` at `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`  
Work branch: `mikee-unification-work`

## Goals

- Preserve the existing working Mike desktop UI, Jarvis voice, Ollama integration, agents, MCP, plugins, skills, knowledge, and user data.
- Consolidate duplicate implementations into a coherent modular architecture without a big-bang rewrite.
- Improve testability and CI visibility before moving large modules.
- Keep the existing main branch unchanged while this work is reviewed.

## Verified repository observations

- The current primary application lives under `Mike/mike/`; the desktop UI is Python/pywebview plus HTML/CSS/JavaScript.
- The current Ollama implementation includes `local_llm.py`, routing/brain logic, and model settings.
- The central entry point `mike.py` is large and coordinates multiple subsystems; refactoring should be incremental.
- The repository contains Windows-oriented install/startup scripts, test/check infrastructure, and a GitHub Actions workflow.
- The legacy repository `ChillKailh/mike` is a separate historical implementation. Compare capabilities selectively; do not copy wholesale.
- The `Python/` repository folder contains model-related assets/Modelfile rather than a second UI application.
- The `master` branch is substantially behind `main`; it is not a safe merge source.

## Architecture target (logical, incremental)

1. **Core/lifecycle** — startup/shutdown, event handling, settings and permissions.
2. **UI boundary** — preserve current pywebview bridge and views; keep business logic out of UI callbacks.
3. **AI runtime** — one model registry, Ollama client, task router, context and cancellation.
4. **Voice runtime** — STT, Jarvis TTS, playback, wake/interrupt behavior behind stable interfaces.
5. **Agent runtime** — code, research, planning and task agents sharing orchestration primitives.
6. **Tool runtime** — one permission-aware registry for built-in tools, MCP, plugins, Skills and desktop actions.
7. **Knowledge/data** — history, memory, knowledge base, experts, notes and user data with clear storage boundaries.
8. **Services/integrations** — Telegram, background jobs and external services with lifecycle ownership.
9. **Tests and packaging** — unit/integration checks, Windows CI, reproducible install and diagnostics.

This is a logical target, not a proposal to immediately rename or move all folders.

## Working checkpoint (2026-12-02)

- The user requested a usable checkpoint and explicitly authorized sending it to `main`.
- Local `python tests/run_checks.py` passed: syntax, Ruff, **555 tests, 0 failures**.
- Direct keyboard typing, key dispatch, selection, dictation, snippets and Screen Agent actions now go through the shared ToolRegistry; the pywebview dictation action is permission checked. Clipboard contents are restored even if paste fails.
- Live microphone/UI behavior, installer, Ollama and external integrations have not been validated in this checkpoint. Continue the broader architecture mission after the user confirms their local run works.


## Mikee Fast Track

Статус раздела: единая документированная модель ежедневной координации. Шесть временных окон заданы по Москве (Europe/Moscow). Fast Track — это порядок совместной работы автономных запусков, а не новая архитектурная фаза и не основание объявлять существующие фазы завершёнными.

### Источник истины и границы

- GitHub-ветка mikee-unification-work, её коммиты, файлы, тесты и GitHub Actions — источник истины о состоянии проекта. Единственная разрешённая ветка для работы — mikee-unification-work; main остаётся неизменяемой базой сравнения.
- Этот roadmap хранит актуальные архитектурные приоритеты, утверждённые контракты, состояние задач, доказательства проверок и передачу работы между запусками. Код и тесты подтверждают фактическое поведение; запись в плане сама по себе не доказывает реализацию.
- Общие правила Git, безопасности и работы автономных агентов находятся в корневом файле .mike-ai/RULES.md. Mike/AGENTS.md и Mike/.mike-ai/RULES.md дополняют его только правилами разработки приложения и не переопределяют общую рабочую ветку.
- Сохранённые промпты определяют фактические инструкции автоматизаций. Этот раздел описывает межэтапный протокол; он не утверждает, что текст каждого недоступного промпта уже содержит все приведённые ниже требования.

### Шесть ежедневных запусков

| Время МСК | Роль | Граница ответственности | Основание сведений |
|---|---|---|---|
| 03:00 | PLUGINS / SKILLS / MCP | Развитие Plugins, Skills и MCP вокруг общих ToolRegistry и PermissionManager: контракты регистрации и вызова, контролируемое исполнение, границы доверия, разрешения и профильные тесты. Не создавать параллельные реестры, диспетчеры или permission-системы. | Сохранённый промпт проверен |
| 04:00 | FOUNDATION / ARCHITECTURE | Архитектурные контракты, зависимости, выявление противоречий и блокеров. Владелец общих архитектурных решений; не подменяет профильную реализацию. | Роль подтверждена пользователем; текст промпта недоступен для сверки |
| 05:00 | AI RUNTIME / MEMORY / TASK MANAGER | Развитие AI Runtime, Task Manager, Memory и Knowledge Base: жизненный цикл задач, передача контекста и состояния, сохранение/восстановление, корректная отмена и ошибки. Не создавать альтернативные менеджеры и хранилища. | Сохранённый промпт проверен |
| 06:00 | AUDIT / PRIORITIZATION | Аудит подсистем, оценка незавершённых задач, приоритизация и подготовка спецификации для выбранной работы. Не подменяет реализацию и не меняет архитектурные контракты самостоятельно. | Роль подтверждена пользователем; текст промпта недоступен для сверки |
| 07:00 | INTEGRATION / SECURITY / QUALITY | Сквозная интеграция, совместимость подсистем, проверки границ разрешений, регрессий и CI. Может делать узкие интеграционные исправления и тесты, но не присваивает себе профильную разработку 03:00/05:00 и не утверждает новые архитектурные контракты. | Сохранённый промпт проверен |
| 08:00 | ARCHITECTURE IMPLEMENTATION | Реализация приоритетных задач, тесты, совместимость и проверка результата по согласованному архитектурному направлению. Не дублирует активную задачу профильного владельца 03:00/05:00; межподсистемную работу выполняет по проверяемой спецификации. | Роль подтверждена пользователем; текст промпта недоступен для сверки |

Для 03:00, 05:00 и 07:00 фактические сохранённые промпты были получены из доступного списка автоматизаций. В текущем доступном списке отображались только эти три задачи. Отсутствие в этом списке промптов 04:00, 06:00 и 08:00 не доказывает, что таких автоматизаций не существует; их инструкции и дополнительные ограничения остаются непроверенными. Их роли в таблице приведены ровно в пределах подтверждённых пользователем формулировок.

### Последовательность и передача результатов

Ежедневный рабочий порядок: 03:00 → 04:00 → 05:00 → 06:00 → 07:00 → 08:00 → следующий день 03:00.

1. **03:00 — профильная работа Plugins / Skills / MCP.** Запуск начинает работу с последнего утверждённого архитектурного контракта и актуального HEAD. Поскольку 04:00 запускается позже в тот же день, 03:00 не должен угадывать будущие решения Foundation: при отсутствии подходящего контракта он ограничивается безопасной работой в уже утверждённых границах или документирует предложение/блокер.
2. **04:00 — Foundation.** Проверяет архитектурные вопросы, обнаруженные предыдущими запусками, и фиксирует состояние решения: подтверждено, предложено, отклонено или заблокировано. Изменение общего контракта считается утверждённым только после явной фиксации решения в roadmap и соответствующем документе/коде, если он необходим.
3. **05:00 — профильная работа AI Runtime / Memory / Task Manager.** Использует актуальные контракты, включая решения 04:00 того же дня. При неразрешённом противоречии не создаёт собственный вариант интерфейса или хранилища, а передаёт вопрос Foundation.
4. **06:00 — аудит и приоритизация.** Сопоставляет незавершённые пункты roadmap, доказательства из коммитов/тестов/CI и результаты доступных запусков. Выбирает актуальную работу с учётом зависимостей и оформляет спецификацию либо явно фиксирует, почему готовой задачи нет.
5. **07:00 — интеграция, безопасность и качество.** Проверяет совместимость изменений 03:00–06:00 и связанные сквозные пути. Исправляет только подтверждённый локальный дефект в своей зоне; архитектурный конфликт возвращает Foundation, профильную задачу — её владельцу, а не решает параллельной реализацией.
6. **08:00 — архитектурная реализация.** Берёт приоритетную спецификацию 06:00, применяет утверждённые контракты 04:00 и учитывает доказанные замечания 07:00. Реализует только задачу с ясной областью и критериями приёмки. Если задача принадлежит профильной зоне 03:00/05:00, передаёт её владельцу или согласует последовательную передачу, но не редактирует те же компоненты параллельно.
7. **Следующий день, 03:00.** Начинает новый цикл с фактического HEAD и последнего roadmap. Коммиты и подтверждённые результаты предыдущего дня становятся исходной точкой; незавершённые, ожидающие проверки и заблокированные пункты сохраняют свой статус.

Порядок запуска не означает, что каждый этап обязан получить результат предыдущего этапа в тот же день. При пропуске, задержке или недоступности запуска следующий агент проверяет GitHub и продолжает только ту работу, для которой подтверждены необходимые зависимости.

### Артефакты и формат передачи

Подтверждённые сохранённые промпты 03:00, 05:00 и 07:00 требуют передавать в отчёте краткий аудит, одну выбранную задачу, фактические изменения и файлы, SHA/ссылку на коммит (если коммит был), точные результаты тестов, CI со ссылками/статусами, ревью diff, остаточные риски/блокеры и следующий приоритет. Эти промпты также требуют кратко обновлять roadmap фактами конкретного запуска: задача, файлы, commit SHA, тесты, CI, риски/блокеры и следующий приоритет.

Для 04:00, 06:00 и 08:00 нельзя утверждать, что именно такие артефакты предписаны их промптами: их тексты не были доступны. Для согласованности цикла roadmap задаёт рекомендуемый формат передачи, который следует сверить с фактическими промптами при появлении доступа:

- **04:00:** архитектурный вопрос; затронутые компоненты и зависимости; решение и его статус; обоснование; затронутые контракты; блокеры и условия, при которых реализация разрешена.
- **06:00:** результаты аудита с доказательствами; список незакрытых задач; выбранный приоритет; спецификация с областью изменения, зависимостями, критериями приёмки, необходимыми тестами и явными исключениями из объёма.
- **08:00:** ссылка на принятую спецификацию; реализованные файлы; тесты и проверки совместимости; CI/ограничения; открытые риски; итоговый статус и следующий шаг.
- **Каждый запуск:** устойчивую запись в GitHub/roadmap с датой и временем, ролью, исходным HEAD, идентификатором задачи, статусом, доказательствами и следующим владельцем. Сообщение в отдельном чате или память запуска — вспомогательный контекст, но не замена записи в репозитории.

Коммит не является обязательным результатом каждого запуска. Если безопасного изменения кода нет, допустимы аудит, проверка, уточнение документации, фиксация блокера или отсутствие изменений. Нельзя создавать искусственный коммит ради активности. Не запускалось, недоступно, завершилось ошибкой и успешно — разные результаты; не подменять один статус другим.

### Критерии готовности и завершённости

Задача готова к реализации, только когда указаны проблема и подтверждающее наблюдение, затрагиваемая подсистема, владелец, согласованные архитектурные контракты, зависимости, ограниченный объём, критерии приёмки и релевантные проверки. Если затрагивается общий интерфейс, исполнение инструмента, PermissionManager, формат пользовательских данных или обратная совместимость, требуемое решение Foundation должно быть зафиксировано до реализации.

Используй устойчивый идентификатор вида FT/<фаза>/<краткий-slug> для повторных упоминаний одной задачи. В roadmap различай состояния:

- **предложена** — проблема зарегистрирована, решение о реализации ещё не принято;
- **готова** — есть спецификация, владелец, зависимости и критерии приёмки;
- **в работе** — реализация или проверка фактически началась; указывается коммит/изменяемые файлы, если они уже существуют;
- **заблокирована** — записаны доказательство блокера, зависимость, требуемое решение и следующий шаг;
- **завершена** — реализация/документальное изменение проверены, требуемые тесты и CI имеют фактические результаты, diff просмотрен, а остаточные ограничения явно записаны.

Коммит или сообщение агента сами по себе не доказывают завершение. Если код уже изменён, но релевантная проверка ожидает запуска или недоступна, укажи «реализовано, проверка ожидается/недоступна», а не «завершено». Для документальной задачи достаточно проверить её содержимое, ссылки и diff; отсутствие запуска code CI из-за path-фильтра следует отметить отдельно. Не объявляй архитектурную фазу завершённой на основании закрытия одной задачи.

### Приоритеты, зависимости и защита от дублирования

- Сначала сверяйся с текущими открытыми задачами и приоритетами соответствующей фазы ниже по roadmap. Fast Track не вводит новую иерархию фаз и не отменяет подтверждённые ограничения/блокеры.
- Внутри актуального приоритета предпочитай подтверждённые проблемы безопасности, разрешений, приватности и целостности данных; затем задачи, разблокирующие другие подсистемы; далее — необходимые контракты, интеграционные/регрессионные проверки и небольшие совместимые улучшения. Это критерий выбора внутри текущего плана, а не разрешение перескочить архитектурные зависимости.
- 04:00 — единственный владелец решений по общим архитектурным контрактам. 06:00 — владелец аудита/спецификации приоритетов. 03:00 и 05:00 — профильные владельцы Plugins/Skills/MCP и AI Runtime/Memory/Task Manager. 07:00 — сквозная интеграция, безопасность и качество. 08:00 — реализация согласованной архитектурной работы, не принадлежащей уже выполняемой профильной задаче.
- Перед выбором задачи ищи её идентификатор, ключевые слова, затронутые файлы, связанные коммиты и тесты в roadmap и истории ветки. Не повторяй завершённое или уже выполняемое. Повторный запуск допустим для независимой проверки, устранения подтверждённой регрессии или снятия блокера; причина должна быть указана.
- Если два этапа обнаружили одну проблему, они объединяют сведения в одной записи задачи. Один этап назначается владельцем реализации; остальные передают доказательства/проверки. Не создавай две конкурирующие спецификации или два параллельных патча для одного объёма.

### Конкурентные изменения и безопасность

- Перед чтением для редактирования и непосредственно перед коммитом получай актуальный HEAD и свежую версию каждого изменяемого файла. При продвижении ветки другим запуском перечитай diff и перенеси только свою минимальную правку на новую версию; не отправляй устаревшее содержимое поверх нового.
- Если возник конфликт, не перезаписывай чужие изменения и не используй force push. Зафиксируй конфликт/блокер и передай его владельцу или следующему запуску. Общие изменения roadmap выполняй добавлением/точечным редактированием после повторного чтения файла.
- Все агенты работают в одной ветке mikee-unification-work. main не изменяется и не сливается без отдельного разрешения. Не создавай PR с автоматическим слиянием.
- Не обходи PermissionManager, ToolRegistry, подтверждения пользователя, ограничения путей/секретов или другие механизмы безопасности ради прохождения задачи. Не ослабляй разрешения ради совместимости; спорное изменение контракта возвращай Foundation.
- Изменения поведения должны сопровождаться регрессионными тестами; для межподсистемных изменений добавляй релевантные интеграционные проверки. Не отключай тесты ради зелёного результата.
- Не утверждай, что тест, Windows-проверка или CI прошли, если нет фактического результата. Сохраняй ссылки на runs и указывай точные ограничения.
- Обновляй исторические записи roadmap только подтверждёнными результатами. Не удаляй старые отчёты, SHA, CI-ссылки и блокеры; новые сведения добавляй отдельной контрольной точкой или корректирующей записью.

### Связь с архитектурными фазами

Fast Track обслуживает существующие фазы, но не заменяет их:

| Запуск | Связь с фазами roadmap |
|---|---|
| 03:00 | Преимущественно Phase 4 (инструменты, Plugins, Skills, MCP); общие контракты и проверки могут затрагивать Phase 1 и Phase 7 |
| 04:00 | Архитектурные контракты и зависимости для всех открытых фаз, прежде всего Phase 1 |
| 05:00 | Прежде всего Phase 2 (Core / AI Runtime), а для Memory и Knowledge Base также Phase 5 |
| 06:00 | Аудит незавершённых пунктов всех фаз и выбор следующей задачи с учётом зависимостей |
| 07:00 | Сквозные проверки и регрессии в пределах затронутых фаз, с особой связью с Phase 7 |
| 08:00 | Реализация принятой спецификации в той фазе, к которой относится задача; не отдельная новая фаза |

Все текущие статусы Phase 0–7 и зафиксированные незавершённые работы остаются действующими до отдельной проверки. Fast Track не делает ни одну фазу автоматически завершённой.

### Сверка сохранённых промптов и известное расхождение

По доступному источнику автоматизаций на 2026-12-05 удалось получить три сохранённых активных промпта — 03:00, 05:00 и 07:00. Их профильные роли и границы учтены выше. При этом в их текущем тексте остались исторические формулировки о «трёх ежедневных направлениях» и результатах предыдущих «трёх автоматизаций». Они уже не описывают новую шестизадачную модель. В этой документации их следует трактовать как устаревший координационный фрагмент: проверка результатов должна охватывать все доступные этапы, а этот roadmap является общей картой передачи задач. Сами сохранённые промпты не изменялись в рамках документальной задачи; их отдельная синхронизация требует отдельного разрешения.

Промпты 04:00, 06:00 и 08:00 в доступном списке отсутствовали, поэтому нельзя подтвердить их точные формулировки, правила коммитов, требуемые артефакты или дополнительные ограничения. Их роли выше отражают только подтверждённые пользователем сведения. При появлении доступа нужно сверить тексты с этим разделом и устранить оставшийся prompt-level drift без изменения архитектурных решений задним числом.

## Work phases

### Phase 0 — Baseline and safety
- Record the base commit and work on this branch.
- Inspect CI failure causes and test entry points.
- Inventory modules, imports, data paths, and launch scripts.
- Establish a reliable baseline of checks.

### Phase 1 — Architecture contracts
- Document startup/shutdown ownership and module responsibilities.
- Identify circular imports and duplicated service instances.
- Define stable interfaces for model, voice, tools, agents, data, and UI.
- Add focused tests for contracts before refactoring.

### Phase 2 — Core and AI runtime
- Gradually reduce entry-point responsibilities by extracting tested services.
- Keep the Ollama client centralized.
- Make model/profile configuration explicit and avoid duplicate model-management paths.
- Preserve streaming, cancellation, vision, serialization, timeout and error handling.

### Phase 3 — UI and voice
- Preserve the existing UI and bridge behavior.
- Add tests for bridge/API contracts.
- Consolidate voice configuration and lifecycle while preserving Jarvis voice and existing fallbacks.

### Phase 4 — Agents and tools
- Share agent orchestration primitives where safe.
- Centralize tool discovery, permission checks, confirmation and execution.
- Preserve MCP, Skills, plugins, research and code-agent functionality.

### Phase 5 — Data and integrations
- Map history, memory, knowledge, experts, notes and templates.
- Ensure migration is additive, backed up, and does not overwrite user data.
- Standardize lifecycle for Telegram and background tasks.

### Phase 6 — Legacy capability comparison
- Compare `ChillKailh/mike` feature-by-feature against current Mikee.
- Port only distinct, useful, compatible capabilities with tests and provenance notes.
- Do not copy obsolete provider assumptions or secrets.

### Phase 7 — Regression, packaging and review
- Run unit and integration checks in CI.
- Validate Windows installation/startup, Ollama availability, voice, UI, cancellation, data paths and shutdown.
- Review diff and prepare a pull request; do not merge to main without explicit review.

## Safety rules for this effort

- No destructive data migration or deletion without a backup and explicit approval.
- Do not commit credentials, API tokens, private audio, model binaries, or user data.
- Keep changes small, separately reviewable, and covered by tests.
- Do not claim Windows runtime validation unless it was actually performed on Windows.
- If a change is uncertain or large, document the blocker and stop before risky edits.

## Current status (updated 2026-12-01)

- **Phase 0 — Baseline and safety: complete.** The repository/module inventory, storage and startup boundaries, and CI entry points have been reviewed. The workflow now checks the `Python/` resources on push and pull requests.
- **Phase 1 — Architecture contracts: in progress.** `service_lifecycle.py` owns shared-deadline joins, app/core worker generation startup and rollback, ordered shutdown rollback, and cancellable restart-after-idle coordination. The idle reaper is a single shared waiter: repeated cancel/recovery requests replace its pending callback and add workers to the same join set instead of creating parallel waiters. Shutdown closes Telegram intake, waits for registered UI/task dispatch, stops CodeSession, then stops lecture/home/core/app and voice services. Only a controlled lifecycle caller may be excluded from its own join; all other tasks are still awaited. Voice-triggered exit completes its final TTS reply, signals the wake loop to leave, and hands shutdown to a separate control thread; compound voice commands stop at the exit command. `sensitive_text.py` now owns the common secret-text sanitizer; `local_code.py` keeps its old names as compatibility aliases, and `agent_extensions.py` no longer imports back into `local_code.py`. A subprocess contract verifies both import orders. Tests cover generation transitions, cancellation/re-request races, reaper deduplication, task-registry self-shutdown, partial startup failures, ordered shutdown, timeout rollback, exception rollback, and sanitizer/import compatibility. Voice shutdown/resume is tested with mocked mic/speech workers; no live audio is used in CI. The top-level import scan found no remaining confirmed direct cycles; deferred runtime links remain under review.
- **Phase 2 — Core and AI runtime: in progress.** The Ollama HTTP transport is centralized in `local_llm.py`: `/api/chat` and `/api/tags` are the only direct local API endpoints found in a static scan of all 53 Python modules. `usage.py` consumes `local_llm.list_models()` rather than opening its own HTTP request. `config.OLLAMA_MODELS` is the authoritative profile dictionary and legacy `config.MODELS` is an alias to the same object. Profile routing uses the shared fast/default/deep registry. The context audit confirmed that `OLLAMA_CONTEXT_BY_LEVEL` owns per-profile budgets, `OLLAMA_CONTEXT` is the general/vision fallback, and `CODE_OLLAMA_CONTEXT` remains the code-specific fallback; these two fallbacks are deliberately kept separate for compatibility. Both Vision paths now use `OLLAMA_CONTEXT` rather than one fixed literal. `local_research.py` intentionally uses different budgets for planning, retrieval, synthesis and follow-up checks; those task-specific limits should not be collapsed into one global profile value. Three pure helper groups have also been moved out of `mike.py`:
  - `recurrence.py`: recurring schedule phrase parsing.
  - `text_utils.py`: text normalization and yes/no confirmation helpers.
  - `command_parser.py`: splitting compound commands and normalizing command verbs; it only parses and does not execute tools.
  The previous names remain available as aliases in `mike.py`, so current call sites keep their interface.
- **Phase 3 — UI and voice: in progress.** Bridge contract tests compare Python `ui.Api` against JavaScript API calls in `ui.html`, `quick.html` and `overlay.html`, and cover dispatch, settings error normalization and HTTP(S)-only URL opening. Long-running UI text, dictation, quick-chat, skill creation and Code Agent send/preset actions are included in shutdown task tracking. Full Windows UI/overlay interaction, microphone behavior and live Jarvis playback still require a controlled run on the user's PC.
- **Phase 4 — Agents and tools: in progress.** The MCP auto-approval decision now lives in `integration_policy.py` and uses conservative token-aware name checks: mixed/ambiguous operations and sensitive terms (including simple plurals) require confirmation. Explicit server `readonly_tools` and the user's permanent allowlist remain separate approval paths. Permanent allowlist updates are serialized and atomically replaced; storage failure leaves the existing file intact and keeps the decision session-only. This is a focused hardening step, not yet a full shared registry for every built-in, plugin, Skill, desktop and MCP tool.
- **CI: verified on the work branch.** At commit `575d13658e7c7d0d492bec8c9b06fe177923b5d1`, Windows checks completed with 418 tests and 0 failures; Linux syntax and Ruff checks also passed. Run: https://github.com/ChillKailh/Mikee/actions/runs/46648782602
- **Main branch: unchanged.** All current work remains on `mikee-unification-work`; no merge has been performed.
- **Runtime limitation:** this CI result is not a live launch/test on the user's Windows machine. UI, microphone, Jarvis playback, Ollama availability, installer and shutdown behavior still require a later controlled Windows validation.


## Audit checkpoint — 2026-12-01 (latest CI)

- The regression test for `remember_project` preview confirms that requesting approval does not create `.mike-ai` or write private project memory before approval. The first Windows run exposed path-spelling differences; the assertion now normalizes both paths using `realpath` and `normcase`, without weakening the side-effect check.
- Latest branch commit: `a961de4d8e1426c5ebe03adc26d49d7b00562fbe`.
- Latest CI run 46660429257 — Windows `tests/run_checks.py`: **419 tests, 0 failures**; Linux Python syntax and Ruff undefined-name/unused-import checks: **passed**.
- Reviewed local Code Agent file access, command execution, project skills and MCP approval policy. Path checks reject traversal, symlink/junction components and known secret paths; editing rejects binary, oversized, non-UTF-8 and secret-bearing files; commands run as argv without a shell, require confirmation and have bounded time/output/cancellation; skill files are size-limited, redacted, validated and atomically replaced; MCP name-based auto-approval is conservative and permanent allowlist persistence is atomic.
- Remaining limitations: these checks do not replace race-resistant filesystem operations against concurrently modified projects; user-approved subprocesses still execute with the user's OS privileges and can access resources beyond the selected project; full unified tool registry and data/integration consolidation remain architectural work. Live Windows desktop, microphone, Jarvis playback, Ollama, installer and shutdown validation require the user's PC.
- Latest CI is green; the earlier failing Windows path assertion is resolved. Main remains unchanged; no merge performed.


## Phase 5/6 checkpoint — knowledge indexing and legacy comparison (2026-12-01)

- **Confirmed data-integrity issue:** folder/document knowledge indexing previously used integer mtime + size as a fingerprint. Same-size content edits with preserved/coarse timestamps could be skipped, leaving stale indexed text.
- **Fix on work branch:** file index fingerprints now use SHA-256 of file bytes, with streaming reads in 1 MiB blocks and an updated fingerprint schema marker (`redacted-v3`). Files that fail fingerprint reads are skipped rather than recorded. This change only affects the derived knowledge index; source files are not changed.
- **Regression test added:** same-length text content is changed while its original mtime is restored; `file_docs()` must produce a different fingerprint and load the updated text.
- **Legacy comparison finding:** the old `ChillKailh/mike` branch `master` contains a deferred PWA handwriting-notebook plan (offline IndexedDB, stylus input, cloud sync via Supabase ForMe, and Mike-side page import). The current Mikee contains the handnotes integration module but not the complete PWA app. This feature is documented as deferred rather than implemented here: it requires explicit decisions about cloud credentials, publishing/hosting, data handling and device testing; no secrets or cloud code were copied.
- CI for the new index-fingerprint fix and regression test is pending at this checkpoint; update this section with the exact result after the latest run completes.


### Legacy feature comparison result

- Compared the legacy `master` README feature sections with the current `Mike/README.md` and module inventory. Voice/hotkeys, quick chat, scenarios/automation, diary/weekly review, Telegram, knowledge, project code agent, screen agent/Vision, settings, tray/autostart, notifications, PC control, and handnotes are represented in current Mikee documentation/modules. The implementation/provider architecture has changed (legacy Claude Code subscription path → local Ollama plus current agents/tools), so provider-specific old assumptions were not copied.
- The only distinct legacy *planned* capability found in its `ПЛАНЫ.md` is the full stylus notebook PWA with offline storage and cloud synchronization. Mikee currently has handnotes import/recognition integration, not the tablet PWA itself. This remains deferred pending explicit product/privacy/cloud/hosting/device decisions.
- This comparison is based on repository docs and source inventory, not live feature-by-feature runtime testing. Phase 6 is therefore marked as documentation/source comparison complete with live validation deferred.


## Final checkpoint for this work session — 2026-12-01

- **Latest code commit validated:** `672c1f610ce780e7af5c138d4f61dfa9457ded02`.
- **CI run 46662937861: SUCCESS.** Windows suite: 422 tests, 0 failures; Linux syntax and Ruff F-checks passed. Link: https://github.com/ChillKailh/Mikee/actions/runs/46662937861
- A prior intermediate commit failed static checks because the new atomic folder-setting code omitted `tempfile`; this import was added in the latest validated commit. The intermediate failure is resolved, not hidden.
- Phase 5 has received targeted data-integrity hardening: SHA-256 file fingerprints catch same-size edits with preserved timestamps; knowledge folder roots reject symlink/junction components; folder settings are written via temp file + fsync + atomic replace; regressions cover fingerprint updates, symlink rejection, and preservation of old settings on replace failure. **Phase 5 remains in progress** because the overall storage/migration/integration consolidation is larger than these focused fixes.
- Phase 6 source/document comparison is complete for this pass; full tablet notebook PWA remains deferred as described above.
- Phase 7 CI regression/static review passed for the latest code. Remaining Phase 1–4 items are not claimed complete: the full unified tool registry is architectural work, and live desktop UI, audio/microphone, Jarvis playback, Ollama, installer, and real-machine shutdown validation require the user's Windows device.
- Branch head after documentation: `7b186ff46ec409efb7a6535105628a00b9e96926`. `main` remains unchanged; no merge performed.


## Follow-up checkpoint — skill cache integrity (2026-12-01)

- **Confirmed data-integrity issue:** the automation-skills cache previously relied on file modification time and size. An edit preserving both could leave an outdated skill loaded.
- **Fix:** `skills.py` now fingerprints regular skill JSON files using SHA-256 streamed in 1 MiB chunks; the cache refreshes on content changes regardless of timestamp/size.
- **Regression:** rewrites a skill with same-length content and restores the original mtime; `load_all()` must return the updated content.
- **Validation:** CI run 46664078698 succeeded — Windows checks: **423 tests, 0 failures**; Linux syntax and Ruff F-checks passed. Run: https://github.com/ChillKailh/Mikee/actions/runs/46664078698
- A first intermediate Linux static check caught an unused local left after changing the fingerprint. It was removed, and the final run for the latest code passed. Main branch is unchanged; no merge performed.


## Follow-up checkpoint — project-scoped session approvals (2026-12-01)

- **Confirmed approval-boundary weakness:** the session-wide "always allow" path for edit tools used an absolute-path string prefix. That could accept sibling paths with similar prefixes and paths routed through symlinks/junctions outside the project.
- **Fix on the work branch:** `session_allow_applies` now resolves project and target paths through `realpath`, normalizes case, and checks the `commonpath` boundary; invalid/cross-drive paths fail closed. It also rejects the project directory itself as an edit target.
- **Regression coverage:** direct in-project file passes; sibling-prefix file, project-root directory and symlinked path outside the project fail. Symlink case skips only when creation is unsupported.
- **CI:** run 46664875933 succeeded on test commit `48fc4ffa0f1f5f763931aaf0a7f190c014417860`: Windows suite **424 tests, 0 failures**; Linux syntax and Ruff checks passed. Link: https://github.com/ChillKailh/Mikee/actions/runs/46664875933
- This is a focused permission-boundary improvement. Full tool registry unification and live application validation remain outstanding.


## Follow-up checkpoint — reminder delivery resilience (2026-12-01)

- **Confirmed failure mode:** an exception from the notification callback could escape the scheduler loop and terminate its daemon thread, preventing later reminders from being delivered.
- **Fix:** each notification callback is isolated; failures are logged and the scheduler continues processing remaining due reminders.
- **Regression:** a callback that fails on the first due reminder must not prevent the second reminder from being delivered.
- **Validation:** reminder validation and atomic-save rollback succeeded (run 46666042500): Windows 427 tests, 0 failures; Linux syntax and Ruff passed. The scheduler callback-exception regression passed Linux syntax/Ruff (run 46666068979). A newer commit validates absolute reminder time boundaries (hours/minutes) and correct midnight/noon handling, with 2 regressions. Linux syntax/Ruff passed (run 46666748468); Windows tests are still installing dependencies/running.
- Main remains untouched; work is confined to the unification work branch.


## Follow-up checkpoint — reminder time-of-day parsing (2026-12-01)

- **Confirmed parsing bug:** the 12-hour suffix logic mishandled `12 вечера` and could silently accept impossible values such as `13 утра`.
- **Fix:** when a day-part suffix is provided, require a 1–12 hour value and convert consistently: day/evening → PM (12 remains 12), morning/night → AM (12 becomes 0). Without suffix, retain 24-hour validation.
- **Regressions:** coverage now includes 12 AM/PM variants, 1 day/evening/night conversions, and invalid suffix-hour values.
- **CI status:** run 46667392322 is testing the code commit; a subsequent test-only commit was pushed, so validation of the latest branch head must be confirmed separately.
- Main remains untouched; no merge performed.


## Follow-up checkpoint — plugin trigger regex hardening (2026-12-01)

- **Risk identified:** Python plugin regex triggers are matched against free-form user text in the main application process; the standard backtracking regex engine has no match timeout.
- **Focused mitigation:** plugin loader rejects common nested-repeat and quantified-alternation patterns, plus backreferences/lookarounds; matching ignores inputs longer than 512 characters. Ordinary safe regex triggers remain supported.
- **Regression coverage:** unsafe regex rejected at plugin reload; oversized command text skipped.
- **CI:** pending for this checkpoint. The mitigation is intentionally conservative and does not sandbox trusted plugin code; plugin scripts still run with Mike's user privileges in their worker process.


## Follow-up checkpoint — plugin regex safety subset (2026-12-01)

- **Risk:** regex plugin triggers use Python's backtracking engine against incoming text. Although triggers are capped at 200 chars and input text at 512, an unrestricted pattern could still consume disproportionate CPU.
- **Mitigation:** `re:` trigger validation now permits only a restricted subset: no backreferences, lookarounds, alternation, nested groups, `+`, `*`, `{…}`, and at most one optional `?`. Invalid or unsupported patterns are rejected on reload. This keeps the supported regex surface deliberately narrow; use multiple literal phrases for complex matching.
- **Compatibility adjustment:** the built-in coin plugin now uses explicit literal phrases rather than its prior alternation/repetition regex. The test fixture for greetings also uses literals.
- **Regression coverage:** direct policy tests accept simple optional literal/group and reject nested/ambiguous repetition, alternation, multiple optionals, lookarounds and unsupported constructs. Loader tests verify malformed/unsafe triggers are rejected. Oversized incoming text is ignored.
- **Documentation:** plugin README and module header explain the supported regex subset and explicitly warn that plugins are trusted code, not sandboxed.
- **CI validation:** intermediate commits exposed test-fixture syntax mistakes and the policy's incompatibility with old example regexes. These were fixed on the work branch. Final code/test commit `55b972a0e2b99eecd1e43b22426ac525f23b231f` passed CI run **46668959139**: Windows suite **435 tests, 0 failures**; Linux syntax and Ruff checks also passed. Run: https://github.com/ChillKailh/Mikee/actions/runs/46668959139. Later commits in this checkpoint only update plugin documentation and this roadmap; code tested by that run is unchanged.
- Main is unchanged; no merge performed.


## Follow-up checkpoint — exact session command approvals (2026-12-01)

- **Permission issue found:** session `always` approvals for Bash/PowerShell were keyed only by the first two whitespace-separated command tokens. Different commands with a shared prefix could reuse the same session key.
- **Fix:** session approval keys now include the full original command string (not whitespace-normalized), so only the exact command approved can reuse the session approval. The existing session gate still rejects shell chaining and confines edit-session approvals to real project paths.
- **Regression:** added test verifies different Bash/PowerShell command strings receive different keys and checks the expected exact Bash key.
- **Validation:** CI run 46669474322 passed on commit `6c1d92cbbfbf14e5073385ab5903c39d07238f35`: Windows suite **436 tests, 0 failures**; Linux syntax and Ruff passed. Run: https://github.com/ChillKailh/Mikee/actions/runs/46669474322.
- **Additional policy hardening:** an ongoing follow-up adds substring rejection for sensitive fragments in MCP tool names (e.g. embedded `secret`, `apikey`, `auth`) and regression cases; its Windows CI is pending.
- Main remains unchanged; no merge performed.


## Follow-up checkpoint — sensitive MCP name fragments (2026-12-01)

- **Additional gap:** sensitive-name scanning initially examined only the operation portion after the server separator; a sensitive fragment in a provider/server prefix could therefore evade the conservative auto-approval filter. The first regression CI (run 46669724433) correctly failed on this case.
- **Fix:** sensitive fragments are now checked against all tokens in the full MCP tool name before read-operation classification. Mutating verbs remain checked in the operation name. This is intentionally conservative and can reject benign names containing sensitive substrings.
- **Regression:** added cases for embedded secret/API-key fragments and a sensitive server prefix.
- **Validation:** final code commit `f3320f91bcf2b93046cdb433393c854bacd32d85` passed CI run **46670029423**: Windows suite **436 tests, 0 failures**; Linux syntax and Ruff passed. Run: https://github.com/ChillKailh/Mikee/actions/runs/46670029423.
- The earlier failure was retained in the CI history and fixed; it was not hidden. Main remains unchanged; no merge performed.


## Follow-up checkpoint — MCP approval preview privacy (2026-12-01)

- **Gap:** the MCP confirmation preview redacted names such as `secret`, `token`, `password`, `credential`, `auth`, and key-specific fields, but a field named simply `private` or `privateData` could show its value.
- **Fix:** sensitive-field regex now redacts any field-name fragment `private` as well. This also makes MCP env/header config require DPAPI-backed references for names containing that fragment (intentionally conservative).
- **Regression coverage:** `_safe_args` verifies both `private` and camel-case `privateData` values are hidden, while preserving the existing Authorization, depth, list, and string bounds.
- **Validation:** CI run **46670903012** on test commit `a9373de7a83e9828b58c5209c1fd7ecaaa31d00c` passed. Windows suite: **436 tests, 0 failures**; Linux syntax and Ruff passed. Run: https://github.com/ChillKailh/Mikee/actions/runs/46670903012. Diagnostics artifact was inspected and confirms `Тестов: 436, упало: 0; ИТОГ: всё в порядке`.
- Main remains unchanged; no merge performed.


## Follow-up checkpoint — search privacy and concurrent skill execution (2026-12-01)

- **Search-query privacy:** expanded credential-label detection for session IDs, OAuth/authentication labels, private-key labels, and bearer-style values. Regression inputs cover session, refresh token, OAuth authorization/Bearer, private key, email and prior password cases. CI run **46671650015** passed on code commit `11624d65d03b4d9e8e4d99880e2edfdac05dc1c1` and test commit `92ea37d6fa2e815b6d8aacf8d93ff13801a0055c` (Windows and Linux syntax/Ruff).
- **Skill recursion race:** recursion-depth tracking was process-global; independent concurrently executing skills could be incorrectly treated as nested/self-recursion when another worker was already at the maximum depth. Replaced with thread-local depth while preserving same-thread recursion limit and restoration.
- **Regression:** a controlled concurrency test holds one recursive skill at maximum nesting and confirms a separate thread can execute an independent skill.
- **Validation:** CI run **46672048247** passed on final code/test commit `851ae6bf947e42cb94fe013ac5fcaee811fe0270`: Windows mandatory checks **437 tests, 0 failures**; Linux syntax and Ruff passed. Diagnostics artifact `mike-ci-diagnostics` was downloaded and inspected; it reports `Тестов: 437, упало: 0; ИТОГ: всё в порядке`. Run: https://github.com/ChillKailh/Mikee/actions/runs/46672048247.
- Main remains unchanged; no merge performed.


## Follow-up checkpoint — atomic plugin registry reload (2026-12-01)

- **Race found:** `plugins.reload()` cleared and repopulated the global registry in-place. Concurrent command matching/execution could observe an incomplete plugin list during reload.
- **Fix:** reload now builds a private snapshot and atomically publishes registry/errors under a state lock; reload operations serialize separately. Readers see the previous complete registry until the new snapshot is ready.
- **Regression test:** `test_reload_publishes_registry_atomically` pauses a loader during reload, confirms the old registry remains visible and the new plugin is absent, then verifies the completed reload publishes the new plugin.
- **Validation:** Linux syntax/Ruff check passed in CI run **46673152592**. Windows job has remained in `Установить зависимости Mike` without completing; the full unittest result is therefore **pending/unverified** for this checkpoint. CI run: https://github.com/ChillKailh/Mikee/actions/runs/46673152592.
- Main remains untouched; no merge performed.


## Follow-up checkpoint — CI failure classification hardening (2026-12-01)

- **False-green risk:** Linux test checks previously classified a failure as Windows-only if any substring (such as `webview` or `windll`) appeared anywhere in the traceback. This could hide an unrelated assertion failure when the traceback mentioned a platform dependency in source context.
- **Fix:** classify only the final exception line; match exact missing-module exceptions against a known Windows dependency set (plus the `win32*` family) and exact ctypes `windll`/`WinDLL` absence. Ordinary assertions and near-match module names remain real failures.
- **Regression tests:** 3 tests cover exact platform dependency classification, exact ctypes API absence, and non-classification of unrelated failures/source mentions.
- **Validation:** latest code commit `9201c5dde1023ad3384404d3e9f901c94cd4b104`, CI run **46675232681 SUCCESS**: Windows `tests/run_checks.py` **441 tests, 0 failures**; Linux syntax and Ruff checks passed. Diagnostic artifact was downloaded and inspected; it reports `Тестов: 441, упало: 0; ИТОГ: всё в порядке`. Run: https://github.com/ChillKailh/Mikee/actions/runs/46675232681.
- `main` remains unchanged; no merge performed.


## Follow-up checkpoint — voice restoration and dictation reliability (2026-12-01)

- **Voice restoration:** when cancelling shutdown, microphone restart failure could propagate and abort the rest of the background-service restoration. The recovery path now catches microphone start failures, turns wake mode off, updates the UI, and returns a failure result without interrupting other recovery work. CI run **46675831542 SUCCESS** on commit `fab8898c7749b7773b18ae6c0744250645f6e438`: Windows **442 tests, 0 failures**; Linux syntax/Ruff passed. Diagnostics were inspected: `Тестов: 442, упало: 0; ИТОГ: всё в порядке`. Run: https://github.com/ChillKailh/Mikee/actions/runs/46675831542.
- **UI dictation when wake mode is off:** discovered that `Mic.start()` intentionally refuses to open the persistent wake listener while wake mode is disabled, but UI dictation was relying on that method to start recording. Added `Mic.start_temporary()` with explicit ownership semantics, used it for one-shot UI dictation when wake mode is off, and added regressions for successful temporary start/cleanup and start-failure cleanup.
- **Latest validation:** code/test commit `472333e72441ae2f67a461490d0d1d10059c48cc`. Linux syntax and Ruff checks passed; Windows test job **46676150298 is still running at the dependency-install stage**, so the latest full Windows test count remains pending. Earlier successful tests are reported above and do not yet validate the temporary-dictation change.
- Main remains unchanged; no merge performed.


## Follow-up checkpoint — temporary microphone dictation and join-helper robustness (2026-12-01)

- **Dictation CI result:** Windows run **46676150298 SUCCESS** on commit `472333e72441ae2f67a461490d0d1d10059c48cc`. The diagnostics artifact was downloaded and inspected: **444 tests, 0 failures**; Linux syntax and Ruff checks also passed. Run: https://github.com/ChillKailh/Mikee/actions/runs/46676150298.
- **New lifecycle edge case:** joining an unstarted `threading.Thread` raises `RuntimeError`; `join_threads_until_timeout` now skips thread objects with no `ident`, while still joining started workers and excluding the current thread. Added a separate lifecycle regression-test module.
- **Latest validation pending:** code commit `4a5e164d126b0719c2795d7b6b111d1a8c521b49`; test commit `2739e3ded7042617499ff86a000ddca08b33522f`. Windows job is currently installing dependencies; Linux syntax/Ruff already passed. Full unittest validation is pending at CI run **46676852988**: https://github.com/ChillKailh/Mikee/actions/runs/46676852988.
- Main remains unchanged; no merge performed.


## Follow-up checkpoint — lifecycle join compatibility (2026-12-01)

- The first Windows run after the unstarted-thread fix failed **5 tests** because the helper's new `ident` check assumed real `threading.Thread` objects; existing lifecycle unit tests use lightweight fake workers without that attribute. This regression was caught in CI, not concealed.
- **Correction:** `join_threads_until_timeout` now skips only workers whose `ident` is explicitly `None`; fake thread-like workers without an `ident` attribute retain the previous join behavior. This preserves the new unstarted-real-thread handling and compatibility with test doubles.
- Code commit: `b4d1f90f500a4c763f5b60b0a8c4858c1a5cc623`. Linux syntax and Ruff checks passed on CI run **46677290054**; Windows unittest job is still pending at dependency installation. Link: https://github.com/ChillKailh/Mikee/actions/runs/46677290054.
- The full Windows test count remains **unverified for the latest commit** until that job completes.
- Main remains unchanged; no merge performed.


## Follow-up — MCP auto-approval boundaries (2026-12-01)

- Expanded the conservative read-only auto-approval name scan so credentials/tokens, API-key/API terms, account/identity, billing/payment/invoice tool names require explicit approval. The existing read-only verbs and user-approved permanent allowlist remain separate; this is a name-based safeguard, not a substitute for provider schemas or a unified permission registry.
- Added regression assertions for sensitive names in the manual integration command script, then recognized those assertions were not part of CI's unittest discovery. Added dedicated `test_integration_policy.py` unit tests so CI automatically checks clear read-only names, credential/account/financial names, mixed/write actions and invalid names fail-closed.
- Validation of policy code commit `35ec76f13d407c412e50325d75dc338539a7d72e`: CI run **46677929036 SUCCESS**, Windows tests **447, 0 failures**; Linux syntax and Ruff passed. Diagnostic artifact was downloaded and inspected: `Тестов: 447, упало: 0; ИТОГ: всё в порядке`. This run predates the new dedicated unittest module, so it does not validate that test file yet.
- CI run **46677936981 SUCCESS** for integration-script regression edits; the separate unittest module commit `4a40c0b762ffa07088e9f730a8507dabf1ac38aa` is currently pending its own CI run.
- Main remains unchanged; no merge performed.


## Follow-up — dedicated MCP policy tests verified (2026-12-01)

- Dedicated CI-discovered tests were added in `Mike/tests/test_integration_policy.py` (5 unittest methods). This corrects the earlier manual-script-only regression assertions: the policy tests now run automatically in `tests/run_checks.py` discovery.
- **CI run 46678255461 SUCCESS** on commit `4a40c0b762ffa07088e9f730a8507dabf1ac38aa`: Windows **452 tests, 0 failures**; Linux syntax and Ruff checks passed. Downloaded and inspected diagnostic artifact: `Тестов: 452, упало: 0; ИТОГ: всё в порядке`. Link: https://github.com/ChillKailh/Mikee/actions/runs/46678255461.
- This confirms the new test module and policy logic pass on the CI Windows runner. The live user's Windows desktop remains untested.
- Main remains unchanged; no merge performed.


## Follow-up — CI dependency caching and developer guidance (2026-12-01)

- Windows CI now caches pip dependencies keyed by `Mike/mike/requirements.lock`; the developer README documents the cache. This is a safe workflow-only optimization.
- **Run 46678735525 SUCCESS** on workflow commit `5a0dbb5d0ebc5544b24bd9479a3c92a812f9a112`: Windows **452 tests, 0 failures**; Linux syntax and Ruff passed. Diagnostics were downloaded and inspected. Link: https://github.com/ChillKailh/Mikee/actions/runs/46678735525.
- **Run 46678823095 SUCCESS** on README commit `3d881f3d0cc918d9eadea26f98312497dab9990b`: Windows **452 tests, 0 failures**; Linux syntax/Ruff passed. Diagnostics were downloaded and inspected. Link: https://github.com/ChillKailh/Mikee/actions/runs/46678823095.
- Cache was verified by CI configuration on a fresh workflow run; future repeat runs should benefit from the dependency cache.


## Follow-up — screen-agent sensitive-input guard (2026-12-01)

- The screen agent's secret-input refusal now considers the user's task as well as the model's target, thought and proposed text; detection covers password, PIN, OTP/verification, card, 2FA and related secret terms. This prevents a generic-looking text-entry step from bypassing the guard when the original task itself explicitly requests secret entry.
- Added dedicated unit tests for secret terms in task context, target labels, proposed text, and ordinary text; added a PIN-specific regression after correcting the word-boundary expression.
- **Run 46679014022 SUCCESS** on code commit `ed972deddee0ca78bd0a806bc631675f577d916e`: Windows **452 tests, 0 failures**; Linux syntax/Ruff passed. Link: https://github.com/ChillKailh/Mikee/actions/runs/46679014022.
- **Run 46679037766 SUCCESS** on test commit `975f1c8dcd351a1568f6610134f779ec9830737e`: Windows **456 tests, 0 failures**; Linux syntax/Ruff passed; diagnostic artifact was inspected. This run preceded the final PIN-regex correction and PIN-specific test.
- **Run 46679514835 SUCCESS** on commit `a1fd74ff56bac105fe3ee7fbc6f5454dc0f0941f`: Windows **456 tests, 0 failures**; Linux syntax/Ruff passed. Diagnostic artifact was inspected and confirmed `Тестов: 456, упало: 0; ИТОГ: всё в порядке`. This run validates the corrected PIN word-boundary regex and the four guard tests. Link: https://github.com/ChillKailh/Mikee/actions/runs/46679514835.
- **Run 46679584898** (fifth PIN-specific regression test) is in progress; final latest-test verification remains pending.
- Main remains unchanged; no merge performed.


### Regression caught by the PIN-specific test — correction (2026-12-01)

- CI run **46679584898 FAILED** on commit `4df2bdb8e4de2d62703e3a5921d45d1df7ef98fe`: Windows **457 tests, 1 failure**. The new PIN-label test exposed that the word-boundary expression still contained two backslashes in the Python raw regex string, so literal “PIN” was not matched. Diagnostic artifact was downloaded and inspected; failure was exactly `test_pin_label_is_sensitive`, not an unrelated test.
- **Correction:** changed the regex source to a single backslash before `b`, verified the actual file bytes/code points, and confirmed the source now contains `pin\\b` (one literal backslash in the Python source). Code commit: `1bf6f053b5b99fd280ca02b8e589f5d2ba190da1`.
- **Correction verified:** CI run **46680056766 SUCCESS** on commit `1bf6f053b5b99fd280ca02b8e589f5d2ba190da1`; Windows **457 tests, 0 failures**; Linux syntax/Ruff passed. Diagnostic artifact inspected: `Тестов: 457, упало: 0; ИТОГ: всё в порядке`. PIN regression is now passing. Link: https://github.com/ChillKailh/Mikee/actions/runs/46680056766.


## Follow-up — broader personal-data auto-approval block (2026-12-01)

- Expanded the MCP name-based sensitivity scan beyond credentials, API, accounts and finance to personal/user/profile/email/contact/phone/address/PII terms. Clearly read-only search/list/get tools that refer to private identity or contact data should now ask first; service-name prefixes remain subject to the same scan.
- Added a dedicated unittest for user-profile, contacts, email-address and personal-data names. CI run **46680518777 SUCCESS** on policy commit `1d9931cf046d57667b5a498d1516636cc292431e`; run **46680532149 SUCCESS** on test commit `5f3789595584581f5c50ec5e15646ec881b2f58f`. Windows tests and Linux syntax/Ruff passed. Diagnostic artifact was downloaded and inspected: **458 tests, 0 failures**; `ИТОГ: всё в порядке`. Link: https://github.com/ChillKailh/Mikee/actions/runs/46680532149.


## Follow-up — MCP security regression suite (2026-12-01)

- Added `Mike/tests/test_mcp_security.py` with unit tests for config normalization, local vs remote HTTP policy, duplicate names, unknown fields, sensitive env/header DPAPI references, URL credential/query/fragment rejection, private/local hosts, server-count limit, DNS private-address rejection, safe DNS error text, and the pinned-network backend's origin guard and checked-IP failover. All network-dependent behavior is mocked; no external request is made by these tests.
- **Run 46682011698 SUCCESS** on commit `9d9ee43ae27f619128c221d031b18237ba26175f`: Windows **475 tests, 0 failures**; Linux syntax and Ruff passed. Diagnostics were downloaded and inspected. Link: https://github.com/ChillKailh/Mikee/actions/runs/46682011698. Additional mixed-DNS, empty-DNS and IPv4-mapped IPv6 regression tests were added in commit `6d073dac1ca4a69d2cdad5c222cf8572b1810d73`. **Run 46682485381 SUCCESS**: Windows **478 tests, 0 failures**; Linux syntax and Ruff passed; diagnostics inspected. Link: https://github.com/ChillKailh/Mikee/actions/runs/46682485381.


## Follow-up — integration allowlist persistence tests (next audit item)

- MCP validation and DNS-pinning regression coverage is now green at 478 tests. Added 7 unittest methods for the explicit integration auto-approval allowlist: malformed/missing JSON fail-closed behavior, shape and entry filtering, sorted/deduplicated round-trip writes, atomic replace failure preserving prior contents and cleaning temp files, concurrent additions, and invalid input handling. Commit `027cab2877cb790a8318596e68db8753faaf8220`. **Run 46682991674 SUCCESS**: Windows **485 tests, 0 failures**; Linux syntax/Ruff passed; diagnostic artifact inspected. Link: https://github.com/ChillKailh/Mikee/actions/runs/46682991674. These are test-only changes and preserve existing explicit-user-consent semantics.

## Audit checkpoint — MCP policy and data migration review (2026-12-01)

- **Run 46682991674 SUCCESS:** Windows **485 tests, 0 failures**; Linux syntax and Ruff passed; diagnostic artifact inspected. The test count includes 7 new allowlist-persistence tests. Link: https://github.com/ChillKailh/Mikee/actions/runs/46682991674.
- Added regression coverage for explicit integration allowlist: malformed or wrong-shaped files fail closed, invalid entries are filtered, writes sort/deduplicate, failed atomic replace preserves previous contents and removes temporary files, and concurrent additions are not lost.
- Reviewed existing `paths.py` migration/seed tests: they already cover old-document copying without overwrite, one-time markers, symlink/junction skipping and rejection, bundled data seeding without clobbering user data, and experts-registry merge. No duplicate test-only work was added to these already-covered paths.
- Next focused review: UI bridge action dispatch and external entry points. Live interaction remains a Windows-only manual validation item.
- Main remains unchanged; no merge performed.


## Phase 4 review — tool permission surfaces mapped (2026-12-01)

- Completed a static inventory of Built-in command routing, Code Agent, Screen Agent, MCP, local Plugins, Skills and the UI/Desktop bridge. Existing approval/safety boundaries, trust assumptions, test coverage, limitations and a phased registry plan are documented in [`docs/MIkee-tool-permissions-audit.md`](MIkee-tool-permissions-audit.md).
- This is review/documentation only: no runtime behavior or permission defaults were changed. The audit explicitly avoids treating user-approved shell commands or local plugin/skill code as sandboxed.
- Next architectural work is to define tested tool-descriptor and policy contracts first, then migrate MCP and Code Agent adapters incrementally. A large-bang registry refactor is deferred.


## Phase 4 — registry contract prototype (2026-12-01)

- Added `Mike/mike/tool_registry.py`: immutable metadata descriptor, thread-safe registry, and fail-closed permission decision contract. The descriptor validates stable identifiers, origin/effect categories, and only allows explicit auto-approval for non-sensitive reads from built-in or MCP origins; plugins, skills, desktop, code-agent and screen-agent cannot self-opt into automatic approval.
- Added `Mike/tests/test_tool_registry.py` with 14 contract tests for default-deny, explicitly configured read-only, mutating/sensitive operations, trusted-origin restrictions, metadata and type validation, duplicate registration, unknown-tool fail-closed, snapshots and unregister. The follow-up validation also makes invalid type inputs fail closed.
- **No runtime dispatcher was changed.** The new registry is currently a tested architectural contract/prototype. The MCP name heuristic now feeds its read-candidate result through this descriptor policy as a first narrow adapter; the runtime confirmation defaults and heuristic semantics remain unchanged. This is not yet a full shared permission system. CI validation of the adapter is pending.
- CI for initial registry commits `8d6cdee9a43563cb5a38cb6373d2c164d96ff1c6` and `d0a70e3aa4745921405229cc9dc1996f773f552e`, plus hardening commits `35a26b4dc4b5616f2a4b57dd2dd76806fc8d2fbd` and `8d944083aedf2ab179fe4df89079ccb2add6bed4`, is pending validation.


## Phase 4 — Code Agent registry adapter (2026-12-01)

- Code Agent request-local tool definitions now receive metadata descriptors via `_registry_for_tools()`; the runtime verifies that every dispatched local tool is registered and that read-tool auto-approval passes the registry decision.
- Read tools are explicitly classified; file writes, project-memory updates and command execution remain non-auto-approved in the descriptor and continue through the existing permission/mode checks. The `acceptEdits` user-selected mode remains a separate explicit authorization; shell/program commands still require individual confirmation.
- Added tests for read vs write/system classification and plan-mode inventory. This is a narrow adapter, not a full runtime registry: handlers, MCP, plugins, skills, built-ins and desktop actions are not all unified yet.
- **Run 46684942439 SUCCESS** on commit `2e189c20bcca1cbd0a6f5128d37cef4a6d03b9e5`: Windows **502 tests, 0 failures**; Linux syntax/Ruff passed; diagnostic artifact inspected. Link: https://github.com/ChillKailh/Mikee/actions/runs/46684942439.


## Session checkpoint — current work branch state (2026-12-01)

- **Latest code validation:** CI run **46684942439 SUCCESS**, Windows **502 tests, 0 failures**; Linux syntax and Ruff passed; diagnostic artifact inspected. The latest validated code SHA is `2e189c20bcca1cbd0a6f5128d37cef4a6d03b9e5`; subsequent commits in this session are documentation only.
- **Branch compare:** `mikee-unification-work` is **242 commits ahead, 0 behind** `main`, with 41 changed files in the compare result. `main` remains at `db0bac91034f3506c130e5150096a49a171a7ebe`; no merge has occurred.
- **Added this session:** MCP personal-data auto-approval hardening and 478-test security coverage; atomic/concurrent allowlist regression tests; metadata-only tool registry contract and MCP adapter; Code Agent request-local descriptor adapter and 502-test validation; permission-surface audit document.
- **Not finished:** the unified registry is still incremental; built-ins, Plugins, Skills, Desktop/UI and Screen Agent remain on their existing dispatch/permission paths. Full live Windows validation and remaining phases 1–5 are still open.


## Phase 4 follow-up — registry contract robustness (2026-12-01)

- Corrected the descriptor module documentation to distinguish implemented narrow adapters (MCP candidate policy and Code Agent request-local dispatch) from subsystems still on their own policy paths.
- Added concurrent registry tests: 40 distinct registrations must be preserved, and 8 simultaneous attempts to register the same ID must result in exactly one success and seven duplicate rejections. This verifies locking behavior instead of relying only on sequential tests.
- The first CI attempt for these tests exposed a syntax/layout issue in the test itself; it was corrected. A subsequent intermediate commit also failed syntax validation. These failures were investigated and not masked. Final validation run 46686933068 SUCCESS: Windows 504 tests, 0 failures; Linux syntax and Ruff passed. Diagnostic artifact checks.log was downloaded and inspected; it reports 504 tests and zero failures. Link: https://github.com/ChillKailh/Mikee/actions/runs/46686933068
- Registry auto-approval policy currently permits explicit non-sensitive read descriptors from builtin, mcp, and code_agent origins. plugin, skill, desktop, and screen_agent are excluded from auto-approval. Descriptors alone do not sandbox code or change unmigrated runtime behavior.


## Phase 4 follow-up — descriptor metadata validation (2026-12-01)

- Registry metadata validation now rejects control characters in titles and in descriptions, while allowing newline/tab in descriptions for readable documentation. Added regression tests for NUL, other controls, and permitted whitespace.
- Final CI run 46687625109 SUCCESS on commit 4d5a5fa70adedf01e10c6765562a6266aabeff5d: Windows **505 tests, 0 failures**; Linux syntax and Ruff passed. Downloaded diagnostic artifact and inspected checks.log; it reports 505 tests and zero failures. Link: https://github.com/ChillKailh/Mikee/actions/runs/46687625109
- Note: commit 20e0334d8af5d1fff6579d7f2c355df27c5bda2a added the validation and tests; a subsequent correction changed the test literals so they truly contain control characters, not escaped text. The green run validates the corrected commit.


## Phase 3/4 follow-up — screen-agent sensitive input guard (2026-12-01)

- Expanded the screen-agent input refusal patterns to cover passcode, credit card, bank account, security/access/authentication/backup codes, recovery phrases and private keys, alongside the prior password/PIN/CVV/OTP/2FA terms. The guard checks the user's task and proposed action context; ordinary text remains allowed.
- Added regression coverage for common sensitive-field labels. The regex word-boundary for PIN was explicitly checked and corrected before CI.
- CI run 46688205663 SUCCESS: Windows **506 tests, 0 failures**; Linux syntax and Ruff passed. Downloaded diagnostic artifact and inspected checks.log. Link: https://github.com/ChillKailh/Mikee/actions/runs/46688205663


## Phase 1/4 follow-up — common sensitive-text sanitizer (2026-12-01)

- Expanded the shared sensitive-text sanitizer to redact credential/payment/security field labels such as passcode, PIN, CVV/CVC, credit-card number, bank account, security/access/authentication/backup code, recovery phrase and seed phrase when followed by a value.
- Added a dedicated regression test module covering seven named sensitive fields and ordinary non-sensitive text. The new cases were checked locally against the regex and then validated in CI.
- CI run 46688782566 SUCCESS: Windows **508 tests, 0 failures**; Linux syntax and Ruff passed. Downloaded diagnostic artifact and inspected checks.log. Link: https://github.com/ChillKailh/Mikee/actions/runs/46688782566


## Phase 3/4 follow-up — risky action confirmation coverage (2026-12-01)

- Expanded Screen Agent's risky-action text classification to include English transfer, withdraw, cancel, refund, close-account, delete-account and revoke terms in addition to the prior destructive/send/payment/command patterns.
- Added regression coverage through Agent.needs_confirm: these action labels require confirmation; an ordinary article-opening click does not.
- The first commit in this sequence did not replace the regex due to an escaped-text mismatch; it was corrected in the follow-up commit before the final CI pass. Final run 46689521063 SUCCESS: Windows **509 tests, 0 failures**; Linux syntax and Ruff passed. Downloaded diagnostic artifact and inspected checks.log. Link: https://github.com/ChillKailh/Mikee/actions/runs/46689521063


## Phase 4 follow-up — MCP personal-data auto-read regressions (2026-12-01)

- Added further negative tests to ensure read-oriented tool names do not auto-approve when they reference user profiles, contacts, accounts, customer emails, personal data, phone numbers, addresses or PII.
- Final CI run 46690101211 SUCCESS: Windows **509 tests, 0 failures**; Linux syntax and Ruff passed. Downloaded diagnostic artifact and inspected checks.log. Link: https://github.com/ChillKailh/Mikee/actions/runs/46690101211


## Phase 3/4 follow-up — bilingual risky-action coverage (2026-12-01)

- Screen Agent risky-action confirmation patterns now also include Russian cancellation/refund/account closure/access revocation phrases. Tests cover English and Russian labels, plus a harmless click target.
- An intermediate CI run (46690739281) failed syntax validation because the test edit inserted a literal newline escape into Python source. This was diagnosed and fixed; the subsequent final run 46690925327 SUCCESS validates the correction. Windows **509 tests, 0 failures**; Linux syntax and Ruff passed. Diagnostic artifact inspected. Link: https://github.com/ChillKailh/Mikee/actions/runs/46690925327


## Phase 1/4 follow-up — sensitive project-path regression coverage (2026-12-01)

- Expanded the existing project-path refusal regression list to cover .envrc/.env.local, credentials.toml, id_ed25523, service-account/default-credentials JSON and terraform.tfstate alongside prior .npmrc/.pypirc, secret directories, private key and database files. No path-policy code was changed in this checkpoint.
- CI run 46691572283 SUCCESS: Windows **509 tests, 0 failures**; Linux syntax and Ruff passed. Diagnostic artifact inspected. Link: https://github.com/ChillKailh/Mikee/actions/runs/46691572283


## Phase 4 follow-up — registry auto-approval origin gate (2026-12-01)

- Centralized the allowed auto-approval origins (builtin, MCP, Code Agent) and applied the origin allowlist in the decision path as defense in depth, in addition to descriptor validation.
- Added regression coverage for each allowed origin. CI run 46692143204 SUCCESS: Windows **510 tests, 0 failures**; Linux syntax and Ruff passed. Downloaded diagnostic artifact and inspected checks.log. Link: https://github.com/ChillKailh/Mikee/actions/runs/46692143204


## Phase 4 follow-up — conditional skill-read inventory (2026-12-01)

- Added registry regression for the Code Agent's load_skill read descriptor when skills are actually available. The first test incorrectly expected the conditional skill tool in an inventory with no project/skills; CI caught this. Test now mocks a nonempty skill catalog and verifies the descriptor, preserving conditional availability.
- Final run 46693296802 SUCCESS: Windows **511 tests, 0 failures**; Linux syntax and Ruff passed. Downloaded diagnostic artifact and inspected checks.log. Link: https://github.com/ChillKailh/Mikee/actions/runs/46693296802


## Consolidated checkpoint — extended work session (2026-12-01)

- Latest code-validation commit: 2d6a7a1191d869ad9c0eeaeca2ecc6bcf0e4de86; latest CI run **46693296802 SUCCESS** with **511 Windows tests, 0 failures**, Linux syntax and Ruff passed; diagnostic artifact inspected. Subsequent commit b7205e27e766dffc1f495528b92ba4f4d2a43b95 updates documentation only.
- Work branch compare to main: **274 commits ahead, 0 behind, 42 files changed**. Main SHA remains db0bac91034f3506c130e5150096a49a171a7ebe; no merge.
- Added/expanded this session: registry concurrency tests, descriptor control-character validation, explicit origin allowlist at descriptor and decision layers, conditional load_skill read inventory test, common secret-field sanitizer coverage, Screen Agent sensitive-input and risky-action confirmation coverage in English/Russian, MCP personal-data auto-read negative cases, sensitive project-file path regression list.
- Several intermediate CI failures were surfaced and corrected: malformed concurrency-test syntax, incorrect control-character test literals, Screen Agent test-source line escape, and an overly broad load_skill inventory assumption. They are documented at their checkpoints; none were suppressed or bypassed.
- Still incomplete: full tool runtime unification, built-in/Plugins/Skills/Desktop registry dispatch, full Phase 1–5 architecture/data consolidation, and real Windows hardware validation (UI/audio/voice/Ollama/installer/shutdown). No claim that these are completed.


## Phase 1 follow-up — credential path hardening (2026-12-01)

- Expanded `SECRET_NAMES` to cover common OAuth/auth JSON files, vault token names, and secrets YAML/TOML files. Added sensitive directory exclusions for `.secrets`, `secrets`, and `vault`.
- Regression coverage expanded for `.envrc`/`.env.local` variants, OAuth/auth files, client-secret JSON, secret directories, service-account/default-credential files, Terraform state, private-key containers, and case variants.
- An intermediate test-file edit produced syntax failures; logs identified the exact malformed test source. Restored `test_mike.py` from the previously green checkpoint and reapplied only the intended regression additions. Final CI run **46694906843 SUCCESS**: Windows **511 tests, 0 failures**; Linux syntax and Ruff passed; diagnostic artifact inspected (`checks.log`: 511 tests, 0 failures, all checks OK). https://github.com/ChillKailh/Mikee/actions/runs/46694906843
- Validated code commit: `e4cee3cab501590c69753aa30574af3f530b88ed`. Current branch compare: **282 ahead, 0 behind**, 42 changed files; main remains `db0bac91034f3506c130e5150096a49a171a7ebe`. Work remains unmerged.


## Phase 4 follow-up — broader identity/location MCP name guard (2026-12-01)

- Extended the conservative MCP read-candidate name filter to refuse auto-approval for passport, SSN/social-security, national identity, birth-date, tax, location/geolocation/GPS and IP-address-related tool names (English and Russian fragments). This remains a name-only heuristic and does not replace explicit confirmations or the registry origin gate.
- Added regression names for passport number, SSN, national ID, birthdate, tax records, location, GPS coordinates and IP address.
- Changes committed to the work branch: policy commit d089732ab8534177c44a91ad982d55f259a7eb33; test commit e4363483a526fa7d1fadaaeb5dd89ffd03ec4504; token coverage follow-up c5f5dcc6f7215069ae2111dcca028e4bd55582fd.
- **Validation pending:** GitHub combined-status query currently returns no checks for the new commit, and this session has no repository checkout to execute the Windows suite locally. Latest verified CI checkpoint remains run 46694906843 SUCCESS (511 Windows tests; syntax and Ruff passed). Do not treat this new regression set as CI-validated until checks run.


### Additional regression checkpoint — Russian identity/location tool names

- Added test names for Russian passport, geolocation and birth-date tool descriptions/names to the sensitive MCP auto-approval regression suite.
- Commits: 158da5865b854e2140d0407ba0da284bd8cae406 (tests); previous policy hardening commits d089732ab8534177c44a91ad982d55f259a7eb33 and c5f5dcc6f7215069ae2111dcca028e4bd55582fd.
- Validation remains pending: GitHub combined status returned no checks for commit 158da5865b854e2140d0407ba0da284bd8cae406; cannot run Windows tests locally in this session. Latest verified CI before this sequence remains 511 tests, 0 failures (run 46694906843).


### Regression-test source correction (2026-12-01)

- During review of the Russian MCP sensitivity test additions, detected four literal `\\n` escape sequences accidentally inserted into Python source in the positive read-name test tuple; this would make the test file syntactically invalid.
- Corrected those sequences to actual source newlines in commit `951ae333aa35cde4cd01616b1526f5ed06ec1759` and re-reviewed the returned file content for remaining literal escape sequences (none remain in that file).
- Validation is still pending: combined status and workflow-run queries returned no checks for this commit. No local repository checkout is available for running Python/Windows suite. Main remains untouched; branch currently 298 ahead, 0 behind, 42 changed files.


### Russian birth-data MCP heuristic follow-up (2026-12-01)

- Code review found the Russian `get_date_рождения` style was not matched by the earlier phrase fragment because tokenization splits phrase fragments; the earlier `получить_дату_рождения` test was not an effective read-prefix regression (its verb was not in the English read-verb allowlist).
- Added `рожд` as a conservative sensitive fragment and a read-prefixed regression `mcp__provider__get_date_рождения`.
- Commits: policy `de9c7865d5209eda9b4f1e37fec49a0e0e34a8ea`; regression `b095a0e900cfcce1b6dbe0de76a8f121a13fcaaa`.
- Validation pending: status/run queries have returned no CI checks; this environment has no checkout to run the suite. Source-level review only; latest confirmed green CI remains run 46694906843 (511 tests).


### Development continuation checkpoint (2026-12-01)

- Recompared work branch with `main`: **303 commits ahead, 0 behind; 42 changed files** at review time. Main was not modified and no merge was performed.
- Reviewed the MCP name heuristic, regression tests, registry descriptor/evaluation contract, and Code Agent adapter entry points. Sensitive identity/birth-data checks are conservative and mixed-language handling is covered by the current test source; registry remains metadata-only and unmigrated subsystems continue on their existing permission paths.
- Current CI lookup for the latest roadmap commit yielded no workflow runs/status checks. No checkout is available for local execution; therefore latest additions remain unvalidated by CI. The latest known confirmed green checkpoint remains run 46694906843 (511 tests, syntax/Ruff green). Source-level review only this session.
- Next work should prioritize small adapter integrations with explicit tests and a validation path, not broad registry rewrites. Remaining roadmap work is unchanged: unify dispatch for built-ins/plugins/skills/desktop actions, consolidate phases 1–5, and perform real Windows hardware validation.


## Phase 1 follow-up — persisted MCP allowlist validation (2026-12-01)

- Hardened persisted integration allowlist validation: maximum 5,000 entries, maximum 200 characters per name, control-character rejection; malformed files fail closed as a whole instead of silently filtering and retaining a subset. Writer continues to sort/deduplicate valid values and atomically replace files; oversized writes are refused.
- Added regression coverage for control characters, oversized names and entry-count caps. Updated existing malformed-file expectation to match the stricter fail-closed contract.
- Intermediate CI failures were investigated from the uploaded diagnostics, not hidden: two failures showed an obsolete filtering expectation and incorrect escaped control-character literals; another syntax check caught a literal escaped newline in the test source. Corrected the expectations/literals and re-ran CI.
- Final validated commit `951ae333aa35cde4cd01616b1526f5ed06ec1759`, workflow run **46696620044 SUCCESS**: Windows **513 tests, 0 failures**; Linux syntax and Ruff passed. Downloaded diagnostic artifact and inspected `checks.log` (513/0, all checks OK). https://github.com/ChillKailh/Mikee/actions/runs/46696620044


## Phase 4 follow-up — mixed-language birth-data tool names (2026-12-01)

- Code review found a narrow false-negative in the conservative MCP auto-approval heuristic: a mixed-language tool name combining English `birth` with Russian `рождения` was not covered by the existing English birth/date or Russian date/birth checks.
- Added a mixed-language identity-sensitive name combination check and a regression case `get_birth_рождения`. Existing read-oriented birth-rate statistics names remain intentionally allowed by the more specific checks.
- Commits: policy `2803c1f1426958647797f93df4e024aa5f1687af`; regression `7fd931277cfa080fe3d043c0168e40f52d7afb5d`.
- CI run **46697973887** was observed `in_progress` for the regression commit at the time of this checkpoint. No local checkout is available for running tests here; validation is pending completion of that workflow. Source review confirms the new check and test are present.
- Branch compare at this checkpoint: **312 commits ahead, 0 behind** `main`; main remains at `db0bac91034f3506c130e5150096a49a171a7ebe`. No merge performed.


## Phase 1 follow-up — file-size cap and birth-date name detection (2026-12-01)

- Added a 5 MiB limit on persisted integration allowlist files, checked with `fstat` before JSON parsing. Oversized files fail closed. Added a regression test that proves the size guard triggers before parsing.
- Refined the MCP name heuristic for mixed-language birth-date identifiers (English `date` + Russian `рожд...`) while preserving auto-approval candidates for public birth-rate/statistics names. The full regression set includes both sensitive birth-date names and benign demographic-statistics names.
- Final code validation: commit `d5ba1348c56c59b8f8c42e7c6710d7875bc3b21f`, run **46697581721 SUCCESS**; Windows **514 tests, 0 failures**; Linux syntax and Ruff passed. Downloaded artifact and verified `checks.log` reports 514/0, all checks OK. https://github.com/ChillKailh/Mikee/actions/runs/46697581721
- The immediately preceding run 46697322741 failed on the mixed-language birth-date regression; diagnostics were inspected and the heuristic corrected, then revalidated green.


## Phase 4 follow-up — sensitive-name false positives and mixed-language identity guard (2026-12-01)

- MCP auto-read name policy now refuses sensitive identity/location/birth-date tool names in English/Russian, including mixed-language names such as `get_birth_рождения`; tests cover national ID, social-security combinations, passport, tax, geolocation/GPS/IP, and Russian identity names.
- Narrowed overly broad fragments (`social`, `security`, `national`, `birth`, generic `api`) to explicit terms/combinations. Added positive regressions for public security advisories, social feeds, national-park info, public birth-rate statistics, Russian demographics statistics and public API documentation to guard against false positives.
- Persisted allowlist validation now rejects malformed values fail-closed, caps entry count/name length, and rejects files larger than 5 MiB before JSON parsing. Added tests for malformed/control characters, oversized entries/count/file and persistence.
- CI run **46697973887 SUCCESS**: Windows **514 tests, 0 failures**; Linux syntax and Ruff passed. Downloaded diagnostic artifact and checked `checks.log` (514/0; all checks OK). https://github.com/ChillKailh/Mikee/actions/runs/46697973887
- Validated code commit: `7fd931277cfa080fe3d043c0168e40f52d7afb5d`. Current branch compare: **314 ahead, 0 behind**, 42 changed files; `main` remains `db0bac91034f3506c130e5150096a49a171a7ebe`. No merge performed.


## Phase 1 follow-up — shared sanitizer PII coverage (2026-12-01)

- Extended `sensitive_text.py` shared sanitizer to redact named identity/location fields in addition to secrets and credentials: passport, national ID, social security, SSN, tax ID, date of birth, driver license, address, location, geolocation, GPS and coordinates.
- Added regression cases for Passport Number, SSN, Date of Birth, Home Address and GPS Coordinates; ordinary text preservation remains covered.
- CI run **46698700192 SUCCESS**: Windows **514 tests, 0 failures**; Linux syntax and Ruff passed; diagnostic artifact inspected (`checks.log` confirms 514/0 and all checks OK). https://github.com/ChillKailh/Mikee/actions/runs/46698700192
- Validated code commit `98b0e20edd0b46bea80e2314f98fa21331409946`; branch 317 ahead/0 behind, 42 files; main unchanged.


## Daily continuation checkpoint — 2026-12-01 (evening)

- Recompared work branch with `main`: **321 commits ahead, 0 behind**, 42 changed files. Base/main SHA remains `db0bac91034f3506c130e5150096a49a171a7ebe`; no merge and no main writes.
- Reviewed latest commit `be52175a0ca2bc5f2a5ffec05ad8852c49b215ab` (`Исправить escapes в sensitive memory regression`). Its diff restores valid Python tuple line breaks in the sensitive-fact rejection regression; fetched source confirms the corrected lines are present.
- Reviewed `sensitive_text.py` and its multiline private-key redaction logic; no additional change was made because the small scope inspected did not justify speculative edits.
- Validation status: the workflow file confirms Linux syntax/Ruff and Windows unittest checks. The commit-associated workflow query returned no runs (it is PR-filtered), so **CI status for the latest commit is unconfirmed**, not a pass. No local checkout/runtime is available for tests here.
- Next: query branch CI more directly when available; continue narrow review of permission/tool-registry boundaries and add regression-backed adapter integrations only where the validation path is reliable.


## Final validation follow-up — memory and Skill PII refusal (2026-12-01)

- Extended `remember_project` sensitive-fact regression cases to passport, SSN, birth date, home address, GPS coordinates and tax ID; each is rejected before approval/execution.
- Expanded project Skill creation refusal regression to cover the same identity/location field classes in addition to API tokens.
- CI run **46699559041 SUCCESS**: Windows **514 tests, 0 failures**; Linux syntax and Ruff passed. Diagnostic artifact downloaded and inspected (`checks.log` confirms 514/0 and all checks OK). https://github.com/ChillKailh/Mikee/actions/runs/46699559041
- Validated code commit `be52175a0ca2bc5f2a5ffec05ad8852c49b215ab`. Current branch head is docs-only `b79784a22e6872d29b6c23a0152fb873e32a0414`; compare: **322 ahead, 0 behind**, 42 changed files. Main remains `db0bac91034f3506c130e5150096a49a171a7ebe` and unchanged.


## Daily continuation — 2026-12-01 (PII search regression review)

- Recompared work branch to `main`: **327 commits ahead, 0 behind**, 42 changed files. Base/main remains `db0bac91034f3506c130e5150096a49a171a7ebe`; no merge or writes to main.
- Reviewed latest prior code commit `19d715435c376d5bd6f15410ebb2f1a62d09adaa`, which expanded project-file read/search PII redaction coverage.
- Found a test-quality gap: search assertions were querying only the AWS secret field, so the added passport/address/DOB/GPS/tax-ID examples were not actually included in the search results being asserted. Updated regression coverage to query each sensitive field explicitly and assert that the matching line is redacted. Corrected the private-key query string in a follow-up test-only commit after reviewing the diff.
- Commits: `1989689b6f1312f085959cbe40431c72aec481a8` (targeted search PII regression); `a970fbf1f62affd5a2c74475496c2333e123bd17` (correct private-key test query).
- CI: run **46700573797** for the first test commit has Linux syntax/Ruff **success**; Windows suite remained in progress at the latest poll. Follow-up run **46700599531** for the corrected final test commit is queued/in progress (Windows runner setup). Final Windows test count/result is **pending**. No local checkout is available for running tests independently.
- Next: confirm CI for the final test commit, then continue review of permission and data-boundary tests; avoid broad refactors until validation is green.


## Phase 1 follow-up — private-key block sanitizer regression tests (2026-12-01)

- Added regression coverage for RSA, OpenSSH and PGP private-key blocks: complete block redaction and confirming that normal text after the terminator remains visible. Added a truncated-block case confirming the remainder is redacted fail-closed.
- Test-only commits: `21abbbc50903a3a54145c88ff745667c7779cf34` initially introduced literal escaped newlines in the test strings; source review caught the mistake immediately. Corrected in `ab17910188f90832dcb61dd9eda99abe82d5ab8f`. The corrected file was fetched from GitHub and inspected; it now contains proper newline escapes in Python source.
- CI is currently running for both commits (runs 46721867070 and 46721901798). Validation remains pending until the corrected commit's Windows test and static jobs complete. No local checkout is available for running tests independently.
- Current branch compare snapshot: 330 commits ahead, 0 behind `main`; main remains at `db0bac91034f3506c130e5150096a49a171a7ebe`. No merge performed.

## Authentication and credential-flow audit — 2026-12-01

- Reviewed current work-branch implementations and docs for `secret_store.py`, `settings.py`, `mcp_connectors.py`, `telegram_bot.py`, `tts.py`, `config.py`, and `Mike/README.md`.
- Confirmed there is no single application login/OAuth identity system. Authentication is integration-specific: Windows DPAPI-protected local secrets; MCP secret references expanded at connection time; Telegram bot-token authentication plus one-owner chat-ID pairing; Fish Audio API key; Calendar/Todoist static integration secrets; local Ollama HTTP on loopback by default.
- Documented components, request flows, credential storage, token handling, and trust boundaries in `Mike/README.md` (commit `76ffbb4c51bc708ffcb9e13503f1bf26decef6c5`).
- Security observations retained for follow-up: Telegram Bot API embeds the bot token in the URL path (error strings are redacted, but HTTP/client debug logging must remain disabled or sanitized); six-digit pairing code rate limiting/attempt limits were not established by this source review; DPAPI secrets are plaintext in process memory after decryption; `FISH_API_KEY` environment variable takes precedence over the stored DPAPI value. These are review observations, not proof of an exploitable vulnerability.
- Branch comparison at audit start: `mikee-unification-work` was **331 commits ahead, 0 behind** `main`; base SHA remained `db0bac91034f3506c130e5150096a49a171a7ebe`. No changes were made to `main`.
- Validation: documentation-only change. No application tests were run. The available commit-workflow lookup is PR-filtered and did not establish CI status for this direct branch commit; CI status is therefore **unconfirmed**.
- Next priority: inspect Telegram pairing-code generation/verification and attempt throttling, then add focused tests before any behavior change. Separately review token-bearing URL handling and ensure diagnostics cannot emit request URLs.


## Phase 5 security follow-up — Telegram pairing brute-force resistance (2026-12-01)

- Confirmed in `Mike/mike/telegram_bot.py` that a six-digit pairing code previously had a 10-minute TTL but no failed-attempt ceiling. Telegram message handlers run concurrently, so code consumption and attempt accounting needed synchronization.
- Added a five-failure limit per issued pairing code. The code is invalidated on the fifth wrong six-digit candidate; issuing a new code resets the counter. Pair verification, owner assignment and one-time code consumption are protected by a lock.
- Pairing input now accepts only a bare six-digit code or Telegram's `/start 123456` payload. Unrelated text containing digits no longer gets normalized into a pairing candidate.
- Added regression tests in `Mike/tests/test_mike.py`: lockout after five failures, strict input parsing, and concurrent attempts proving a code can be consumed only once.
- Updated `Mike/README.md` to document the new pairing policy.
- Commits on `mikee-unification-work`: implementation `eb11a708c73022b7de896f8db1d82c56e2a3489d`; tests `0d787074f06af8942186377444578e7e9e36ec83`; test formatting `a2d759248626723ac545479928e3e5b218012af2`; README `ce3725dd9e48832c23fec0ac02a758816a0820c1`.
- Validation status: fetched and reviewed the resulting source and commit diffs. The repository's `Mike/tests/run_checks.py` runs syntax, Ruff and unittest, and the workflow defines Linux syntax/Ruff plus Windows tests. **Tests have not been executed in this environment**: no repository checkout/runtime is available, and a shallow clone attempt failed because the execution environment could not resolve `github.com`. GitHub combined commit-status lookup returned no status entries for the test commit at the time checked; CI is therefore **unconfirmed**, not green. Do not mark this task fully validated until the workflow result is checked.
- Branch comparison after the changes: **337 commits ahead, 0 behind** `main`; base SHA remains `db0bac91034f3506c130e5150096a49a171a7ebe`. No merge or writes to `main`.
- Next: verify CI for `0d787074f06af8942186377444578e7e9e36ec83` (or the latest branch commit), then continue the Telegram token-bearing URL/logging audit and add targeted tests only if a concrete gap is confirmed.


## Phase 1 security audit — Telegram token diagnostics and DPAPI validation (2026-12-01)

- Reviewed the current Telegram Bot API call paths, background workers, diagnostics, pairing flow, DPAPI secret store, settings persistence, and ignore rules. Confirmed `Mike/.gitignore` excludes `mike/*.secret`, legacy Telegram/Fish token files, `telegram.json`, settings and other local user data.
- Found a concrete token-disclosure path: voice/photo file downloads called `requests.get()` directly. A network exception can include the Bot API file URL, whose path contains the bot token; background-worker diagnostics previously logged the raw exception. Added a shared `_download_file()` wrapper that checks HTTP status and redacts the token from download errors. Also applied redaction defensively to Telegram background-worker logs and polling-loop error state/diagnostics.
- Added regression coverage for token redaction in file-download exceptions and background-worker logs. Added a Windows-only DPAPI positive round-trip/legacy-file migration test; existing tests continue to cover malformed encrypted files and preservation of legacy plaintext when DPAPI migration fails.
- DPAPI behavior confirmed by source review: successful migration encrypts the value into `.secret` and removes the old `.txt`; if DPAPI is unavailable, the old plaintext file is deliberately preserved to avoid losing access. This is an availability fallback and means the old file remains plaintext until a later successful migration. Decrypted secrets necessarily exist in process memory.
- Commits: Telegram hardening `b009b3b92337b38ed95d36921bc87b335ae739c5`; download-redaction regression `645c4f10d63f5b68fe8673b0d5eefce50534a1f7`; sanitized stored polling error `c5b6e5e9f17ca4d77cab68fd9c4c657f0d0ae8b7`; DPAPI and worker-log regressions `d85763b14879ec2a54052e97475e0fd75c833f87`.
- **Validation pending:** latest commit status and the connector's commit-workflow lookup returned no check/run entries; the workflow is configured for push on `Mike/**`, but no run result could be retrieved in this session. A local checkout is unavailable (previous shallow clone failed on GitHub DNS). Do not mark the tests or this checkpoint CI-green until the Windows workflow confirms the run, including the DPAPI test.
- Remaining operational checks: run on the user's Windows PC with the real Telegram bot, verify no HTTP debug logging is enabled in the packaged runtime, and perform credential rotation/revocation procedures if a token is ever exposed. No changes were made to `main`.


## Daily audit checkpoint — 2026-12-02 (Telegram diagnostics and CI)

- Re-read the current Telegram implementation and regression tests on `mikee-unification-work`. Confirmed the Bot API POST request exception path redacts the literal bot token; API error descriptions are also redacted. File downloads use the shared `_download_file()` wrapper, which checks HTTP status and redacts request/download exceptions. Background-task and send-worker exception logs, polling error state/logging, message-processing errors, and callback errors apply the same token redaction.
- Confirmed regression coverage already exists for request-exception redaction, file-download exception redaction, background-worker log redaction, general Telegram log redaction, pairing-code expiry after five failures, strict pairing-input parsing, and one-time concurrent code consumption. No additional code change was justified by this source review; these protections were not duplicated.
- Verified push CI for head commit `7771a997956987655dabf843572ae611771d62fa`: workflow run **46727738259** completed **SUCCESS** on 2026-12-01. Both jobs completed successfully: Windows Ruff + unittest, and Linux Python syntax + Ruff undefined-name/unused-import checks. The workflow run and job summaries do not expose the test count in the metadata inspected here, so no count is asserted. [Run 46727738259](https://github.com/ChillKailh/Mikee/actions/runs/46727738259).
- The combined commit-status endpoint returned no status contexts; the authoritative Actions run and both completed job results above establish the CI outcome. No local test run was performed in this environment.
- Current branch comparison before this documentation update: **344 commits ahead, 0 behind** `main`; merge base and `main` remain `db0bac91034f3506c130e5150096a49a171a7ebe`. No `main` writes or merge were performed.
- Remaining operational limitation: source/CI review does not prove that HTTP debug logging is disabled in the packaged Windows runtime, nor does it replace a real Telegram bot/Windows DPAPI runtime check. Next priority: inspect the packaged/runtime logging configuration and verify the Windows DPAPI migration/round-trip evidence from the CI diagnostics before making further authentication changes.

## Daily audit checkpoint — 2026-12-02 (logging and DPAPI)

- Compared the work branch with `main`: **345 ahead, 0 behind**; merge base and `main` remain `db0bac91034f3506c130e5150096a49a171a7ebe`. No main writes or merge.
- Fetched current branch source for Telegram, secret storage, settings, app entry point, tests and Windows workflow. Telegram request/download exceptions and worker/polling error paths redact the bot token before logging. The inspected entry point/config do not explicitly enable `logging.basicConfig`, `dictConfig`, or HTTP debug logging. This is source-limited evidence, not proof about external launchers, dependencies or the packaged Windows runtime.
- `secret_store.py` uses DPAPI, verifies migrated encrypted content before deleting the legacy plaintext file, and protects the value before replacing the destination. Settings migration failures are caught without printing secret values. Existing tests cover Telegram token redaction and a secret-migration failure path.
- The Windows workflow runs `tests/run_checks.py` and uploads diagnostic logs. The exact positive DPAPI round-trip test and latest run result were not independently verified. The available commit-workflow lookup is PR-trigger-only and returned no runs for the inspected direct commit; no CI result is claimed for current head. No local checkout/runtime was available.
- No code change was justified: the source already contains the relevant redaction behavior, while the remaining gap is runtime/CI-artifact evidence. Next: inspect the latest Windows CI artifact and the Windows-only DPAPI test, then verify HTTP debug logging in a controlled packaged Windows run.



## Daily priority checkpoint — 2026-12-02 (DPAPI evidence and first built-in registry adapter)

- Rechecked the work branch against `main`: **350 commits ahead, 0 behind**. `main` and the merge base remain `db0bac91034f3506c130e5150096a49a171a7ebe`; no merge or write to `main`.
- Verified the Windows-only `test_dpapi_roundtrip_and_legacy_file_migration` in the Windows Actions path. It checks legacy plaintext migration to `.secret`, reads the migrated value back, confirms the old plaintext file is removed, and performs a new write/read round-trip. Strengthened the test to assert the stored files carry the DPAPI prefix and do not contain the plaintext secret.
- CI run **46817086770 SUCCESS** on commit `9c2e1a39d22dac06e13591f85ad6ff4398ca12ff`: both Windows and Linux jobs passed. Downloaded and inspected diagnostic artifact **15574310675**; `checks.log` confirms **522 tests, 0 failures** and `ИТОГ: всё в порядке`. This is Windows runner evidence for the DPAPI code path; actual DPAPI behavior under the user's Windows account remains a manual device check.
- Began connecting the actual built-in command path to the common registry. `Mike/mike/builtin.py` now registers the pure read-only `builtin.current_time` and `builtin.current_date` commands as explicit `builtin/read` descriptors and routes those queries through `ToolRegistry.evaluate()`. The existing `builtin.handle()` entry point is unchanged for the main application; timers, reminders and other side-effecting commands stay on their original path and do not inherit read auto-approval. Added a fail-closed regression that removes one descriptor and confirms that command is not dispatched.
- The first CI iterations exposed a regression after moving the time query: reminder-date handling still needed a local `now` value. Windows tests identified nine affected cases; the value was restored for the remaining command path. The final validation is for the corrected code commit `2e34eacf725a50f2e3e0cf475232aaaba916109f`.
- Final CI run **46817312311 SUCCESS** on `2e34eacf725a50f2e3e0cf475232aaaba916109f`: **Windows Ruff + unittest passed; Linux syntax + Ruff passed**. Downloaded and inspected artifact **15572898532**; `checks.log` confirms **523 tests, 0 failures** and `ИТОГ: всё в порядке`. [Run 46817312311](https://github.com/ChillKailh/Mikee/actions/runs/46817312311).
- Packaging/logging source review: the repository currently has a PowerShell installer which installs dependencies and creates a shortcut that launches `mike.py` with `pythonw.exe` (or `python.exe` as fallback); no separate frozen/compiled application package is present in the inspected tree. The inspected entry point/config do not enable Python logging configuration or HTTP debug logging; this is a source review only and does not prove external Windows logging settings or runtime behavior.
- **Still open:** registry migration is incremental. Built-ins other than the two pure read queries, user Plugins, Skills, Desktop/UI actions and wider MCP dispatch still need explicit, tested adapters. Do not blanket-classify whole subsystems as read-only: Plugins/Skills and many built-ins can cause side effects. Full Windows desktop verification (first start, mic/STT, Jarvis/TTS and interruption/shutdown), real Telegram bot validation, and installer/update checks still require the user's Windows environment.
- Next: migrate another narrowly scoped adapter only after classifying its effects and confirmation boundary; preserve fail-closed behavior and add tests before changing runtime dispatch. Continue to keep all changes on `mikee-unification-work`; no merge to `main` without separate approval.



## Priority checkpoint — 2026-12-02 (calculator adapter through ToolRegistry)

- Added `builtin.calculate` as a third explicit `builtin/read` descriptor alongside `builtin.current_time` and `builtin.current_date`. `handle_read_command()` now checks the descriptor and `ToolRegistry.evaluate()` before calculation; the existing bounded AST evaluator remains the only arithmetic execution path. Unknown natural-language requests and denied/unregistered calculator descriptors return `None` and continue through the established command/AI routing.
- Wired this through the existing `builtin.handle()` entry point, which is already called by Mike's real `try_local_command()` dispatch. Added a regression proving that the main handler calculates `17*23` and that removal of the calculator descriptor causes a fail-closed result. Updated the user-facing README command examples.
- Final CI run **46817752039 SUCCESS** for code commit `1ffaaa984a7cca13d05af8147f9b00129570e6cf`: Windows Ruff + unittest and Linux syntax + Ruff both passed. Downloaded and inspected diagnostic artifact **15573658057**; `checks.log` confirms **524 tests, 0 failures** and `ИТОГ: всё в порядке`. [Run 46817752039](https://github.com/ChillKailh/Mikee/actions/runs/46817752039).
- The follow-up README-only commit is `ab2fc704539203a2f86926a9add91b6b0d896223`; the latest code itself is the exact code revision tested by run 46817752039.
- Current comparison: **355 commits ahead, 0 behind** `main`; `main` remains `db0bac91034f3506c130e5150096a49a171a7ebe`. No merge or write to `main`.
- **Registry scope is still intentionally partial:** built-in time/date/calculation, Code Agent tool checks and the MCP read-candidate policy use the shared registry. User Plugins, executable Skills, the broader MCP call path, Desktop/UI actions and side-effecting built-ins still need effect classification and confirmation integration. Plugin/Skill execution must not be made auto-approved just because it is registered; scheduled/background execution needs a distinct consent model.
- Next: design and test a permission-aware adapter for the next executable origin (Plugin or Skill) that preserves explicit user confirmation and the existing scheduled-task lifecycle. Keep unknown tools fail-closed and avoid changing the behavior of side-effecting commands without regression coverage.


## Follow-up audit — Plugin/Skill execution boundary (2026-12-02)

- Reviewed the current `Mike/mike/plugins.py`, `Mike/mike/plugin_runner.py`, and `Mike/mike/skills.py` implementations and the skill validation/execution paths. This was a source audit; no runtime behavior was changed and no tests were run in this audit.
- Python plugins are parsed statically for `TRIGGERS`/`run` metadata and then executed in a separate Python worker with a configured timeout. PowerShell plugins are invoked with `subprocess.run` in the Mike process, also with a timeout. The plugin module explicitly documents that plugins execute with Mike's user privileges and are trusted local code, not a sandbox.
- Skill validation accepts `plugin` and `powershell` step types. The skill executor calls `plugins.run(...)` directly for a plugin step and launches PowerShell directly for a PowerShell step. `skills.run()` has no ToolRegistry/policy argument or per-step confirmation callback. Skill descriptions expose configured triggers, hotkeys and schedules; the reviewed execution function itself does not distinguish an interactive trigger from a scheduled/hotkey invocation when executing these steps.
- **Risk/decision:** adding a registry descriptor alone would not create an authorization boundary. A safe adapter needs to preserve existing explicit user trust while making consent semantics explicit for interactive, hotkey and scheduled execution; it must not silently treat registration or a prior skill save as blanket approval for arbitrary plugin/PowerShell effects. In particular, automatic background execution needs a separately reviewed opt-in/consent model.
- **No code change this run:** this is a cross-cutting behavior/consent boundary, and the current source does not establish a safe compatibility-preserving default for existing saved skills. A code change without that contract would risk either silently broadening execution or breaking existing automations.
- **Validation context:** the roadmap's latest recorded code validation remains commit `1ffaaa984a7cca13d05af8147f9b00129570e6cf`, CI run **46817752039 SUCCESS** (Windows 524 tests, 0 failures; Linux syntax and Ruff passed; diagnostic artifact inspected). The current CI workflow file `.github/workflows/mike-windows.yml` defines Linux syntax/Ruff and Windows Ruff/unittest jobs. A fresh combined-status query for the recorded code commit returned no status entries in this audit, so this run does not independently re-verify that historical CI result or establish CI for any later branch tip.
- The recorded compare for code commit `1ffaaa984a7cca13d05af8147f9b00129570e6cf` is **355 commits ahead, 0 behind** `main`; base SHA remains `db0bac91034f3506c130e5150096a49a171a7ebe`. This is a compare against that recorded code checkpoint, not a claim about a newer unverified branch tip. No merge or write to `main`.
- **Next priority:** define and test the Plugin/Skill execution consent contract first (including interactive vs hotkey/scheduled invocation, plugin vs PowerShell effects, revocation and legacy saved-skill compatibility); only then add a narrow adapter that fails closed for unknown effects.

## Исправление утечки команды в ошибках навыка — 2026-12-02

- В полном Windows-прогоне обнаружен отдельный дефект: исключение тайм-аута PowerShell содержит аргумент команды, а обработчик шага навыка передавал текст исключения и в лог, и в ответ Mike.
- Исправлено в `Mike/mike/skills.py`: лог и ответ теперь содержат только безопасный тип исключения. Добавлен регрессионный тест с секретоподобным текстом в PowerShell-команде; он проверяет отсутствие текста и в ответе, и в логе. Причина добавлена в `Mike/LESSONS.md`.
- Проверка в локальном Windows clone ветки `mikee-unification-work`: `python tests/run_checks.py` — синтаксис и Ruff прошли, **525 тестов, 0 падений**. Прогон включает заглушки оборудования; реальную работу микрофона и интеграций он не подтверждает.
- Остаток основной задачи прежний: разрешения Plugins/Skills ещё не унифицированы. Сохранение навыка требует явного «да», но запуск триггером, горячей клавишей и расписанием пока не проходит общий ToolRegistry. Следующий шаг — спроектировать совместимую модель согласия и отзыв разрешения, особенно для фоновых сценариев; не считать одну регистрацию в реестре разрешением на запуск.
- Этот checkpoint фиксирует узкое исправление и не объявляет проект завершённым.


## Контрольная точка — разрешения Plugin/Skill (2026-12-02)

- Реализован общий fail-closed оценщик ToolRegistry для выбранных путей Skill, Plugin, MCP, read-only built-in и Screen Agent. Прямой запуск плагина и запуск неподтверждённого навыка голосом требуют одноразового согласия; неизвестные инструменты остаются запрещены.
- Сохранённое разрешение навыка связано с его планом и отпечатками файлов используемых плагинов. Изменение плана или плагина отзывает grant; импорт не переносит grant. Подтверждение сохранения также фиксирует показанный отпечаток и отклоняется, если план изменился до ответа.
- Запуск навыка из окна, горячей клавиши или расписания требует действующего grant; отказ показывается в UI. Сохранение из редактора требует явного подтверждения, а переименование сохраняет старый навык, если запись нового не удалась.
- Проверка локально на Windows clone, коммит `c0c01d1d2e41fb53705629b45078cb8d4cda8be8`: `python tests/run_checks.py` — syntax check и Ruff прошли, **535 тестов, 0 падений**. Тестовые устройства и интеграции заглушены; это не подтверждает физический микрофон, UI, Ollama или реальные внешние сервисы.
- Коммит отправлен в `mikee-unification-work`; GitHub Actions run `46835736012` для head `e152a9805d6fbc522b4c83b6565dd87dd2cdc41e` прошёл: Windows — **535 тестов, 0 падений**, Linux — syntax и Ruff прошли. Лог Windows job подтверждает итог; workflow также выдал предупреждение, что actions v4/v5/v4 пока используют Node.js 20 и запускаются принудительно на Node.js 24.
- Полная UI-проверка голосом, окном, горячей клавишей и расписанием на пользовательском Windows ещё требуется.
- **Миграция остаётся частичной:** другие side-effecting built-ins, широкий набор Desktop/UI actions и полная регистрация/диспетчеризация инструментов всё ещё нуждаются в классификации и адаптерах. Main не изменялась; слияния не было.
- Повторный аудит Code Agent и Screen Agent выявил, что общий реестр только классифицировал действие до подтверждения, а финальное разрешение оставалось в обходном callback-пути. Добавлена проверка `ToolDecision.authorized` после явного согласия и непосредственно перед диспетчеризацией; режим `acceptEdits` Code Agent передаёт выбранное пользователем согласие в общий evaluator.
- Новый локальный прогон после этого исправления: `python tests/run_checks.py` — syntax check, Ruff, **536 тестов, 0 падений**. GitHub Actions run `46837635428` для коммита `4012e57744e71029a703d302ba226b612734dd44` также прошёл: Windows — **536 тестов, 0 падений**, Linux — syntax и Ruff прошли.
- Pending-действия из voice confirmation (`shutdown`, удаление, завершение процессов, закрытие окон, очистка памяти/корзины, установка расширения и другие) получили дескрипторы в ToolRegistry. `confirm_pending` требует явный флаг, который передаёт только ветка ответа «да», и отказывает неизвестным типам до диспетчеризации.
- Полный локальный прогон после изменения: `python tests/run_checks.py` — syntax check, Ruff, **540 тестов, 0 падений**. GitHub Actions run `46841413309` для коммита `c45973a7f9504952330922c761d50cbcc625c9cb` прошёл: Windows — **540 тестов, 0 падений**, Linux — syntax и Ruff прошли.


## Контрольная точка — встроенные команды и Desktop actions (2026-12-02)

- Аудит подтвердил, что ToolRegistry не покрывал прямое открытие файлов и изменение звука из `commands_pc.py`, а `builtin.handle()` выполнял таймеры, напоминания, медиаклавиши, открытие URL, блокировку и запуск Snipping Tool напрямую.
- Добавлены дескрипторы эффектов и проверки через общий `PERMISSIONS.evaluate_descriptor()` непосредственно перед поиском, созданием/открытием файла, изменением звуковых настроек, чтением списка процессов/дисков/окон и встроенными side effects. Неизвестный или неавторизованный вызов закрывается.
- Явное согласие передаётся только из маршрута пользовательской команды `try_local_command`; `tools_command`, `file_command`, `sound_command`, `pc_command`, `open_found` и `builtin.handle` по умолчанию не создают согласие сами. Нажатие медиакнопки главного экрана использует тот же проверяемый `media_action`.
- Команда записи в Блокнот/Word теперь проверяет разрешение до запуска локальной генерации, повторно перед сохранением и перед запуском редактора. Добавлены regressions на отказ прямых вызовов без согласия и на передачу согласия от пользовательского маршрута/кнопки UI до последней проверки.
- Локальная проверка в Windows clone, `python tests/run_checks.py`: syntax check, Ruff, **548 тестов, 0 падений**. Вывод содержит ожидаемые ошибки заглушенных уведомлений, плагинов и устройств; итоговый статус проверки успешный.
- CI для нового коммита ещё не запускался. UI/голос, реальное открытие файлов, настройки звуковых устройств и системные команды на рабочем пользовательском Windows не проверялись.
- **Миграция по-прежнему частичная.** Остаются другие side-effecting `mike.py`/UI маршруты, Plugins/Skills и полная регистрация инструментов. Следующий шаг — аудит оставшихся `keyboard.send`, `os.startfile`, `webbrowser.open` и `subprocess` путей с фиксацией каждого альтернативного исполнителя и тестом на финальной границе. Main не изменялась; слияния нет.


## Дополнение — разрешения UI-действий (2026-12-02)

- Для побочных действий `ui_action` и `home_action` добавлены дескрипторы и проверки с отказом по умолчанию: секреты MCP, Skills, память, напоминания, конспекты, вставки, раскладки окон, дневник, Screen Agent, база знаний, Todoist, заметки и медиаклавиши. Callback pywebview подключён через адаптер пользовательских действий; прямые вызовы Python-обработчиков не получают согласие.
- Исправлены эффекты Skill save с переименованием (`destructive`), сканирования конспектов (`write`) и открытия дневника (`write`, так как файл может создаваться при первом открытии). Тесты проходят через `ui.Api.action` и проверяют прямой отказ для каждого настроенного дескриптора.
- Локальный Windows `python tests/run_checks.py`: syntax и Ruff прошли, **552 теста, 0 падений**. Сервисы и устройства в тестах заглушены; это не проверка живого UI, микрофона, Ollama или внешних интеграций.
- GitHub Actions run `46850903086` для коммита `55e1908d70a1b95d8949ec7d4ca423632912cbc8` завершился успешно: Windows — **550 тестов, 0 падений**, Linux — syntax и Ruff прошли. Этот запуск содержит UI-дескрипторы, но ещё не включает последующую проверку методов pywebview `Api`.
- `Api.clear_history`, `save_settings`, `open_url`, `open_path` и `restart` теперь вызывают общий callback разрешений до изменения данных или запуска приложения/браузера/редактора. Добавлены регрессии на отказ без разрешения и на отсутствие побочного эффекта при отказе.
- Для этих последних `Api`-изменений локальный прогон прошёл **552 теста, 0 падений**, CI ожидает отправки коммита. Остаётся аудитить прямые `keyboard.send`/`os.startfile`/`subprocess` пути. Общая готовность проекта не заявляется.


## Клавиатурный ввод Skills и built-in — 2026-12-02

- Закрыты оставшиеся прямые вызовы `keyboard.send` и `keyboard.write` в исполнителе Skills и встроенном управлении мультимедиа. Шаги `keys`, `text` и `volume` теперь проходят через `features.send_keys` / `features.type_text` с тем же явным согласием или действующим grant, который проверяет исполнитель навыка.
- `builtin.media_action` сохраняет проверку собственного дескриптора и дополнительно использует общий клавиатурный адаптер. При отказе адаптера последовательность прекращается.
- Добавлены регрессии на отказ запуска навыка без grant, передачу согласия для клавиш/текста/громкости и защиту встроенного управления мультимедиа.
- GitHub Actions run `46895967168` для финального кода `27fc3b29b6905e56de17f7a47a3e4a247ed3ff2d` завершился успешно: Windows — **562 теста, 0 падений**, Linux — syntax и Ruff прошли.
- Последующий тестовый стенд `tests/integration_commands.py` переведён на заглушки `features.send_keys` и `features.set_clipboard`; последний коммит прошёл syntax/Ruff в указанном CI. Сам standalone сценарий не запускался на реальном пользовательском Windows.
- Реальные клавиатура, микрофон, UI и системные мультимедиа, а также установщик/обновление и внешние интеграции остаются за пределами CI.

- На контрольной точке `27fc3b29` рабочая ветка содержала **4 коммита поверх `main`**; после неё добавлен отдельный коммит документации. `main` не изменялась и слияния не выполнялось.


## Architecture audit — 2026-12-03

- Rechecked the live branch comparison: `mikee-unification-work` is 6 commits ahead and 0 behind `main`; merge base is `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The roadmap's recorded base was stale and has been aligned with the current merge base. No source-code change was needed in this pass.
- Latest observed work-branch head before this documentation update: `7b461f5cdac52baee0a5491680747b32af7696d9`. Recent commits consolidate keyboard dispatch through the shared permission-checked adapter and add focused regression coverage.
- Latest observed Actions run `46895967168` completed successfully for commit `27fc3b29b6905e56de17f7a47a3e4a247ed3ff2d`. This does not by itself prove the subsequent documentation-only head was tested; no claim of a run on the current head is made here.
- Architectural priority remains the gradual completion of the shared ToolRegistry across built-in, Skills, Plugin, MCP and desktop actions. The recent keyboard path is a focused step, not evidence that registry unification is complete. Live Windows UI, keyboard behavior and device-level validation remain outstanding.
- Review: documentation-only correction; no application behavior, user data or secrets changed. Main was not modified and no merge was performed.


## Follow-up audit — remaining direct desktop/process dispatch (2026-12-03)

- Re-read the current work-branch implementations after the keyboard-adapter checkpoint. The focused keyboard migration is present in `features.send_keys`, and the Skills `keys`/`text`/volume paths delegate to the shared adapter; the regression file `Mike/tests/test_keyboard_permissions.py` covers denial and consent propagation for those paths.
- The source still contains separate OS/browser/process dispatch sites outside that keyboard adapter. Verified examples in `Mike/mike/mike.py` include pending shutdown/reboot/sleep and recycle-bin actions, cancellation of shutdown, opening notes and applications, document/editor opening, expert/diary/handnotes opening, and background restart. `Mike/mike/commands_pc.py` retains `os.startfile`/Explorer opening after its local descriptor check; `Mike/mike/builtin.py` checks the browser-open and desktop-capture descriptors before dispatch. `Mike/mike/ui.py` routes `open_url` and `open_path` through its authorization callback. Skills `open` and `url` steps are covered by the step-level protected-effect gate in `skills.run`/ `_run`.
- This was a source-path inventory, not proof that every listed `mike.py` call site is reachable only through a permission gate. The large voice-command dispatcher and pending-action lifecycle need a call-site-by-call-site trace before changing behavior. No code change was made because the audit did not establish a safe, isolated defect with a complete regression boundary.
- CI evidence remains the successful run 46895967168 for code commit `27fc3b29b6905e56de17f7a47a3e4a247ed3ff2d` (Windows 562 tests, Linux syntax/Ruff). The later roadmap-only commit `7b461f5cdac52baee0a5491680747b32af7696d9` was not shown as tested by that run; no CI result for the documentation head is claimed. Combined status lookup for `27fc3b29` returned no status entries, so the workflow run is the evidence used.
- Next priority: trace each remaining direct `mike.py` process/open/browser/system call from its external entry point through the final permission decision, starting with pending-action confirmation and direct application/document opening. Add focused denial/no-side-effect tests before migrating any call site. Live Windows behavior remains unvalidated here.
- Main remains unchanged; no merge was performed.

## Проверка актуальности ветки — 2026-12-03 (05:04 МСК)

- Повторный live compare `main...mikee-unification-work`: **8 коммитов впереди, 0 позади**; merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. Текущий head на момент проверки: `542b67bbf17164883cb2923cbdb3699ec87b170e`. Это уточняет более раннюю запись о 6 коммитах впереди; `main` не изменялась.
- Последние два коммита (`9eb0ab6` и `542b67b`) меняли только этот roadmap. Последний подтверждённый CI для кода — run [46895967168](https://github.com/ChillKailh/Mikee/actions/runs/46895967168) на `27fc3b29`: Windows — 562 теста, 0 падений; Linux syntax и Ruff прошли. Это не CI на текущем документационном head.
- В этом проходе повторно подтверждён приоритет трассировки оставшихся прямых OS/process/browser dispatch путей; безопасный изолированный дефект без полного call-path trace не установлен. Код не менялся, чтобы не ослабить permission boundary догадкой.
- Следующий конкретный шаг: проследить один узкий сценарий pending-action confirmation от внешнего ввода до финального системного вызова и добавить тест отказа без побочного эффекта до изменения реализации. Живые Windows UI/устройства и системные действия всё ещё не проверены.


## Pending-action permission trace — 2026-12-03

- Re-fetched the current `mikee-unification-work` sources for `Mike/mike/mike.py`, `Mike/mike/core.py`, `Mike/mike/tool_registry.py`, and the focused tests before making this checkpoint.
- Traced the voice/local-command confirmation route: `core.set_pending` adds a monotonic creation time; `try_local_command` consumes the pending item once, rejects missing/expired timestamps, cancels on an explicit negative answer, and calls `confirm_pending(..., explicit_consent=True)` only for an affirmative answer. `confirm_pending` then evaluates the pending-kind descriptor through the shared `tool_registry.evaluate_pending_action` policy before dispatching its side effect. Unknown kinds fail closed. Skill and plugin execution additionally compare the reviewed fingerprint before execution.
- Confirmed the pending descriptor map covers save/run/delete Skill, run Plugin, shutdown/reboot/sleep, memory deletion/cleanup, process termination, self-build installation, window closing, recycle-bin deletion, and expert deletion. Focused tests cover expiry/missing timestamps, explicit-consent propagation, policy denial, unknown kinds, and stale Skill-plan fingerprints.
- No isolated permission bypass was established in this traced route. `confirm_pending` is also directly unit-tested as a policy boundary without a timestamp; expiry is deliberately enforced by the state-consuming dispatcher, so adding a second freshness requirement inside that helper would break its existing supported test/call contract. No code change was justified in this pass.
- Live branch comparison at this checkpoint: `main...mikee-unification-work` is **9 commits ahead, 0 behind**, merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`; branch head before this documentation commit was `50a609462ac869a02c3cc4c8e39b10ed6c10b7c7`. Comparing `27fc3b29` to the branch head shows only `docs/MIkee-unification-roadmap.md` changed; the tested application source is unchanged since that code commit.
- GitHub Actions run [46895967168](https://github.com/ChillKailh/Mikee/actions/runs/46895967168) completed successfully for code commit `27fc3b29b6905e56de17f7a47a3e4a247ed3ff2d`: Windows checks and the test suite passed (562 tests, 0 failures, as recorded by the run checkpoint); Linux syntax and Ruff jobs also succeeded. This is evidence for that code commit, not for the documentation-only head. The workflow's push path filter excludes `docs/**`, so a docs-only update does not trigger it.
- Remaining gap: this trace covers the pending-confirmation branch, not every direct `os.startfile`, `subprocess`, browser, and process call in the dispatcher. Next priority is to trace direct application/document opening and the Screen Agent `open_app` callback to their final authorization gates, with denial/no-side-effect tests before changing implementation. Live user-PC Windows UI/device/system-action validation remains outstanding.
- `main` was not modified; no merge or pull request was created.

## Screen Agent open-action permission trace — 2026-12-03

- Re-fetched and traced `Mike/mike/agent.py` and the `_agent_open` callback in `Mike/mike/mike.py`. Screen Agent validates an `open` step, runs it through `_permission_decision`, and only then calls `_do` / `open_app`. `needs_confirm` currently does not classify `open` itself as requiring a separate confirmation; consequently the generic non-risky-action path supplies explicit consent to the common permission policy. The callback then opens a recognized application via `os.startfile` or a URL via `webbrowser.open`.
- This is a meaningful policy boundary, but not enough evidence by itself to call it an authorization bypass: the Screen Agent is started in response to an explicit user task, and its system prompt documents opening a program/site as a normal step. The current behavior does mean that an agent-selected application or URL can be opened without a per-step approval. Whether that should change is a product/consent decision; no code change was made without an agreed policy and a complete regression boundary.
- The permission path for other Screen Agent actions remains separate: risky actions and sensitive interactions are routed through `_agent_confirm`; keyboard typing is delegated to the shared permission-checked adapter. Existing tests exercise permission evaluation for Screen Agent actions, but no dedicated regression currently documents the intended `open` consent semantics.
- Audit scope also reconfirmed that direct voice opening, document opening and other `mike.py` process/open sites remain distinct call paths; this pass does not claim they are all covered by the same gate.
- Live comparison at this update: `main...mikee-unification-work` is **10 commits ahead, 0 behind**, merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The current head before this documentation commit was `4f493a5e34db07b527733ead0eaf18541b18d8df`. The recent work-branch changes include the permission-checked keyboard adapter, Skills/built-in routing, and focused regression tests.
- Latest confirmed code CI remains run [46895967168](https://github.com/ChillKailh/Mikee/actions/runs/46895967168) for code commit `27fc3b29b6905e56de17f7a47a3e4a247ed3ff2d`: Windows **562 tests, 0 failures**; Linux syntax and Ruff passed. This is not a run on the latest branch head. The inspected run `46894865158` also reports successful Windows and Linux jobs, but its head SHA is the merge-base commit `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`, so it is not evidence for the newer work-branch changes.
- Next priority: trace direct voice application launch, notes/knowledge/expert/document opening and the Screen Agent open-step policy together with their originating user-intent boundaries. Add tests that explicitly document which routes require per-action confirmation and prove denial has no side effect before changing behavior. Live Windows desktop/device validation remains outstanding.
- `main` was not modified; no merge or pull request was created.


## Follow-up audit — direct voice app launch and Screen Agent open boundary (2026-12-03)

- Re-fetched the current branch implementations of `Mike/mike/agent.py`, `Mike/mike/mike.py`, and `Mike/mike/commands_pc.py` before this audit.
- Confirmed Screen Agent `open` is authorized by the shared evaluator through the generic non-risky-action path: `Agent._permission_decision` passes explicit consent when `needs_confirm(step)` is false, and `Agent._do` delegates to the injected `open_app` callback. The current callback in `mike.py` resolves a URL/site or a known application and calls `webbrowser.open` / `os.startfile`. This remains a user-task-scoped behavior documented in the agent prompt; changing it to per-open confirmation is a product/consent decision, not an established bypass.
- Separately confirmed the direct local voice-command fallback in `try_local_command` matches `открой|запусти|включи`, resolves via `app_match`, and calls `os.startfile` directly. This path is distinct from `commands_pc.open_found`, which uses the `desktop.file_open` descriptor and rejects symlink/junction path components. The direct application-name path does not visibly call that descriptor helper in the inspected code.
- The direct voice path originates from a spoken local command, which is itself explicit user intent; this audit did not establish an authorization bypass or a safe behavioral change. A migration should preserve supported URI/settings targets and app matching, and should add tests for denied direct calls plus successful user-authorized calls before replacing the dispatch.
- No code change was made. Existing source confirms the architectural inconsistency, but the appropriate descriptor/consent contract and complete test fixture for this command path need to be established first. No tests were run in this documentation-only pass.
- CI evidence remains the previously recorded successful workflow runs; this documentation-only update is not expected to trigger the workflow's code-path checks. No CI result for this documentation head is claimed.
- Next priority: extract the direct voice application/site launch into a small permission-aware adapter shared with the existing Desktop open path, preserving URI handling, and add denial/no-side-effect and authorized-dispatch regressions. Then continue tracing other remaining direct process/browser/open sites. Live Windows behavior remains unvalidated.
- `main` remains unchanged; no merge or PR was created.

## Architecture and roadmap verification — 2026-12-04

- Re-read the current tool-permission architecture and traced the outstanding direct voice application-launch path in `Mike/mike/mike.py`: the local command resolves a recognized target with `app_match` and calls `os.startfile` directly, while the separate `commands_pc.open_found` route uses the `desktop.file_open` permission descriptor and rejects symlink/junction components. The paths are not yet unified.
- This is an architectural inconsistency, but the voice path is itself initiated by an explicit spoken command. The source audit does not establish that this is an authorization bypass, nor settle whether opening an app/site should require an additional confirmation. No behavioral change was made without a defined consent contract and denial/success regression tests.
- Re-verified the branch against `main`: **12 commits ahead, 0 behind**; merge base remains `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The branch head at this checkpoint is `29b6239ee5ec3c847c9bdfdc8a852959543e3faf`. The compare reports the expected keyboard-permission implementation/tests and roadmap as the changed paths; no merge or main-branch change was made.
- Latest code-bearing commit in the current branch history is `27fc3b29b6905e56de17f7a47a3e4a247ed3ff2d`; subsequent commits in the inspected history are roadmap-only audit records. Workflow run [46895967168](https://github.com/ChillKailh/Mikee/actions/runs/46895967168) for that code commit completed successfully: Windows test job and Linux syntax/Ruff job both report `success`; the recorded Windows suite result is **562 tests, 0 failures**. This run does not validate the later documentation-only commits or a live Windows desktop session.
- No code or test changes were justified in this pass. The roadmap itself is updated here to correct the live ahead-count/head checkpoint and preserve the unresolved consent decision explicitly.
- Next priority: define the intended consent semantics for direct voice app/site opening, then extract a small shared permission-aware open adapter with tests for denied/no-side-effect and explicitly authorized dispatch. Preserve supported URI/settings targets and existing app matching. Continue the separate Screen Agent open-step policy review; do not silently change its user-task-scoped behavior.
- Live Windows UI, microphone, Jarvis playback, Ollama and real OS open-action behavior remain unvalidated on the user's machine. `main` remains unchanged; no merge or PR was created.

## Follow-up audit — open-action dispatch inventory (2026-12-04)

- Re-fetched current work-branch source before review: `Mike/mike/mike.py` (blob `da3216e3cb7d0b4962c44a5febc05bdd04be89ee`), `Mike/mike/commands_pc.py` (blob `bebb330ebecdfa93e64214ecfef2d7477b3bd5db`), `Mike/mike/tool_registry.py`, and `Mike/tests/test_keyboard_permissions.py`.
- Confirmed the voice local-command fallback for `открой|запусти|включи` resolves a target with `app_match` and invokes `os.startfile` directly. By contrast, `commands_pc.open_found` checks the `file.open` descriptor and rejects symlink/junction components before opening. The generic voice-launch path therefore remains outside that specific adapter.
- Additional distinct open paths remain in local commands (notes, expert knowledge, project diary and handnotes), UI actions (agent skills and handnotes), and Screen Agent's injected `_agent_open` callback. This is an inventory of separate call sites, not proof that each is unauthorized: their initiating user-intent and callback policies differ. The Screen Agent open behavior remains a separate consent-policy decision.
- No code change was made: a single shared adapter cannot safely replace these routes until URI/settings targets, directory/file semantics, user-intent propagation and per-route consent expectations are specified. The existing `file.open` descriptor is available, but this pass did not establish a regression fixture covering all affected voice command paths.
- Immediately before this documentation commit, live compare showed `main...mikee-unification-work`: **13 commits ahead, 0 behind**, merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The compare lists the expected tool-routing and keyboard-permission source/test changes plus the roadmap. Main was not changed.
- Confirmed successful Actions run [46895967168](https://github.com/ChillKailh/Mikee/actions/runs/46895967168) is associated with code commit `27fc3b29b6905e56de17f7a47a3e4a247ed3ff2d`; Windows and Linux jobs succeeded, with 562 Windows tests and no failures recorded in the prior checkpoint. This is not a run on the current branch head. The docs-only checkpoint does not itself validate current source or live Windows behavior.
- Next priority: define one explicit consent contract for direct voice app/site opening, then implement a small adapter and tests proving denial has no side effect and authorized dispatch preserves app/URI resolution. Only after that, migrate document/knowledge/notes open routes individually. Continue to preserve Screen Agent's separately documented task-scoped semantics until reviewed.
- No merge or pull request was created; all work remains on `mikee-unification-work`.

## Контрольная точка — функциональные адаптеры и актуальная проверка ветки (2026-12-04)

- Повторно проверены текущая ветка, последние коммиты, diff относительно `main`, текущие реализации `builtin.py`, `skills.py`, `tool_registry.py` и регрессионные тесты клавиатурных действий.
- Текущий HEAD на момент записи: `bcdbe951e3d7f8458aaff9ffcde0d69be397cbbd`. Live compare `main...mikee-unification-work`: **15 commits ahead, 0 behind**; merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. Изменённые относительно main файлы: `Mike/mike/builtin.py`, `Mike/mike/skills.py`, `Mike/tests/integration_commands.py`, `Mike/tests/test_keyboard_permissions.py`, `Mike/tests/test_mike.py` и этот roadmap. `main` не изменялась.
- Проверен кодовый checkpoint `27fc3b29b6905e56de17f7a47a3e4a247ed3ff2d`: он содержит последние изменения по общему клавиатурному адаптеру для Skills и built-in команд, включая тесты прямого отказа и передачи согласия. Последующие коммиты до текущего HEAD — документационные записи аудита/сверки; source diff после этого кодового checkpoint не обнаружен в inspected history.
- GitHub Actions run [46895967168](https://github.com/ChillKailh/Mikee/actions/runs/46895967168) привязан к code commit `27fc3b29b6905e56de17f7a47a3e4a247ed3ff2d`. Оба job завершились `success`: Windows Ruff/unittest и Linux syntax/Ruff. В скачанном Windows job log подтверждено: **562 теста, 0 падений**, `ИТОГ: всё в порядке`. Это подтверждает указанный code checkpoint, но не live Windows desktop/device behavior и не отдельный CI для текущего docs-only HEAD.
- Новый код в этом цикле не вносился: ближайшая функциональная задача — прямой voice app/site launch в `mike.py`, однако текущий roadmap уже фиксирует, что это требует отдельного решения по consent semantics и регрессионного fixture для deny/no-side-effect. Не менять эту политику без такого контракта.
- Следующий полезный шаг: реализовать узкий тестируемый adapter для прямого voice app/site launch только после определения, как explicit spoken intent передаётся в ToolRegistry и какие URI/settings targets разрешены; проверить отказ без вызова `os.startfile`/браузера и успешный authorized dispatch.
- Остаточные ограничения: прочие прямые file/knowledge/notes open paths и Screen Agent callback имеют разные intent/consent модели; живые UI, microphone, Jarvis playback, Ollama и реальные системные действия требуют проверки на Windows пользователя.
- Все изменения остаются в `mikee-unification-work`; merge/PR в `main` не выполнялся.

## Scheduled audit checkpoint — 2026-12-04 (voice open dispatch and branch verification)

- Re-read this roadmap and fetched the current work-branch sources before review: `Mike/mike/mike.py`, `Mike/mike/commands_pc.py`, `Mike/mike/tool_registry.py`, and `Mike/tests/test_keyboard_permissions.py`.
- Live GitHub compare at this checkpoint: `main...mikee-unification-work` is **16 commits ahead, 0 behind**; merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The branch head before this documentation update was `93ad7c4fd5142ccf2bd66b9e4b9fc204eb48c6db`. Compared paths remain the expected built-in/Skills keyboard adapter and regression tests plus this roadmap. `main` was not changed.
- Reconfirmed the direct voice fallback in `try_local_command`: recognized `открой|запусти|включи` targets are resolved by `app_match` and dispatched via `os.startfile`; the separate `commands_pc.open_found` route checks `file.open` and rejects symlink/junction components. Screen Agent's injected `_agent_open` separately dispatches HTTP(S)/known sites with `webbrowser.open` or applications with `os.startfile`.
- This remains a real dispatch inconsistency, but the voice fallback follows an explicit spoken command and the Screen Agent callback is governed by task-scoped agent confirmation. The repository does not yet define whether these explicit intents must additionally pass a shared descriptor/confirmation step. No authorization bypass is established by this source trace alone. A behavioral edit without that contract could break URI/settings and app matching or silently change consent semantics; no code change was justified.
- CI evidence: Actions run [46895967168](https://github.com/ChillKailh/Mikee/actions/runs/46895967168) is a successful `push` run for code commit `27fc3b29b6905e56de17f7a47a3e4a247ed3ff2d`. The workflow run reports `completed/success`; this supports the previously recorded Windows and Linux check result for that code checkpoint, not a live Windows desktop/device test. No workflow run is associated with this docs-only head.
- The workflow is path-filtered to `Mike/**`, `Python/**`, and its own workflow file on push/PR; roadmap-only commits do not trigger it. No local test command was run in this audit-only pass.
- Next priority: settle the explicit-consent contract for direct voice app/site opening, then implement a narrow adapter with deny/no-side-effect and authorized-dispatch regressions. Migrate other open routes one by one only after classifying their intent and side effects. Keep Screen Agent's task-scoped policy separate until its contract is reviewed.
- No merge or PR was created. All work remains on `mikee-unification-work`; live Windows UI, microphone, Jarvis playback, Ollama and real OS open-action behavior remain unvalidated.


## Scheduled quality/security checkpoint — 2026-12-04 (UI action permission boundary)

- Re-read the current roadmap and re-fetched the work-branch implementations of `Mike/mike/builtin.py`, `Mike/mike/skills.py`, `Mike/mike/tool_registry.py`, `Mike/mike/mike.py`, `Mike/tests/test_keyboard_permissions.py`, `Mike/tests/integration_commands.py`, and `Mike/tests/test_mike.py`.
- Live branch verification immediately before this documentation update: HEAD `40722604050f8d8e51c10d962230dc274830a93a`; `main...mikee-unification-work` is **17 commits ahead, 0 behind**, merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The current compare contains the expected ToolRegistry/UI/Skills implementation and focused regression tests plus roadmap changes. `main` is unchanged.
- Reviewed the newer UI boundary work rather than treating the earlier keyboard-only checkpoint as the latest code: pywebview API methods for clearing history, saving settings, opening HTTP(S) URLs/paths, and restarting call the shared action callback before side effects; the window callback supplies consent for a real UI event, while direct handler/API calls without an approving callback fail closed. The tests include denial/no-call assertions and authorized-path assertions for restart/settings and related UI actions. Skill deletion is now classified as destructive rather than ordinary write.
- CI evidence for the later UI/ToolRegistry code is stronger than the previously cited 562-test checkpoint: Actions run [46852349917](https://github.com/ChillKailh/Mikee/actions/runs/46852349917), head commit `c2a7af8e7e1ab8e0688386d840ce19931fa109ee`, completed successfully. Windows job log confirms **552 tests, 0 failures**; Linux job log confirms Python syntax check and Ruff F-check passed. The two jobs both report `success`. Earlier run [46850903086](https://github.com/ChillKailh/Mikee/actions/runs/46850903086) for commit `55e1908d70a1b95d8949ec7d4ca423632912cbc8` also completed with both jobs successful. These runs validate their code commits, not the current docs-only HEAD or live Windows desktop behavior.
- Reviewed the new keyboard regression module: direct keyboard dispatch is denied without consent, Skills pass consent to the shared adapter, and media dispatch stops when the adapter denies. No additional code change was justified in this pass: the current tests and CI cover the recent permission-boundary implementation, while the remaining direct voice app/site launch path has a separate unresolved consent contract already documented above. Changing it without deciding whether spoken intent alone is sufficient could alter user-facing behavior.
- No test command was run locally in this connector-only audit. The workflow is path-filtered, so this roadmap-only commit does not trigger code CI. Live UI, microphone, Jarvis playback, Ollama, installer, and real OS open-action validation remain outstanding on the user's Windows device.
- Next priority: settle the explicit-consent contract for direct voice app/site opening, then implement the narrow adapter with denial/no-side-effect and authorized-dispatch regressions; migrate other open routes individually only after classifying their intent and side effects.
- No merge, PR, or change to `main` was made. All work remains on `mikee-unification-work`.


## Scheduled architecture audit — 2026-12-05 (branch and consent-boundary checkpoint)

- Re-read the roadmap and verified the live branch ref through GitHub. Current work-branch HEAD before this documentation update: `4c4b2627d03d8ed8ba87594bc056c1eabf69bdf5`. Live compare `main...mikee-unification-work`: **18 commits ahead, 0 behind**, merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The branch compare contains the ToolRegistry/UI/Skills implementation and focused permission regressions plus roadmap history; no change to `main` was made.
- Reviewed the latest branch commit and its diff. The most recent commit adds the 2026-12-04 UI action permission-boundary audit to this roadmap; it does not change application code. The latest source checkpoint represented in that audit is `c2a7af8e7e1ab8e0688386d840ce19931fa109ee`.
- Verified Actions run [46852349917](https://github.com/ChillKailh/Mikee/actions/runs/46852349917) for that source checkpoint: workflow conclusion `success`; both jobs (`Windows · ruff и unittest` and `Python · syntax и Ruff`) completed successfully, including the mandatory-check step. This run predates the current documentation-only head and is not evidence of live Windows desktop/device behavior.
- Reconfirmed the unresolved architectural decision: direct voice app/site opening still dispatches through its local fallback, while other open actions use permission-aware adapters. The repository has not established whether explicit spoken intent itself constitutes sufficient authorization for each target class. No code change was made because silently imposing a new confirmation policy could break legitimate voice flows, while bypassing the question could weaken the permission model.
- The current Actions history has no run for the latest documentation-only head. The workflow path filters cover application sources and workflow files, so roadmap-only changes do not trigger code CI. No local test command was available in this GitHub-only pass.
- Next priority remains a documented consent contract for direct voice app/site opening, followed by a narrow adapter and regressions proving denial has no side effect and authorized dispatch preserves supported app/URI resolution. Keep Screen Agent's task-scoped policy separate until its own contract is reviewed.
- No source/test changes were justified in this pass. This entry corrects the live branch checkpoint from the prior audit (17 to 18 commits ahead) and records exactly which code revision the successful CI run validates. All work remains on `mikee-unification-work`; no merge, PR, or main-branch change was made.


## Scheduled architecture checkpoint — 2026-12-05 (live source and permission-boundary recheck)

- Re-read the roadmap from `mikee-unification-work`, fetched current source files before review, and compared the live refs. GitHub compare reports `main...mikee-unification-work`: **19 commits ahead, 0 behind**; merge base remains `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The compare's changed paths are `Mike/mike/builtin.py`, `Mike/mike/skills.py`, `Mike/tests/integration_commands.py`, `Mike/tests/test_keyboard_permissions.py`, `Mike/tests/test_mike.py`, and this roadmap. No change to `main` was made.
- Re-fetched work-branch source blobs: `Mike/mike/mike.py` (`da3216e3cb7d0b4962c44a5febc05bdd04be89ee`), `Mike/mike/commands_pc.py` (`bebb330ebecdfa93e64214ecfef2d7477b3bd5db`), `Mike/mike/tool_registry.py` (`cd5b55ac271b911cf369b49b8398cc884a799f51`), `Mike/tests/test_mike.py` (`b73e9d777561936e4034723e95348e4371319940`), and `Mike/tests/integration_commands.py` (`c5e12075ef99ed544fc4981e7269a898965adeb6`).
- Reviewed the newer Desktop-action work rather than repeating the earlier keyboard-only checkpoint. Commit `d6443f20eb397b1cbb84f01945c5dc60429f1065` added shared permission checks to direct Desktop command handlers, including file open/search, sound settings, PC inspection, and built-in side effects; its tests cover direct-call denial and explicit consent propagation. Commit `c2a7af8e7e1ab8e0688386d840ce19931fa109ee` covers the UI action permission boundary. These are completed tasks and should not be reimplemented.
- The direct voice application-launch fallback in `try_local_command` is still distinct: it resolves `app_match(name)` and calls `os.startfile(target)` directly. Other remaining open routes include notes, expert knowledge, project diary, handnotes, UI folder actions and Screen Agent's injected `_agent_open`. Their consent semantics and side effects differ. The current source does not establish a safe uniform policy for all these routes; the Screen Agent callback is separately task-scoped. No authorization bypass is claimed from this trace alone.
- Actions run [46846930518](https://github.com/ChillKailh/Mikee/actions/runs/46846930518) for commit `d6443f20eb397b1cbb84f01945c5dc60429f1065` is completed with conclusion `success`; both jobs (`Windows · ruff и unittest` and `Python · syntax и Ruff`) and their required-check steps completed successfully. The connector job metadata does not expose the unittest count, so no count is claimed. This CI validates that code commit, not the current branch documentation head or live Windows desktop/device behavior.
- No local test command was run in this GitHub-connector-only pass. No code change was justified: a shared launch adapter still needs an explicit contract for whether a spoken command itself is sufficient consent, how URI/settings targets are classified, and how denied dispatch is tested without side effects. Preserve current app/URI resolution until those semantics are specified.
- Next priority: define and test a narrow consent contract for direct voice app/site launch, then route only that command through a shared adapter with denial/no-side-effect and authorized-dispatch regressions. Migrate notes/knowledge/diary/handnotes separately after classifying each route; keep Screen Agent's task-scoped policy distinct pending review.
- No merge, PR, or main-branch change was made. All work remains on `mikee-unification-work`; live UI, microphone, Jarvis playback, Ollama, installer, and real OS open-action behavior still require Windows runtime validation.



## Scheduled functional/integration audit — 2026-12-05 (fresh branch reconciliation)

- Re-read the roadmap and re-fetched the current branch sources for `Mike/mike/mike.py`, `Mike/mike/commands_pc.py`, `Mike/mike/tool_registry.py`, and the focused keyboard-permission tests. Live compare `main...mikee-unification-work` reports **20 commits ahead, 0 behind**; merge base remains `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. Current branch HEAD is `dd405099e1e931fb201eb19453141ad78d29ee6d`. This corrects the preceding checkpoint's stale 19-ahead count; `main` remains unchanged.
- Inspected the latest HEAD commit diff: `dd405099` changes only this roadmap. The branch compare still contains the already implemented ToolRegistry/UI/Skills/keyboard permission source and test changes. No duplicate code change was warranted.
- Reconfirmed the remaining functional inconsistency: `try_local_command` resolves explicit `открой|запусти|включи` requests through `app_match` and dispatches `os.startfile(target)`; Screen Agent's `_agent_open` separately uses `webbrowser.open` for HTTP(S)/known sites and `os.startfile` for applications. `commands_pc.open_found` has its own `file.open` descriptor and path checks. These are distinct entry points with different intent and side-effect semantics; the source audit does not establish that they can safely share one blanket consent rule.
- Verified Actions run [46852349917](https://github.com/ChillKailh/Mikee/actions/runs/46852349917) for source checkpoint `c2a7af8e7e1ab8e0688386d840ce19931fa109ee`: both Windows Ruff/unittest and Linux syntax/Ruff jobs completed successfully. The connector job summary does not expose the exact unittest count in this run, so no count is claimed. This CI validates that source checkpoint, not the current documentation-only HEAD or live Windows desktop/device behavior.
- No local tests were run in this GitHub-connector-only pass. The push workflow is path-filtered to application/workflow paths, so this roadmap-only update does not trigger a new code CI run. Live Windows UI, microphone, Jarvis playback, Ollama, installer, and real OS open-action behavior remain unvalidated on the user's machine.
- Next priority remains a written, narrow consent contract for direct voice app/site opening, followed by a dedicated adapter and denial/no-side-effect plus authorized-dispatch regressions. Preserve existing app matching and supported URI/settings behavior; keep Screen Agent's task-scoped policy separate until its contract is reviewed.
- No source/test change was justified in this pass. No merge or PR was created; all changes remain on `mikee-unification-work`.


- Post-commit verification for this entry: roadmap commit `10d6b294d571f0294c103681ee719e7181645b6f` is now the branch HEAD. A fresh compare after the commit reports **21 commits ahead, 0 behind**; merge base remains `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The 20-ahead figure above is the pre-update snapshot, not the post-commit count. The new commit diff contains only this roadmap entry.

## Scheduled implementation checkpoint — 2026-12-05 (voice application launch permission gate)

- Re-read the current roadmap and re-fetched the live source/test files before editing. The branch was 22 commits ahead of main before this implementation; main remains at the documented base commit.
- Implemented open_app_target() in Mike/mike/mike.py. It evaluates a desktop.app_open system-effect descriptor through tool_registry.PERMISSIONS immediately before os.startfile; denial returns without launching. Existing app_match() resolution and ShellExecute behavior for application paths and supported ms-settings: targets are preserved.
- Routed the direct imperative voice command branch (открой/запусти/включи <name>) through that adapter with explicit consent. This treats the current direct user command as the authorization event; it does not grant blanket consent to unrelated background or agent actions.
- Added two regressions in Mike/tests/test_mike.py: (1) the adapter denies by default without calling os.startfile, then dispatches only with explicit consent; (2) the direct imperative command uses the adapter and passes the explicit-consent flag.
- The first test-file update was immediately corrected after diff inspection revealed an escaped line-continuation issue. The current test file was re-fetched and the final diff confirms single Python continuation characters and the test class before the module's __main__ guard.
- Current code/test commits: 7855f125f25978c72ce8a5f206700c0539c0cdd3 (adapter) and b489153305234d6f790b214c9f5aed60a41ee1ab (final test syntax/order correction). The final branch head at this checkpoint is b489153305234d6f790b214c9f5aed60a41ee1ab.
- CI for final test commit is running: Actions run https://github.com/ChillKailh/Mikee/actions/runs/47473229750. At the time of this entry, both Windows unittest/Ruff and Linux syntax/Ruff jobs were in progress; no pass is claimed. Two earlier push runs were also triggered for intermediate commits; the final run is the one relevant to the corrected test file.
- No local tests were run in this GitHub-connector-only environment. Windows desktop launch behavior has not been exercised on the user's machine.
- Next priority: inspect the final run's Windows and Linux job results and logs. If green, proceed to classify and migrate one remaining direct open route at a time (notes/expert knowledge/diary/handnotes), keeping Screen Agent's task-scoped callback separate. If CI fails, fix the failure before further migration.
- No PR or merge was created; all changes remain on mikee-unification-work.


## Scheduled quality checkpoint — 2026-12-05 (voice app launch CI failure review)

- Re-read the current roadmap, fetched the live work-branch ref and compared it with `main`. Before this documentation update, HEAD was `1d5be06c36c7b9ded2df494660ef011469ea6d1a`; compare reports **26 commits ahead, 0 behind**, merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The branch contains the newly added direct voice application-launch permission adapter and two focused regressions; this is not duplicate work.
- Reviewed `Mike/mike/mike.py` around `app_match()` / `open_app_target()` and `try_local_command()`, plus the new `TestVoiceAppOpenPermissions` tests. The adapter evaluates the `desktop.app_open` system-effect descriptor immediately before `os.startfile`; denial returns before the OS call. The direct imperative voice command supplies explicit consent at that dispatch point, preserving existing app matching and ShellExecute handling for paths and `ms-settings:` targets. Tests cover default denial/no launch, authorized dispatch, and forwarding consent from the imperative command.
- Reconciled CI for the final test commit `b489153305234d6f790b214c9f5aed60a41ee1ab`: Actions run [47473229750](https://github.com/ChillKailh/Mikee/actions/runs/47473229750) completed **failure**. Job metadata confirms Linux syntax/Ruff passed; Windows Ruff/unittest failed at the required-check step. The run produced diagnostic artifact `mike-ci-diagnostics` (artifact ID `15913170286`), but the available GitHub connector did not expose its archive contents or the Windows failure detail. Therefore the exact failing test/error is **unknown** and no successful full-suite result is claimed.
- The immediately preceding adapter-only commit `7855f125f25978c72ce8a5f206700c0539c0cdd3` had a successful CI run [47473199032](https://github.com/ChillKailh/Mikee/actions/runs/47473199032). That success does not validate the later test-file changes. The final test commit superseded an intermediate test commit; the latest failure must be diagnosed before additional source work.
- No code change was made in this pass because the available evidence identifies a Windows test failure but not its cause. Guessing at a fix would risk masking a real regression. No local test command was available in this GitHub-only environment. The diagnostics artifact is available from the run page; inspect it or obtain the Windows job log, identify the exact failure, fix only that cause, and rerun the full workflow.
- No source/test changes in this checkpoint. This entry is documentation-only; no new code CI run is expected from the path-filtered workflow. Main remains unchanged; no PR or merge was created.
- Next priority: retrieve and inspect the diagnostic artifact / Windows test output for run 47473229750, fix the proven failure, then verify both Windows and Linux jobs on the corrected HEAD before migrating another open route.


## Scheduled CI diagnosis and regression correction — 2026-12-05

- Inspected failed Windows job for Actions run [47473229750](https://github.com/ChillKailh/Mikee/actions/runs/47473229750) and downloaded its diagnostic artifact. The suite ran 564 tests; exactly one failed: `test_direct_voice_app_command_uses_permission_aware_dispatch`. Linux syntax/Ruff job passed.
- The failure was an incorrect test expectation, not a launch-policy failure: `try_local_command("открой Example", voice=False)` normalizes the extracted app name to lowercase `"example"` before dispatch. The mock recorded `open_app_target("example", "example.exe", explicit_consent=True)`; the test expected title-case `"Example"`. The adapter-only predecessor CI was green, and the diagnostic confirms the implementation's explicit-consent argument was forwarded.
- Corrected only the assertion in `Mike/tests/test_mike.py` to expect the established normalized value. No production behavior was changed. The updated assertion was re-fetched and confirmed on the work branch.
- Correction commit: `6ef8c8da3fa8866d0eda506e35babc31c6e3acb8`. CI for this commit is pending at the time of this entry; no test pass is claimed. No local Windows test environment was available in this GitHub-connector run.
- Next priority: verify the Windows and Linux jobs for the correction commit. If green, continue one direct open route at a time; if red, diagnose the exact failure before further implementation.
- All changes remain on `mikee-unification-work`; `main` was not modified, and no PR or merge was created.


## Mikee Fast Track — документальная контрольная точка (2026-12-05)

- Сверены сохранённые промпты доступных автоматизаций: 03:00 PLUGINS / SKILLS / MCP; 05:00 AI RUNTIME / MEMORY / TASK MANAGER; 07:00 INTEGRATION / SECURITY / QUALITY. В доступном списке были только эти три промпта. Роли 04:00 FOUNDATION / ARCHITECTURE, 06:00 AUDIT / PRIORITIZATION и 08:00 ARCHITECTURE IMPLEMENTATION внесены по подтверждённым формулировкам пользователя; сами промпты недоступны для независимой сверки.
- В известных промптах 03:00/05:00/07:00 сохраняются старые формулировки о трёх направлениях/трёх автоматизациях. Сохранённые задания не редактировались. В этом roadmap описан общий шестиступенчатый протокол; синхронизация текстов промптов остаётся отдельной задачей с отдельным разрешением.
- Проверены корневые инструкции: корневого AGENTS.md и CONTRIBUTING.md нет; присутствуют .mike-ai/RULES.md, .mike-ai/CONTEXT.md, Mike/AGENTS.md, Mike/LESSONS.md, Mike/.mike-ai/RULES.md и Mike/.mike-ai/CONTEXT.md. До этого обновления .mike-ai/RULES.md и Mike/AGENTS.md противоречиво указывали main как рабочую ветку.
- Перед этой документальной правкой HEAD ветки mikee-unification-work был 36b696d9ff211465a1670b30bd80551ce89ea8bb; compare с main: 29 коммитов впереди, 0 позади; merge base — 107e243aa67d8b4e4b15030dc6a6b0adcc062d97. Сравнение содержит шесть путей приложения/тестов и этот roadmap; main не изменялась.
- Для исправляющего исходного коммита 6ef8c8da3fa8866d0eda506e35babc31c6e3acb8 Actions run [47485056054](https://github.com/ChillKailh/Mikee/actions/runs/47485056054) завершился success: Windows · ruff и unittest — success; Python · syntax и Ruff — success. Этот run проверяет указанный исходный коммит, а не последующий документационный HEAD. Количество тестов в доступном кратком результате не приводится и здесь не утверждается.
- Workflow .github/workflows/mike-windows.yml запускается по push/PR только при изменениях Mike/**, Python/** или самого workflow; roadmap и инструкции за пределами этих путей не запускают его. Поэтому отсутствие отдельного CI run для документационного коммита не означает провал CI и не подтверждает тестирование документации.
- Следующий функциональный приоритет после успешной проверки исправленного voice app permission test остаётся прежним: классифицировать и переносить по одному оставшемуся прямому open-маршруту (notes / expert knowledge / diary / handnotes), сохраняя различающиеся границы согласия; политику Screen Agent оставлять отдельной до согласования контракта.
- Обновлены правила автономной работы: одна корневая точка истины для Git/безопасности/координации; инструкции приложения ссылаются на неё и не предписывают main. Ни один код, тесты, секреты или пользовательские данные в этой документальной работе не менялись.


## Post-commit verification — Mikee Fast Track documentation (2026-12-05)

- Документационный коммит `636801c729ea54f07dbaf0346a8d5b347a823986` проверен повторным чтением с GitHub. Его diff содержит ровно пять файлов: этот roadmap, корневые `.mike-ai/RULES.md`, `Mike/AGENTS.md`, `Mike/.mike-ai/RULES.md` и `README.md`. Код и тестовые файлы не изменялись.
- Для этого точного HEAD GitHub Actions run [47497294999](https://github.com/ChillKailh/Mikee/actions/runs/47497294999) завершился `completed/success`. Windows job — `success`; его лог подтверждает **564 теста, 0 падений**. Linux job — `success`; шаги проверки синтаксиса Python и Ruff завершились успешно.
- Workflow запустился по push, так как `Mike/AGENTS.md` и `Mike/.mike-ai/RULES.md` попадают под фильтр `Mike/**`. Поэтому этот запуск является фактической проверкой точного документационного коммита; он не означает проверку живого интерфейса, микрофона или пользовательского Windows-окружения.
- Дополнительно проверена структура Markdown содержимого: единственный заголовок Mikee Fast Track, все шесть временных окон, сохранение обозначений Phase 0–7 и ссылки из README/инструкций на корневой файл общих правил. Отдельный markdownlint не запускался; это структурная проверка содержимого и ссылок, а не заявление о запуске специализированного линтера.
- Сверка после коммита `636801c`: `mikee-unification-work` — **30 коммитов впереди, 0 позади**; `main` остаётся на `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. Этот последующий пункт — ещё один документальный коммит только в рабочей ветке; код, тесты, секреты и пользовательские данные не затрагиваются.


## PLUGINS / SKILLS / MCP — plugin worker protocol regressions (2026-12-06)

- Роль 03:00 повторно сверила актуальный HEAD и архитектурный roadmap перед изменением. На исходном HEAD `b47412f9f5270c6f3f57802bf463bbbfe5f13f03` ветка `mikee-unification-work` была **31 коммит впереди, 0 позади** `main`; merge base — `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. `main` не изменялась.
- Проверены общие правила `.mike-ai/RULES.md`, правила приложения `Mike/AGENTS.md` и `Mike/.mike-ai/RULES.md`, а также реализации `tool_registry.py`, `plugins.py`, `plugin_runner.py`, `skills.py`, `mcp_connectors.py` и существующие тесты ToolRegistry/MCP.
- В рамках одной узкой задачи добавлен `Mike/tests/test_plugin_runner.py`. Две регрессии запускают настоящий worker как отдельный subprocess: (1) проверяют, что stdout/stderr плагина не повреждают единственный JSON-ответ протокола и что русскоязычный ввод/вывод сохраняется; (2) проверяют отказ worker для файла за пределами переданного корня плагинов.
- Production-код, ToolRegistry, PermissionManager, Skills и MCP не менялись. Новые реестры, диспетчеры или execution engines не создавались. Тесты не утверждают, что subprocess является полноценной sandbox-изоляцией: плагин по-прежнему исполняется с правами пользователя Mike.
- Тестовый коммит: `495dab11c12e9e9617436ff7b3353b068b5b44ca`. Файл повторно прочитан с GitHub; содержимое соответствует задуманным двум случаям. Локальный запуск тестов в этом GitHub-connector окружении **не выполнялся**.
- На момент этой записи CI для нового тестового коммита ещё не был доступен в списке Actions runs. Последний ранее подтверждённый run [47497294999](https://github.com/ChillKailh/Mikee/actions/runs/47497294999) успешен для другого HEAD `636801c729ea54f07dbaf0346a8d5b347a823986` (Windows: 564 теста, 0 падений; Linux syntax/Ruff — success); он не проверяет новый тест.
- Следующая задача в этой зоне: после результата CI проверить полный жизненный цикл Plugins/MCP, особенно согласованность timeout/cancellation/cleanup и границ разрешений; не делать вывод о sandbox-защите из одного worker subprocess.
- Все изменения остаются в `mikee-unification-work`; PR, merge и изменения `main` не выполнялись.


## FOUNDATION / ARCHITECTURE — Fast Track checkpoint (2026-12-06)

- Проверен актуальный roadmap из `mikee-unification-work` (blob `ec32d61f803df890cf68462986307f563553c2d9`); последний документированный профильный commit — `495dab11c12e9e9617436ff7b3353b068b5b44ca` (Plugin worker protocol regressions). Сравнение ветки с `main`: 33 коммита впереди, 0 позади; merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. `main` не изменялась.
- Изучены актуальные `tool_registry.py`, `plugins.py`, `plugin_runner.py`, `skills.py`, `mcp_connectors.py` и `.github/workflows/mike-windows.yml`. В репозитории нет отдельных `permission_manager.py` и `execution_context.py`: текущая реализация общей политики находится в `tool_registry.py`; не следует проектировать второй менеджер разрешений без отдельного архитектурного решения.
- Подтверждённый контракт ToolRegistry: метаданные/решение о разрешении, thread-safe регистрация и fail-closed для неизвестного инструмента; исполнение остаётся у подсистем-владельцев. Это не execution engine и не единый ExecutionContext. Отдельный ExecutionContext как переносимый объект контекста/отмены/корреляции пока не подтверждён просмотренными файлами; не считать его существующим API.
- Подтверждённый контракт Plugin worker: один JSON request через stdin и один JSON response через stdout; вывод плагина перенаправляется в ограниченные буферы. Worker проверяет принадлежность пути корню и ограничение размера. Это изоляция протокола/процесса, не security sandbox: плагин исполняется с правами пользователя процесса. Вызов subprocess не снижает полномочия плагина.
- Подтверждённый CI blocker: Actions run [47591811065](https://github.com/ChillKailh/Mikee/actions/runs/47591811065) для commit `495dab11c12e9e9617436ff7b3353b068b5b44ca` завершился failure. Linux syntax/Ruff — success; Windows dependency installation — success; Windows `tests/run_checks.py` — failure в `test_plugin_runner.TestPluginRunnerProtocol.test_plugin_output_cannot_corrupt_json_protocol`. Лог показывает ожидаемый Unicode JSON result, но фактический ответ worker — `{"ok": false, "error": "UnicodeEncodeError"}`. Причина согласуется с неявной кодировкой stdout Windows: worker сериализует JSON с `ensure_ascii=False`, но не фиксирует UTF-8 для stdout. Это подтверждённый дефект протокола Windows, а не общий провал тестового набора.
- Архитектурный контракт для исправления: stdin/stdout worker-протокола — UTF-8 независимо от системной code page; stdout зарезервирован только под один JSON-ответ; диагностический вывод — stderr/внутренний буфер; ошибки кодирования/разбора должны давать ограниченный структурированный отказ без traceback/секретов. Не менять глобальную кодировку всего приложения ради worker.
- MCP: просмотренная реализация объединяет вызовы с ToolRegistry metadata и проверяет публичность DNS/IP с закреплением адреса HTTP-транспорта. Полный lifecycle/cancellation/cleanup не был проверен в этом проходе; утверждать его корректность нельзя. Skills используют тот же ToolRegistry для оценки шагов и fingerprint разрешённого плана; это отдельный план исполнения навыка, не общий execution context.
- Код не изменялся: сначала необходимо исправить протокол в узком объёме и добавить Windows-регрессию; это задача профильного implementation-контура, а не повод вводить новые архитектурные классы. Roadmap — единственный изменённый артефакт этого checkpoint.
- Ограничения: GitHub Connector не предоставляет в этом проходе локальную рабочую копию/исполнение тестов; локальные тесты не запускались. HEAD непосредственно из Git ref API не был независимо прочитан; сравнение подтвердило ветвевые счётчики и merge base, а CI был привязан к commit `495dab1`. Чистота локального worktree недоступна через этот интерфейс.
- Следующие приоритеты: (1) исправить UTF-8 stdin/stdout контракт worker и повторить точный Windows CI; (2) после зелёного CI проверить worker timeout/termination и cleanup без заявления о sandbox; (3) отдельным тестовым проходом проследить MCP cancellation, AsyncExitStack cleanup и разрешения при отмене/ошибке.
- Все изменения остаются в `mikee-unification-work`; main, PR и merge не затрагивались.

## AI RUNTIME / MEMORY / TASK MANAGER — Knowledge Base sync audit (2026-12-06)

- Проверены `Mike/mike/knowledge.py`, `background_tasks.py`, `diary.py`, `recurrence.py`, `supervisor.py` и карта модулей. `background_tasks.TaskRegistry` уже владеет реестром фоновых worker; не обнаружена причина создавать второй Task Manager. В `knowledge.py` один SQLite KB с атомарной заменой отдельного документа, а `Service` владеет единственным потоком индексации.
- Выявлен узкий риск потери производного поискового индекса файлов: `_load_json(FOLDERS_FILE, [])` возвращает пустой список и при ошибке чтения/JSON; `folders()` также возвращает `[]` при некорректном типе корневого значения. Затем `Service.sync(full=True)` вызывает `kb.sync_source("files", file_docs(folders()))` с `complete=True` по умолчанию. В результате временно недоступная или повреждённая конфигурация папок может быть интерпретирована как достоверно пустой список, после чего KB удалит все ранее индексированные документы источника `files`. Исходные пользовательские файлы не удаляются, но их поисковые записи исчезают до успешной повторной индексации.
- Это подтверждённое следствием текущих вызовов поведение; в этом проходе не запускался сценарий на временной SQLite-базе и не проверялось восстановление после повреждённой конфигурации. В списке `Mike/tests` нет отдельного `test_knowledge.py`; это не доказывает отсутствие косвенного покрытия в других тестах.
- Код не изменялся: исправление должно различать достоверно пустую конфигурацию (пользователь намеренно удалил все папки) и недоступную/невалидную конфигурацию, при которой destructive `complete=True` запрещён. Следующий безопасный шаг — добавить тест на сохранение прежних `files`-документов при ошибке чтения/разбора конфигурации и тест на штатное удаление после валидного пустого списка; затем изменить только передачу признака полноты в `sync_source`. Не вводить новое хранилище или индексатор.
- Проверен актуальный HEAD до этой записи: `fed5f50e0328025b8e8608373048c12767d3e58b`; сравнение с `main`: 34 коммита впереди, 0 позади; merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. `main` не изменялась.
- Последний CI для тестового коммита плагин-worker `495dab11c12e9e9617436ff7b3353b068b5b44ca`: [run 47591811065](https://github.com/ChillKailh/Mikee/actions/runs/47591811065) завершился failure. Linux syntax/Ruff — success; Windows dependency installation — success; Windows обязательные проверки — failure в `test_plugin_runner.TestPluginRunnerProtocol.test_plugin_output_cannot_corrupt_json_protocol` из-за `UnicodeEncodeError`. Это чужая профильная задача Plugins/Skills/MCP; не дублировалась. Локальные тесты в этом окружении не запускались.
- Изменена только эта запись roadmap. Следующий приоритет этой роли: защитить KB от destructive sync при недостоверном списке папок и покрыть оба варианта регрессиями. Все изменения — только в `mikee-unification-work`; PR, merge и изменения `main` не выполнялись.


## INTEGRATION / SECURITY / QUALITY — cross-track gate (2026-12-06)

- Проверен актуальный HEAD `af5fd90e5cb3aa520b664872a8915cca9f56e47a` и сравнение `main...mikee-unification-work`: 35 коммитов впереди, 0 позади; merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. `main` не изменялась.
- Сверены последние результаты направлений 03:00 и 05:00 с исходным кодом. В `Mike/mike/plugin_runner.py` worker читает JSON из stdin и пишет JSON с `ensure_ascii=False` в stdout, но не устанавливает для протокольного stdout явную UTF-8-кодировку. Это согласуется с зафиксированным в roadmap Windows-сбоем `UnicodeEncodeError`; Actions run [47591811065](https://github.com/ChillKailh/Mikee/actions/runs/47591811065): Linux syntax/Ruff — success, Windows обязательные проверки — failure. Исправление принадлежит профильному направлению 03:00 и здесь не дублировалось.
- Повторно проверен `Mike/mike/knowledge.py`: `sync_source(..., complete=True)` по умолчанию и `Service.sync()` передаёт `file_docs(folders())` без отдельного подтверждения полноты источника. Это подтверждает описанный направлением 05:00 риск: ошибку чтения/разбора конфигурации папок можно спутать с валидным пустым списком и удалить производные записи `files` из поискового индекса.
- Сквозной quality gate на эту дату **не пройден**: есть один известный красный Windows CI и один нерешённый риск целостности KB. Эти два пункта имеют профильных владельцев 03:00 и 05:00; 07:00 не создавал параллельных исправлений и не менял production-код.
- Локальные тесты не запускались: доступный GitHub-интерфейс в этом проходе предоставляет чтение репозитория и CI, но не локальную среду исполнения. Новых CI runs после указанных коммитов в проверенной выборке не обнаружено. Другие Windows/Linux интеграционные сценарии сверх приведённого workflow этим проходом не подтверждены.
- Изменение этого запуска ограничено данной записью аудита. Следующий интеграционный приоритет: после профильных исправлений 03:00 и 05:00 проверить их на одном актуальном HEAD, добавить/выполнить сквозные регрессии для worker UTF-8 и безопасной синхронизации KB, затем требовать зелёные Windows и Linux jobs. До этого не объявлять Plugins/MCP или Knowledge Base готовыми.
- Все изменения остаются в `mikee-unification-work`; `main`, PR и merge не затрагивались.

## ARCHITECTURE IMPLEMENTATION — plugin worker UTF-8 protocol (2026-12-06)

- Задача: устранить подтверждённый Windows-дефект UnicodeEncodeError в JSON-протоколе plugin worker, не меняя архитектуру реестра инструментов или права выполнения плагинов.
- Реализация в commit 0984813003fc78232541890f5413909960db42ea: worker читает запрос из stdin.buffer с явным UTF-8 decode и пишет единственную JSON-строку через stdout.buffer с явным UTF-8 encode/flush. Это убирает зависимость протокола от системной code page; вывод плагина остаётся перенаправленным в ограниченные буферы.
- Регрессионные тесты обновлены: успешный русскоязычный round-trip при PYTHONIOENCODING=cp1252, структурированный UTF-8 отказ на некорректном входе и прежний отказ для пути вне корня плагинов. Сценарий сохраняет прежний JSON-контракт успеха/ошибки.
- Статусы на момент записи: implemented — да; tests authored — да; locally tested — нет (локальная среда выполнения недоступна в GitHub connector); CI-verified — pending, GitHub Actions run 47611304400 для точного SHA 0984813003fc78232541890f5413909960db42ea был запущен и ещё выполнялся при проверке. Не считать задачу полностью завершённой до успешного Windows и Linux workflow.
- Объём diff — два файла: Mike/mike/plugin_runner.py и Mike/tests/test_plugin_runner.py; новые permission paths, sandbox claims и изменения полномочий не добавлялись. Subprocess остаётся исполнением с правами пользователя, а не security sandbox.
- Следующий шаг после CI: проверить worker timeout/termination и cleanup на уровне вызывающего кода; отдельно не смешивать это с MCP cancellation/cleanup аудитом.


## PLUGINS / SKILLS / MCP — lifecycle audit (2026-12-07)

- Проверен актуальный HEAD до записи: `4cdd7133d067d1e3bb61cf7b84101a4a188dc73e`; сравнение с `main`: 38 коммитов впереди, 0 позади; merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. `main` не изменялась. Изменения других направлений в `mike.py`, `skills.py`, ToolRegistry и roadmap учтены; параллельные исправления не перезаписывались.
- Подтверждено завершение исправления UTF-8-протокола plugin worker: Actions [run 47611304400](https://github.com/ChillKailh/Mikee/actions/runs/47611304400) для точного SHA `0984813003fc78232541890f5413909960db42ea` завершился `success`; оба задания — Linux syntax/Ruff и Windows Ruff/unittest — имеют conclusion `success`. Это подтверждает workflow для данного коммита, но не полноценную sandbox-изоляцию плагинов.
- Аудит MCP: `mcp_connectors.py` использует общий `tool_registry.PERMISSIONS` для descriptor-вызовов; неизвестные/неподтверждённые действия требуют согласия. Сетевой HTTP-путь закрепляет проверенные DNS-адреса, отключает proxy из окружения и redirects. Подключения/сессии принадлежат одному `AsyncExitStack`; initialize/list_tools и установление транспорта имеют таймауты. Вызов MCP реализует polling отмены, deadline, отмену ожидающей coroutine и потребление результата завершённой задачи. `chat()` закрывает hub в `finally`.
- Найдено ограничение покрытия: текущий `Mike/tests/test_mcp_security.py` проверяет конфигурацию, DNS pinning и решения PermissionManager, но не содержит выделенных тестов для `_call_tool_cancellable` (успешный ответ, timeout, отмена, позднее завершение) и гарантии закрытия AsyncExitStack при частичном отказе подключения. Сам кодовый дефект этими наблюдениями не доказан; изменение lifecycle/permission-контрактов без Foundation-согласования не выполнялось.
- Выбранная задача этого прохода: зафиксировать проверенный lifecycle-аудит и узкий пробел интеграционного покрытия, не создавать конкурирующий executor и не менять поведение MCP без тестов/контрактного решения. Изменён только roadmap.
- Локальные тесты MCP не запускались: доступный GitHub-коннектор не предоставляет локальную среду выполнения. Кроме указанного plugin-worker run, отдельный новый CI для MCP lifecycle в этом проходе не запускался. Нельзя считать timeout/cancellation/cleanup полностью проверенными только по чтению кода.
- Следующий приоритет 03:00: добавить изолированные async-тесты для `_call_tool_cancellable` на завершение, timeout и cancel, плюс тест закрытия AsyncExitStack после частичного connect failure; сначала сверить поведение с Foundation-контрактами и актуальными тестовыми фикстурами. Не менять production-код, пока эти тесты не подтвердят конкретную проблему.
- Все изменения остаются в `mikee-unification-work`; PR, merge и изменения `main` не выполнялись.


## AI RUNTIME / MEMORY / TASK MANAGER — preserve Knowledge Base index on unreadable folder config (2026-12-07)

- Реализована узкая защита источника `files` в Knowledge Base. Ранее `folders()` сводила ошибку чтения/JSON и валидный пустой список к одному `[]`; при `Service.sync(full=True)` это могло запустить destructive `sync_source("files", [], complete=True)` и удалить производные поисковые записи.
- В `Mike/mike/knowledge.py` добавлен `load_folders_config()`: валидный список (включая явный `[]`) возвращается как список, а недоступная/невалидная конфигурация обозначается `None`. Существующий UI-facing `folders()` сохраняет прежний list-контракт. Полная синхронизация теперь пропускает только источник `files` при `None`, сохраняя прежний индекс; валидный пустой список по-прежнему передаётся в полный sync и удаляет устаревшие записи согласно существующему контракту.
- Добавлен `Mike/tests/test_knowledge_sync.py`: проверка missing/malformed config → `None`; валидный пустой JSON → `[]`; Service не вызывает синхронизацию `files` при недостоверной конфигурации; Service вызывает полный пустой sync при валидном `[]`.
- Коммиты: implementation `7fc9a0caff7bd8ceb791f911489a8355b7cef9da`; regression tests `f389e0fefe447c24c460fe5ec4441d18f557cc12`. Изменены только `Mike/mike/knowledge.py` и новый тестовый файл. Альтернативный KB store, Task Manager или источник истины не создавались; формат JSON/SQLite не менялся.
- GitHub Actions для implementation SHA: [47733303054](https://github.com/ChillKailh/Mikee/actions/runs/47733303054) — Linux syntax/Ruff success; Windows job ещё выполнялся при фиксации этого промежуточного статуса. Для test SHA: [47733326940](https://github.com/ChillKailh/Mikee/actions/runs/47733326940) — Linux syntax/Ruff success; Windows dependency installation ещё выполнялась, unit tests не стартовали. Локальные тесты в GitHub-only окружении не запускались. Не считать Windows/полный workflow успешным до завершения.
- Ревью: повторно получены оба файла с рабочей ветки; тесты проверяют различие между unavailable и valid-empty, а также вызов Service. Основной остаточный риск: конфигурация с синтаксически валидным списком строк, но с отсутствующими/недоступными каталогами всё ещё фильтруется существующей политикой `folders()`/loader; текущая задача адресует ошибки чтения/разбора и некорректный корневой тип, не переопределяя семантику удаления каталогов, удалённых пользователем.
- Следующий приоритет: завершить разбор Windows/Linux CI для test SHA; при отказе исправлять только подтверждённую причину. После зелёного workflow отдельно исследовать lifecycle сохранения/возобновления Task Manager, не создавая второй реестр задач.
- Все изменения остаются в `mikee-unification-work`; `main` не изменялась, PR/merge не выполнялись.


## INTEGRATION / SECURITY / QUALITY — cross-track verification (2026-12-07)

- Повторная проверка выполнена на актуальном HEAD до этой записи: `137731790e1d99d9f83cace36238a494cf26b553`; `main...mikee-unification-work`: 42 коммита впереди, 0 позади; merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. Ветка содержит завершённые изменения направлений 03:00 и 05:00; предыдущие записи roadmap обновлены с учётом их коммитов.
- Plugin worker UTF-8: Actions [47611304400](https://github.com/ChillKailh/Mikee/actions/runs/47611304400) для SHA `0984813003fc78232541890f5413909960db42ea` завершился success; оба jobs (Linux syntax/Ruff и Windows Ruff/unittest) — success. Ранее красный run `47591811065` относится к предшествующему дефектному состоянию и исправлен последующим коммитом; не считать его текущим статусом.
- Knowledge Base folder sync: implementation SHA `7fc9a0caff7bd8ceb791f911489a8355b7cef9da` — [run 47733303054](https://github.com/ChillKailh/Mikee/actions/runs/47733303054), success; regression-test SHA `f389e0fefe447c24c460fe5ec4441d18f557cc12` — [run 47733326940](https://github.com/ChillKailh/Mikee/actions/runs/47733326940), success. Последний run содержит два завершённых успешных jobs: Linux syntax/Ruff и Windows Ruff/unittest. Это закрывает ранее ожидавшееся подтверждение CI.
- Повторно просмотрены текущие `Mike/mike/plugin_runner.py`, `Mike/tests/test_plugin_runner.py`, `Mike/mike/knowledge.py` и `Mike/tests/test_knowledge_sync.py`. Worker использует явный UTF-8 decode/encode через binary streams; KB различает unavailable config (`None`) и валидный пустой список (`[]`). Тесты KB проверяют решения Service через RecordingKB/mock, но не проверяют сохранение реальных строк в SQLite до/после sync. Поэтому логика вызова защищена регрессиями, а end-to-end сохранность индекса на реальном KB остаётся дополнительным интеграционным покрытием.
- Выбранная задача 07:00 — обновить cross-track quality gate по завершённым фактическим CI и явно обозначить границу текущего покрытия; production-код не менялся, чтобы не дублировать 03:00/05:00.
- Проверки этого прохода: GitHub ref/compare, повторное чтение четырёх исходных файлов и roadmap; jobs обоих CI runs проверены через GitHub Actions API. Локальные тесты не запускались в GitHub-only среде. Новый CI для этой документационной записи не запускался.
- Остаточные риски: plugin worker ограничивает путь и протокол, но это не полноценная OS sandbox-изоляция; KB regression tests пока не проверяют реальную сохранность SQLite-индекса после невалидной конфигурации. Не объявлять полную sandbox-изоляцию плагинов или end-to-end устойчивость KB доказанной.
- Следующий интеграционный приоритет: отдельный тест на временной SQLite KB, который сначала индексирует файл, затем выполняет sync при недоступной конфигурации и проверяет сохранение документа; затем проверить валидный пустой список и ожидаемое удаление. Согласовать тест с направлением 05:00, не менять его production-код параллельно.
- Изменена только эта запись roadmap. Все изменения остаются в `mikee-unification-work`; `main`, PR и merge не затрагивались.

## PLUGINS / SKILLS / MCP — MCP tool-call lifecycle regressions (2026-12-08)

- Аудит выполнен на актуальном HEAD `8513313858cf29606d4a7d690a8e25e0e48f9370`; сравнение `main...mikee-unification-work`: 43 коммита впереди, 0 позади; merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. Учтены последние коммиты Knowledge Base и cross-track verification. Новые изменения в Plugin worker/Skills/MCP production-код не вносились.
- Повторно проверены `mcp_connectors.py`, `Mike/tests/test_mcp_security.py`, `plugin_runner.py` и тесты worker. В MCP один `_call_tool_cancellable` оборачивает `session.call_tool`, применяет deadline и внешний cancel callback, отменяет незавершённую coroutine и потребляет результат задачи при позднем завершении. Отдельных тестов этих трёх основных ветвей до текущего изменения не было.
- Выбранная задача: добавить узкие async-регрессии для успешного MCP tool result, timeout с отменой pending coroutine и внешней отмены через `LocalCancelled`. Изменён только `Mike/tests/test_mcp_security.py`; добавлен импорт `asyncio`. Тесты используют fake session, не выполняют сетевых запросов и не меняют production-контракт. Отмена синхронизирована через `asyncio.Event`, чтобы worker coroutine успела стартовать до проверки отмены.
- Коммиты: `3707fe47d5db1c2932faf55e40389ab11f4c0770` (первоначальные тесты), `ca1563c594b20fc5a2221175924f0a231308b7f5` (импорт asyncio), `bf38c9eb53a5c1b7b014b4c248bfe372121b3b8f` (детерминированная синхронизация отмены). Итоговый тестовый файл повторно прочитан с GitHub; три сценария присутствуют.
- Локальные тесты **не запускались**: доступен GitHub connector, но не локальная среда выполнения репозитория. CI для промежуточных test commits: [47951535424](https://github.com/ChillKailh/Mikee/actions/runs/47951535424) и [47951544474](https://github.com/ChillKailh/Mikee/actions/runs/47951544474) — на момент записи оба `in_progress`; Windows/Linux итог ещё не подтверждён. Предыдущий профильный CI Plugin worker [47611304400](https://github.com/ChillKailh/Mikee/actions/runs/47611304400) завершился success для SHA `0984813003fc78232541890f5413909960db42ea`, но не покрывает новые MCP tests.
- Ревью: diff ограничен 56 добавленными строками в одном тестовом файле относительно `main` (включая эти регрессии); production-файлы, ToolRegistry, PermissionManager, Skills, MCP transport и Plugin worker не менялись. Не создавались альтернативные реестры, permission systems или execution engines. Отдельный тест закрытия `AsyncExitStack` после частичного connect failure остаётся незакрытым; эти три unit-level сценария не доказывают весь MCP lifecycle и не являются integration-проверкой реального сервера.
- Следующий приоритет: дождаться Windows и Linux jobs для итогового test SHA; затем добавить отдельную интеграционную проверку `AsyncExitStack` cleanup при частичном отказе подключения, предварительно сверив фикстуры и не дублируя другие направления. Не объявлять MCP lifecycle завершённым до этих проверок.
- Все изменения остаются в `mikee-unification-work`; `main`, PR и merge не затрагивались.


## AI RUNTIME / MEMORY / TASK MANAGER — TaskRegistry lifecycle regression coverage (2026-12-08)

- Идентификатор: `FT/05/task-registry-lifecycle-regressions`. Аудит выполнен на HEAD `c213317f42ad067251218520f5bb9647fd6d1975`; перед созданием тестов повторно проверен актуальный HEAD. После коммитов сравнение `main...mikee-unification-work`: 49 коммитов впереди, 0 позади; merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`.
- Выбранная задача: закрыть отсутствие прямого регрессионного покрытия существующего `TaskRegistry` в `Mike/mike/background_tasks.py`. Нового Task Manager или persistent scheduler не создавалось; production-контракт и формат состояния не менялись.
- Добавлен `Mike/tests/test_background_tasks.py`: четыре детерминированных сценария — timeout ожидания закрывает admission до `resume()`; вызов `wait()` из собственного worker отклоняется без self-join и не закрывает registry; `call()` возвращает результат и пробрасывает исключение worker; `call()` сообщает об отказе после shutdown и снова работает после `resume()`. Синхронизация использует `threading.Event`, без сетевых/внешних зависимостей.
- Коммиты: `750ffea01542b54502b63de1e9493dceb28f2cd8` (добавление тестов), `352018c7cc4fc18c29c0b83f271c5cb2732ba1fc` (устранение гонки в assertions очистки после `call()`). Итоговый файл повторно прочитан с GitHub. Изменён только новый тестовый файл; production-файлы не затронуты.
- CI: Actions [47974860838](https://github.com/ChillKailh/Mikee/actions/runs/47974860838) для первоначального test commit `750ffea...` — Linux syntax/Ruff успешно; Windows job на момент записи ещё выполнялся (установка Python/зависимостей, unittest ещё не стартовал). Для итогового SHA `352018c...` отдельный CI run в проверенной выборке не обнаружен. Локальные тесты не запускались: доступный GitHub connector не предоставляет среду исполнения репозитория. Следовательно, четыре теста добавлены, но их фактическое выполнение пока не подтверждено.
- Ранее завершённый MCP lifecycle CI: [47951561923](https://github.com/ChillKailh/Mikee/actions/runs/47951561923) для SHA `bf38c9e...` — success; два предшествующих запуска [47951535424](https://github.com/ChillKailh/Mikee/actions/runs/47951535424) и [47951544474](https://github.com/ChillKailh/Mikee/actions/runs/47951544474) завершились failure. Последующий success покрывает итоговый MCP test commit, но не текущие TaskRegistry tests.
- Ревью: проверены итоговый тестовый файл, текущая реализация `TaskRegistry` и полный diff относительно `main`; тесты не меняют поведение приложения. Основной остаточный риск — эти unit-тесты не проверяют persisted task recovery, планирование/повторный запуск расписания или конкурентную сериализацию нескольких операций над одним пользовательским заданием; текущий `TaskRegistry` — реестр worker-потоков, не долговременный Task Manager. Не заявлять полный lifecycle задач завершённым.
- Следующий приоритет: дождаться Windows job для [47974860838](https://github.com/ChillKailh/Mikee/actions/runs/47974860838); затем проверить итоговый SHA `352018c...` на CI (при необходимости повторным безопасным запуском workflow). После этого отдельно изучить фактический persistent task/scheduler path и определить, какие состояния задач уже хранятся и восстанавливаются, прежде чем менять код.
- Все изменения остаются в `mikee-unification-work`; `main`, PR и merge не затрагивались.

## INTEGRATION / SECURITY / QUALITY — TaskRegistry Windows CI failure triage (2026-12-08)

- Аудит выполнен на актуальном HEAD `7805448b0a4a62c792ceee7f0cc16354745ebe1d`; `main...mikee-unification-work`: 50 коммитов впереди, 0 позади; merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. Учтены свежие MCP lifecycle тесты и TaskRegistry изменения направления 05:00.
- Выбранная интеграционная задача: установить точную причину красного Windows CI для TaskRegistry regression tests и зафиксировать quality gate, не дублируя профильное исправление направления 05:00.
- Получены логи Windows job [47974873474](https://github.com/ChillKailh/Mikee/actions/runs/47974873474): 578 тестов, 1 failure — `test_call_returns_result_and_propagates_worker_error`, `Mike/tests/test_background_tasks.py:63`; ожидался `ValueError("worker failed")`, но исключение не было получено вызывающим тестом. Linux syntax/Ruff job этого run — success. Предыдущий run [47974860838](https://github.com/ChillKailh/Mikee/actions/runs/47974860838) также завершился failure в Windows; Linux — success. Это конкретная воспроизводимая CI-ошибка тестового сценария, но по имеющимся логам пока нельзя доказать дефект production TaskRegistry: исходный код `TaskRegistry.call()` сохраняет исключение в outcome и повторно поднимает его после Event.
- Текущий test-файл и `Mike/mike/background_tasks.py` повторно прочитаны с текущей ветки и SHA тестового blob совпадает с файлом из неуспешного run. Других Windows/Linux run для итогового TaskRegistry test SHA в актуальной выборке не найдено. Локально тесты не запускались; GitHub-only среда не предоставляет локальный Windows runtime.
- Ревью: production-код TaskRegistry и тесты не менялись этим интеграционным направлением. Не делалось предположений о причине на основании одного stack trace; требуется профильная диагностика импорта/исполнения теста и точечный regression fix направлением 05:00. Нельзя считать TaskRegistry lifecycle tests прошедшими Windows CI.
- Отдельно: MCP lifecycle итоговый run [47951561923](https://github.com/ChillKailh/Mikee/actions/runs/47951561923) завершился success на Windows и Linux; это не подтверждает TaskRegistry.
- Изменена только эта интеграционная запись roadmap. Commit: будет указан после сохранения записи. Новые тесты/локальные проверки в этом запуске не выполнялись; CI для документационной записи не запускался.
- Следующий приоритет: направление 05:00 должно изолировать причину несрабатывания `assertRaisesRegex` в Windows для вызова `TaskRegistry.call()`, устранить её без ослабления проверки проброса исключения и получить новый зелёный Windows/Linux run. После этого 07:00 повторно проверит итоговый SHA и сквозной shutdown/call lifecycle.
- Все изменения остаются в `mikee-unification-work`; `main`, PR и merge не затрагивались.


## PLUGINS / SKILLS / MCP — MCP partial-connect cleanup regression (2026-12-09)

- Идентификатор: `FT/03/mcp-partial-connect-cleanup`. Аудит выполнен на HEAD `3236f885ec8e50546c7eb59a084b9c1228dfef9a`; актуальное сравнение `main...mikee-unification-work`: 51 коммит впереди, 0 позади; merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`.
- Выбранная задача: добавить интеграционно ориентированную регрессию на закрытие уже зарегистрированных ресурсов `AsyncExitStack`, если MCP-подключение частично прошло, а затем завершилось ошибкой и `_Hub.open()` не получил ни одного инструмента.
- Изменён только `Mike/tests/test_mcp_security.py`. Тест `TestMCPHubCleanup.test_chat_closes_entered_resources_after_partial_connect_failure` подменяет сетевое подключение, регистрирует fake async context manager в реальном stack и заставляет следующий шаг подключения завершиться ошибкой. Проверяется, что публичный `chat()` пробрасывает `MCPError`, но его `finally` закрывает ранее открытый ресурс. Сеть и внешние серверы не используются; production-код, ToolRegistry и PermissionManager не менялись.
- Коммит теста: `1b6bf300b6a8908158bce4fa04e086a60b0a3121` (ссылка: https://github.com/ChillKailh/Mikee/commit/1b6bf300b6a8908158bce4fa04e086a60b0a3121). Итоговый файл повторно получен из GitHub после записи.
- CI для test SHA: [run 48199526428](https://github.com/ChillKailh/Mikee/actions/runs/48199526428) запущен и на момент проверки имеет статус `in_progress`. Linux syntax и Ruff шаги завершились `success`; Windows job ещё выполняется, установка Python/зависимостей и unittest пока не завершены. Локальные тесты не запускались: доступна GitHub-only среда без runtime репозитория.
- Ревью: изменение ограничено одним тестом; проверяется cleanup через реальный `_Hub.close()` в `chat()` finally, а не прямым ручным закрытием в тесте. Тест не доказывает очистку реального MCP stdio/HTTP транспорта на всех платформах и не заменяет тесты сетевых ошибок.
- Связанный CI: MCP call lifecycle [47951561923](https://github.com/ChillKailh/Mikee/actions/runs/47951561923) завершился success на Windows и Linux для SHA `bf38c9e...`; он не содержит новый cleanup-тест. Отдельно обнаруженные неуспешные CI TaskRegistry принадлежат направлению 05:00 и не дублируются здесь: [47974873474](https://github.com/ChillKailh/Mikee/actions/runs/47974873474).
- Следующий приоритет: проверить новый cleanup-тест на Windows и Linux CI; затем, если он зелёный, отдельно покрыть ошибку инициализации MCP session после открытия transport и проверить, что все вложенные контекстные менеджеры закрываются в обратном порядке.
- Все изменения остаются в `mikee-unification-work`; `main`, PR и merge не затрагивались.

## FOUNDATION / ARCHITECTURE — MCP failed-server resource ownership finding (2026-12-09)

- Проверены актуальные HEAD `62cd37b0daac94f3176ea1286b868a7839c23a45`, `Mike/mike/mcp_connectors.py` и `Mike/tests/test_mcp_security.py`. Сравнение `main...mikee-unification-work`: 54 коммита ahead, 0 behind; merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`.
- Подтверждён архитектурный нюанс: `_Hub.open()` использует один общий `AsyncExitStack` для всех серверов и перехватывает `Exception` от каждого `_connect()`, продолжая подключение следующих серверов. Если `_connect()` успел зарегистрировать transport/session в общем stack, а затем упал, эти ресурсы остаются открытыми до `_Hub.close()`, даже если другой сервер успешно предоставил инструменты. Это не обязательно утечка после завершения чата, но удерживает частично созданные ресурсы до конца всего запроса и связывает их lifetime с успешными серверами.
- Текущий тест `test_chat_closes_entered_resources_after_partial_connect_failure` проверяет полный отказ без инструментов и закрытие в публичном `chat()` finally. Он не проверяет смешанный сценарий: сервер A частично открыл ресурс и упал, сервер B успешно подключился, после чего чат продолжил работу. Следовательно, текущая регрессия не доказывает немедленный rollback ресурсов неудачного сервера.
- Текущий quality gate: workflow [48199526428](https://github.com/ChillKailh/Mikee/actions/runs/48199526428) для тестового SHA `1b6bf300b6a8908158bce4fa04e086a60b0a3121` завершился failure в Windows `unittest`; Linux syntax/Ruff job прошёл. Последующий HEAD `62cd37b0...` — документационное уточнение, не исправление кода и не новый зелёный CI. Точную строку падения по доступному job summary установить не удалось; не приписывать сбой конкретному production-дефекту без диагностического лога.
- Решение Foundation: не менять production-код в этом проходе. Передать профильному направлению 03:00 узкую проверку rollback semantics: либо использовать отдельный `AsyncExitStack` на сервер и переносить его ownership в Hub только после успешной инициализации, либо явно закрывать checkpoint ресурсов при ошибке подключения. Выбор требует проверки совместимости с обратным порядком закрытия и вложенными context managers. Не создавать второй глобальный менеджер соединений.
- Критерии приёмки: fake server A регистрирует два вложенных async context managers и затем падает; fake server B успешно публикует инструмент; A resources закрыты до начала обработки tool calls B, B остаётся доступен; закрытие Hub закрывает B ровно один раз; отдельный сценарий полного отказа продолжает проходить. Все тесты без сети.
- Локальные тесты не запускались. Не создавались новые тесты или production-изменения в этом архитектурном проходе. `main`, PR и merge не затрагивались.
- Следующий приоритет: 03:00 — воспроизвести смешанный partial-failure сценарий и реализовать минимальный per-server rollback; 06:00 — проверить CI failure run `48199526428` по диагностическому артефакту и подтвердить итоговый статус нового SHA; 07:00 — проверить cleanup порядок и отсутствие двойного закрытия.


## AI RUNTIME / MEMORY / TASK MANAGER — TaskRegistry Windows regression test correction (2026-12-09)

- Идентификатор: `FT/05/task-registry-test-admission-reset`. Аудит выполнен на актуальном HEAD `bf0d057df8244d325b8abe95565091b697ee433a`; сравнение `main...mikee-unification-work`: 55 коммитов впереди, 0 позади; merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. Учтены новые MCP и Foundation записи; профильная задача MCP не дублировалась.
- Выбрана задача: установить причину двух Windows CI failures для `TestTaskRegistry.test_call_returns_result_and_propagates_worker_error`. Логи [47974873474](https://github.com/ChillKailh/Mikee/actions/runs/47974873474) и [48199526428](https://github.com/ChillKailh/Mikee/actions/runs/48199526428) показывают соответственно 578/579 тестов, по одному падению в этом тесте: ожидался `ValueError("worker failed")`, но он не был получен.
- Причина установлена по последовательности теста и контракту `TaskRegistry.wait()`: тест сначала выполняет успешный `call()`, затем вызывает `wait()`, который штатно закрывает приём новых задач (`_accepting=False`), и сразу делает второй `call()` без `resume()`. Поэтому второй вызов корректно возвращает `(False, None)`; production-код `TaskRegistry.call()` не обязан запускать worker после shutdown. Это ошибка тестового сценария, а не подтверждённый дефект TaskRegistry.
- Изменён только `Mike/tests/test_background_tasks.py`: перед вторым вызовом `call()` добавлен `self.registry.resume()`, с комментарием о том, что `wait()` намеренно закрывает приём задач. Проверка проброса исключения сохранена и не ослаблена. Production-код и публичные контракты не менялись.
- Коммит: `006540a944622d4fc6b65c99a4e4144f4689c384` — [Исправить lifecycle тест после штатного shutdown TaskRegistry](https://github.com/ChillKailh/Mikee/commit/006540a944622d4fc6b65c99a4e4144f4689c384). Файл теста повторно прочитан с текущей ветки; добавленный `resume()` подтверждён.
- Проверки: diff коммита просмотрен; изменение ровно две строки в одном тесте. Linux syntax/Ruff и Windows unittest для нового SHA на момент записи ещё не запускались: новый Actions run в доступном списке отсутствовал. Локальный runtime недоступен, поэтому локальный unittest не запускался. Предыдущие Windows runs [47974873474](https://github.com/ChillKailh/Mikee/actions/runs/47974873474) и [48199526428](https://github.com/ChillKailh/Mikee/actions/runs/48199526428) — failure из-за указанной ошибки теста; Linux syntax/Ruff в обоих runs — success.
- Остаточный риск: исправление устраняет доказанную причину данного тестового падения, но не подтверждает полный lifecycle TaskRegistry и не заменяет проверку итогового SHA на Windows/Linux. Нет оснований менять production-код только на основании этих двух логов.
- Следующий приоритет: проверить новый push CI для SHA `006540a...`; если Actions не запустился автоматически, зафиксировать это и запросить безопасный повторный запуск доступного workflow, не меняя код ради запуска. После зелёного CI исследовать persistent task/scheduler path отдельно.
- Все изменения остаются в `mikee-unification-work`; `main`, PR и merge не затрагивались.


## INTEGRATION / SECURITY / QUALITY — Fast Track verification (2026-12-09)

- Аудит выполнен по актуальным файлам рабочей ветки. Сравнение `main...mikee-unification-work`: 57 коммитов ahead, 0 behind; merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. Перед записью повторно получены актуальные roadmap и тесты.
- Направление 05:00 исправило тестовый сценарий TaskRegistry: после `wait()` тест теперь явно вызывает `resume()` перед следующим `call()`. Это согласуется с контрактом `wait()`, который закрывает admission; production-код не менялся. Коммит `006540a944622d4fc6b65c99a4e4144f4689c384`.
- Подтверждён push CI для этого SHA: [48212613614](https://github.com/ChillKailh/Mikee/actions/runs/48212613614) — Windows Ruff/unittest success и Linux syntax/Ruff success. Предыдущий [48199526428](https://github.com/ChillKailh/Mikee/actions/runs/48199526428) остаётся историческим failure на предшествующем SHA; его Windows лог подтвердил отсутствие `ValueError` именно потому, что тест не возобновлял TaskRegistry после `wait()`. Исправление сохранило проверку проброса исключения.
- Отдельный MCP cleanup-риск остаётся открытым для направления 03:00: текущий `test_chat_closes_entered_resources_after_partial_connect_failure` проверяет полный отказ и закрытие ресурсов в `chat()` finally, но не смешанный сценарий, когда сервер A частично открыл ресурсы и упал, а сервер B успешно подключился. Немедленный rollback ресурсов A до использования B не доказан. Не дублировать профильную реализацию; требуется тест смешанного partial-failure сценария и проверка порядка/однократности закрытия.
- В этом интеграционном проходе production-код и тесты не изменялись. Обновлена только эта запись roadmap. Локальные тесты не запускались; новый CI для документационного изменения не запускался. CI 48212613614 подтверждает только SHA 006540a..., не последующий документационный коммит.
- Следующий приоритет: 03:00 — завершить MCP per-server rollback/ownership проверку на mixed partial-failure; 07:00 — проверить её Windows/Linux CI и убедиться, что ресурсы не закрываются дважды. TaskRegistry test regression на SHA 006540a... подтверждена обоими CI jobs; это не является заявлением о полной готовности Task Manager.
- Все изменения остаются в `mikee-unification-work`; `main`, PR и merge не затрагивались.
## FINAL UNIFICATION & HARDENING CHECKPOINT (2026-12-09)

- Рабочая ветка: `mikee-unification-work` (база `main` не изменялась, слияние и PR не выполнялись).
- **MCP per-server rollback (`Mike/mike/mcp_connectors.py`, `Mike/tests/test_mcp_security.py`):** `_Hub._connect()` теперь использует изолированный `AsyncExitStack` на каждый сервер и переносит владение в `self.stack` через `pop_all()` только после успешных `initialize()`, `list_tools()` и сборки инструментов (сохраняя исходный контракт `_Hub._connect` для source-level тестов). Добавлена регрессия `test_mixed_partial_failure_rolls_back_failed_server_immediately_and_closes_healthy_once`: при падении `server_a` его `session` и `transport` закрываются в обратном порядке сразу до работы с `server_b`, а ресурсы здорового `server_b` закрываются ровно один раз при `hub.close()`.
- **Knowledge Base SQLite end-to-end (`Mike/mike/knowledge.py`, `Mike/tests/test_knowledge_sync.py`):** исправлена привязка `FOLDERS_FILE` в `load_folders_config(path=None)`. Добавлен реальный SQLite + `sqlite-vec` тест `test_real_sqlite_index_preserved_on_invalid_config_and_cleared_on_valid_empty`, подтверждающий сохранение проиндексированных строк при битой/отсутствующей конфигурации папок и их удаление при валидном пустом списке `[]`.
- **ToolRegistry audit log (`Mike/mike/tool_registry.py`, `Mike/tests/test_tool_registry.py`):** добавлен потокобезопасный ограниченный журнал решений (`AuditEntry`, `audit_log(limit=100)`, `clear_audit_log()`) без сохранения аргументов и секретов.
- **Plugins & Skills lifecycle + integration (`Mike/mike/plugins.py`, `Mike/mike/skills.py`, `Mike/tests/test_plugins_skills_integration.py`):**
  - В `skills.py` добавлена runtime-валидация `validate(spec)` на входе `skills.run()`, отзыв сохранённого разрешения `revoke_grant(name)` без удаления файла и сброс кэша при `save()`/`delete()`.
  - В `plugins.py` добавлены `errors()`, `list_all()`, безопасное включение/отключение `set_enabled(name, enabled)`, удаление `remove(name, explicit_consent=...)` через `ToolRegistry` (`plugin.delete`), а также очистка дерева дочерних процессов при таймауте (`_terminate_process_tree` / `_run_subprocess_bounded`).
  - Добавлен сквозной интеграционный набор `Mike/tests/test_plugins_skills_integration.py` (5 тестов: Skill → Plugin → ToolRegistry, отзыв при изменении файла плагина, `revoke_grant`, disable/enable/remove, runtime-отклонение вредоносного `spec`, завершение дочернего процесса при таймауте).
- **Фактические проверки (локальный Linux-раннер):** `python3 tests/run_checks.py` — синтаксис OK, `ruff check --select F` OK, **562 теста обнаружено, 0 падений, 67 помечены «нужен Windows»** (495 тестов реально выполнены и прошли локально). Windows CI на GitHub Actions и живой запуск на ПК пользователя (микрофон, F9/F10, Jarvis TTS, pywebview, `install.ps1`, реальная Ollama и интеграции) **не выполнялись** в этом окружении и должны быть проверены после применения bundle/архива на Windows и отправки ветки в GitHub.


---

## Финальная сборка продукта Mike (2026-12-09, ветка `mikee-unification-work`)

### Матрица трассируемости (ТРЕБОВАНИЕ → МОДУЛЬ → РЕАЛИЗАЦИЯ → ТЕСТ → РЕЗУЛЬТАТ)

| Требование | Модуль | Реализация | Тест | Результат |
|---|---|---|---|---|
| Идентичность Mike, тихий старт | `config.py`, `mike.py`, `settings.py`, `ui.html` | Убран автозапуск речи при старте (`SILENT_STARTUP=True`), убраны ссылки на Jarvis в UI/TTS | `test_ui_bridge_contract.py` | Проверено в Linux; живой старт ожидает Windows |
| Ollama-only, 3 режима и 3 уровня моделей без автоскачивания | `local_llm.py`, `config.py`, `workspace_store.py` | `list_models_detailed`, `check_ollama_status`, `resolve_model` (чат → проект → глобально) | `test_workspace_store.py` | Пройдено в Linux (mock `/api/tags`); живой Ollama на ПК пользователя |
| Локальный TTS (без облачного Fish/Edge) | `tts.py`, `requirements.txt` | Piper (RU/EN + автоопределение языка) + Windows SAPI5 офлайн fallback | `test_voice_control_chrome_vision.py`, `TestWarmCache` | Пройдено в Linux (логика/кэш); живой звук ожидает Windows |
| Чаты, история, ветвление, бэкап, 3 уровня памяти | `workspace_store.py` | SQLite WAL, нормальные/код-чаты, редактирование, ветки, поиск, экспорт, 3 уровня памяти, ручной JSON-бэкап | `test_workspace_store.py` | Пройдено в Linux (SQLite реальный) |
| Модульные вложения и буфер обмена | `attachments.py` | PDF, DOCX, XLSX, CSV, TXT/код, ZIP, изображения, вставка base64/dataURL | `test_workspace_store.py` | Пройдено в Linux |
| Coding Agent (Plan/Autonomous/Review), Diff, Git, Контрольные точки | `checkpoints.py`, `code_agent.py`, `local_code.py` | 3 режима, авто-снимки перед правками, unified diff, согласие на откат, `git_overview` | `test_checkpoints_and_modes.py` | Пройдено в Linux (реальный Git + файлы) |
| Мультиагентная система и квоты 6 ГБ VRAM / 16 ГБ RAM | `multi_agent.py`, `performance.py` | Динамический подбор ролей, блокировка конфликтующих файлов, 3 профиля (`eco`/`balanced`/`max`) | `test_activity_hooks_multiagent.py` | Пройдено в Linux |
| Расширения: Plugins, Skills, MCP, Hooks | `plugins.py`, `skills.py`, `mcp_connectors.py`, `hooks.py`, `tool_registry.py` | Жизненный цикл, `HookManager`, per-server MCP rollback, журнал аудита `ToolRegistry` | `test_plugins_skills_integration.py`, `test_activity_hooks_multiagent.py` | Пройдено в Linux |
| Центр активности и восстановление задач после перезапуска | `activity.py` | SQLite-трекер, пауза/возобновление/отмена, `recover_after_restart` (safe vs confirm) | `test_activity_hooks_multiagent.py` | Пройдено в Linux |
| Управление Windows (3 уровня), Chrome, Vision | `computer_control.py`, `chrome_control.py`, `vision.py`, `voice.py` | Normal/Work/Critical политика, UIA, изолированный Chrome, индикатор и стоп Vision, голосовые команды | `test_voice_control_chrome_vision.py` | Логика/политики пройдены в Linux; UIA/Chrome/голос ожидают Windows |
| Модернизированный UI (чат + IDE) и контракт `ui.Api` | `ui.html`, `ui.py`, `workspace_bridge.py` | Светлая/тёмная/авто тема, акцент, компактный чат + IDE, все разделы | `test_ui_bridge_contract.py` | Контракт JS↔Python проверен в Linux; рендер pywebview ожидает Windows |
| Установщик Windows `.exe` и CI/CD | `installer/mike_setup.py`, `mike.spec`, `mike_installer.iss`, `build_installer.ps1`, `.github/workflows/mike-windows.yml` | Мастер настройки, PyInstaller + Inno Setup, сохранение пользовательских данных при удалении | `test_installer_setup.py` | Конфигурация и мастер проверены в Linux; сборка `.exe` выполняется на `windows-latest` CI |

### Честный статус проверок
- **Пройдено в Linux (Python 3.11)**: `python3 tests/run_checks.py` — **591 тестов обнаружено, 0 упало** (523 выполнено локально, 68 помечены «нужен Windows»).
- **Ожидает проверки на Windows (CI `windows-latest` и ПК пользователя)**: 68 Windows-only тестов (`pywebview`, `sounddevice`, `winsound`, `pycaw`, `ctypes.windll`), сборка `Mike-Setup.exe`, живой микрофон/GigaAM/Piper/SAPI5, реальный Chrome/UIA и локальный Ollama.

## Этап 2 — Реализованные улучшения (Блоки 1–6)
- **Блок 1 (Бэкенд и гибридная память)**: стриминг ответов Ollama по токенам (`ui.stream_start/delta/end`, `mike.ask_ollama`), автоматическое извлечение устойчивых фактов в гибридную память (`workspace_bridge.auto_remember_from_text`), API прикрепления/удаления документов проекта (`ws_add_project_document` / `ws_remove_project_document`), хук `on_shutdown` и UI-хук `show_handoff/clear_handoff`.
- **Блок 2 (Интерфейс в стиле Claude Desktop + Claude Code)**: переработан `Mike/mike/ui.html` — офлайн Markdown-рендерер с кнопкой копирования кода, живой стриминг с курсором, IDE-поток со сворачиваемыми Tool Call карточками, встроенными карточками подтверждений (`resolveCodeApproval`) и цветным unified Diff, управление чатами (переименование, закрепление, архив, ветвление, редактирование), документы проектов, редактирование памяти, переключатели плагинов/хуков и баннер Control Handoff.
- **Блок 3 (Реальная CDP-автоматизация Google Chrome)**: в `Mike/mike/chrome_control.py` реализованы локальные CDP HTTP `/json` и pure-Python RFC 6455 WebSocket клиент (`launch_chrome_with_cdp`, `list_tabs`, `new_tab`, `activate_tab`, `close_tab`, `navigate_tab`, `extract_page_text`, `fill_form_field`, `click_element`) с соблюдением `NETWORK_ENABLED`, SSRF-проверки, изолированного профиля, явного согласия и детекции CAPTCHA без обхода.
- **Блок 4 (Активный Windows UI Automation + Control Handoff)**: в `Mike/mike/computer_control.py` добавлены `uia_find_controls`, `uia_click_control`, `uia_set_text` на встроенном `System.Windows.Automation` (передача пользовательских данных строго через `env`, без command injection), 3-уровневая политика безопасности и потокобезопасный `ControlHandoff` с мгновенным возвратом контроля.
- **Блок 5 (Tool-Enabled субагенты coder и tester)**: в `Mike/mike/multi_agent.py` субагенты `coder` и `tester` получили реальный доступ к файлам проекта с защитой от path traversal, автоматическим созданием pre-edit контрольной точки (`checkpoints.create_checkpoint`), per-file блокировками, unified diff, проверкой синтаксиса Python и реальным запуском тестов при строгом соблюдении лимитов 6 ГБ VRAM / 16 ГБ RAM.
- **Блок 6 (Локальный каталог голосов Piper и голосовой контроль)**: в `Mike/mike/tts.py` добавлены прозрачный каталог RU/EN голосов `PIPER_VOICE_CATALOG` и `download_piper_voice()` строго по явному согласию пользователя (без затрагивания моделей Ollama), а в `Mike/mike/mike.py` подключены голосовые команды управления (`Подожди` / `Продолжай` / `Отмени` / `Остановись`) в `handle_barge_audio` и `try_local_command`.

## Этап 3 — Интеллектуальный оркестратор и управляемое самообучение (Блоки 7–8)
- **Блок 7 (Единый ReAct / Tool-Calling оркестратор + Repo Map + Context Compaction + `MIKE.md`)**: в `Mike/mike/agent_orchestrator.py` реализован сквозной цикл `ollama /api/chat` с нативным `tools` (и JSON-fallback), компактной AST-картой проекта (`build_repo_map`), подгрузкой `MIKE.md`/`CLAUDE.md`, авто-сжатием контекста под 6 ГБ VRAM (`compact_messages`), `PYTHONDONTWRITEBYTECODE=1` при запуске тестов и автоматическим циклом самоисправления `Edit → AST/Test → Self-Fix` под контролем `ToolRegistry` и контрольных точек.
- **Блок 8 (Управляемое самообучение и процедурная память `PlaybookStore`)**: в `Mike/mike/study_engine.py` реализованы локальное SQLite-хранилище рецептов и уроков (`PlaybookStore`), управляемое изучение тем/программ из интернета (`study_topic` с явным согласием, SSRF-проверкой и фильтрацией prompt-injection), запись уроков опыта (`record_lesson` / Reflexion) и автоматическое подмешивание релевантных рецептов в контекст диалогов и оркестратора.

## Этап 4 — Закрытие недочётов SWOT (пункты 1–6)
- **Taint-tracking против непрямых Prompt-Injection**: в `Mike/mike/agent_orchestrator.py` и `Mike/mike/study_engine.py` добавлена очистка zero-width/bidi-символов, обёртка `<untrusted_data>` и пометка сессии после чтения внешнего веб-контента (принудительное индивидуальное подтверждение любых последующих мутаций).
- **Двухфазный `Plan-and-Execute`**: `AgentOrchestrator.run_plan_and_execute` разбивает крупные задачи для 9B-модели на 2–6 атомарных шагов с чистым контекстом на каждый шаг.
- **Гибридный UIA-fallback**: при пустом/недоступном UIA оркестратор автоматически подбирает горячие клавиши из `PlaybookStore`, проверяет Vision и рекомендует `ControlHandoff`.
- **`ResourceGuard` (`Mike/mike/performance.py`)**: кроссплатформенный мониторинг RAM (Win32 `GlobalMemoryStatusEx` / `/proc/meminfo`), автоочистка кэшей и динамическое сжатие контекста при нехватке памяти (< 2.5 ГБ RAM) без автопереключения модели.
- **Самодиагностика `mike_doctor` (`workspace_bridge.run_diagnostics` / `ui.Api.ws_diagnostics`)**: быстрая проверка Ollama, RAM/VRAM, Chrome/CDP, Windows UIA, Piper TTS и SQLite-хранилищ с подсказками.
- **Поэтапная разгрузка `mike.py`**: самодостаточные утилиты (`strip_markdown_fences`, `app_match`, `open_app_target`, `save_lecture_docx`, `resolve_ollama_model`) вынесены в `Mike/mike/mike_helpers.py` с сохранением 100% обратной совместимости.

## Master Spec v4.0 — Этап 0 + Этап 1 Foundation (2026-12-10, ветка `mikee-unification-work`)

- **Этап 0 (аудит и прослеживаемость)**: создан единый реестр требований и базовая модель угроз `docs/MIkee-requirements.md` (`CORE-001`, `PERM-001`, `AGENT-001`, `TASK-001`, `AI-001`, `CTX-001`, `COMP-001`, `LEARN-001`, `SKILL-001`, `SEC-001`, `NET-001`, `EVAL-001`, `VOICE-001`, `UPDATE-001`) со строгими статусами v4.0.
- **Этап 1 (`Mike/mike/execution_runtime.py` + `Mike/mike/agent_orchestrator.py`)**: реализован единый `ExecutionContext` (с проверкой границ каталогов, отменой, дедлайном, taint-метками и безопасным `.delegate()` с сужением полномочий, запретом эскалации прав и лимитом глубины), версионируемый протокол `AgentMessage`/`AgentEvent` (`schema_version="1.0"`) и `ToolRuntime` строго поверх существующего `tool_registry.PERMISSIONS` (без второго Permission Manager).
- **Этап 1/2 (`Mike/mike/activity.py`)**: добавлена атомарная защита терминальных состояний (`completed`/`cancelled`/`failed` нельзя откатить обратно в `running`) и SQLite-журнал идемпотентности побочных операций (`activity_operations`: `record_operation` / `get_operation`).
- **Фактические проверки (Linux Python 3.11)**: `PYTHONDONTWRITEBYTECODE=1 python3 tests/run_checks.py` — синтаксис OK, `ruff check --select F` OK, **713 тестов обнаружено, 0 падений, 68 помечены «нужен Windows»** (645 тестов реально выполнены и пройдены в Linux). Windows CI, живой Ollama/RTX 4050, UIA и микрофон/аудио **не выполнялись** в этом окружении (`Ready for Local Verification`).
- **Следующий шаг (Итерация 2)**: подключить `ToolRuntime` + `ExecutionContext` в исполнительный цикл `AgentOrchestrator._execute_tool()` и `multi_agent.py`, а также реализовать локальный benchmark-инструмент для RTX 4050 (`EVAL-001`).

## Master Spec v4.0 — Итерация 2: ToolRuntime в оркестраторе/субагентах + локальный benchmark (2026-12-10)

- **Интеграция `ToolRuntime` (`Mike/mike/agent_orchestrator.py`)**: все вызовы инструментов в `AgentOrchestrator.run()` переведены на `execute_tool_with_runtime(exec_ctx, ...)` поверх `execution_runtime.RUNTIME.execute()` и `tool_registry.PERMISSIONS`, с пробросом `tainted`, отмены и фиксацией идемпотентности мутирующих операций в `ActivityCenter.record_operation()`.
- **Делегирование субагентов (`Mike/mike/multi_agent.py`)**: `MultiAgentCoordinator.run_task()` создаёт суженные дочерние `ExecutionContext` через `root_ctx.delegate()` (не-coder роли ограничены уровнем `A`, отмена родителя останавливает дочерние шаги, события `TaskStarted`/`TaskCompleted` пишутся в `RUNTIME`).
- **Локальный benchmark (`Mike/mike/local_benchmark.py`, `workspace_bridge.py`, `ui.py`)**: добавлены `probe_hardware()` (CPU/RAM/GPU/VRAM через `nvidia-smi` с `CREATE_NO_WINDOW`), `recommend_context_profile()`, `benchmark_ollama_model()` (TTFT, tok/s, VRAM, строгий запрет автоскачивания отсутствующих моделей, поддержка отмены) и `ws_run_local_benchmark`.
- **Фактические проверки (Linux Python 3.11)**: `PYTHONDONTWRITEBYTECODE=1 python3 tests/run_checks.py` — синтаксис OK, `ruff check --select F` OK, **717 тестов обнаружено, 0 падений, 68 помечены «нужен Windows»** (649 выполнены локально). Реальный замер RTX 4050 и Windows CI ожидают проверки на Windows (`Ready for Local Verification`).
- **Следующий шаг (Итерация 3)**: централизованный `Network/Egress Manager` (`NET-001`, классификация Public/Internal/User Data/Confidential/Secrets) и структурированный тренажёр практического самообучения VS Code (`LEARN-001` — план, упражнения, объективная проверка результатов и версионируемый экспорт `SKILL.md`).

## Master Spec v4.0 — Итерация 3: Network/Egress Manager и LearningEngine VS Code (2026-12-10)

- **Централизованный `Network/Egress Manager` (`Mike/mike/egress_manager.py`, `web_tools.py`, `study_engine.py`)**: реализована политика исходящего трафика по классам данных (`Public`, `Internal`, `User Data`, `Confidential`, `Secrets`) и категориям (`public_search`, `docs_fetch`, `dependency_download`, `plugin_network`, `mcp_remote`, `external_upload`, `cloud_ai`). Безусловно блокируются облачные LLM-хосты, секреты в URL/payload, SSRF и неавторизованная отправка пользовательских данных; ведётся метаданный журнал аудита без секретов.
- **Практический движок самообучения (`Mike/mike/learning_engine.py`, `workspace_bridge.py`, `ui.py`)**: реализованы `LearningEngine`, 5-шаговый воспроизводимый курс `build_vscode_curriculum()` (инициализация папки, создание Python-проекта с проверкой AST, правка, запуск `unittest`, симуляция бага и восстановление) с независимой объективной верификацией каждого шага через `ExecutionContext`/`ToolRuntime`, статусами `Verified` → `Repeatedly Verified`, версионируемым экспортом в структуру Agent Skills (`SKILL.md`, `references/`, `tests/`, `versions/`) и откатом `rollback_skill_version()`.
- **Фактические проверки (Linux Python 3.11)**: `PYTHONDONTWRITEBYTECODE=1 python3 tests/run_checks.py` — синтаксис OK, `ruff check --select F` OK, **720 тестов обнаружено, 0 падений, 68 помечены «нужен Windows»** (652 выполнены локально). Интерактивные UIA-клики внутри окна VS Code и Windows CI ожидают проверки на Windows (`Ready for Local Verification`).
- **Следующий шаг (Итерация 4)**: безопасный контур `Self-Improvement` (`Mike/mike/self_improvement.py` — исследование дефекта, изолированная рабочая копия через `git_worktree`, автопрогон `run_checks.py`, отчёт о регрессиях, явное подтверждение пользователя и откат без права менять систему безопасности) + диагностика изоляции Windows (Job Objects / AppContainer / Windows Sandbox probe).

## Master Spec v4.0 — Итерация 4: Self-Improvement (E2E-07) и диагностика OS-изоляции (2026-12-10)

- **Безопасный контур `Self-Improvement` (`Mike/mike/self_improvement.py`)**: реализован полный цикл `create_proposal` → `prepare_isolated_copy` (`git worktree add --detach`) → `apply_patch_in_copy` → `verify_proposal` (`PYTHONDONTWRITEBYTECODE=1`) → `apply_proposal(explicit_consent=True)` (с резервной копией и манифестом) → `rollback_proposal` → `cleanup_isolated_copy`. Защищённые файлы безопасности (`tool_registry.py`, `execution_runtime.py`, `egress_manager.py`, `secret_store.py`, `sensitive_text.py`, `integration_policy.py`, `.mike-ai/RULES.md`, `AGENTS.md`) заблокированы от автономного изменения.
- **Диагностика OS-изоляции (`Mike/mike/sandbox_probe.py`, `workspace_bridge.py`, `ui.py`)**: `probe_isolation_capabilities()` проверяет реальную доступность `WindowsSandbox.exe`, `CreateJobObjectW`, `CreateRestrictedToken`, `CreateAppContainerProfile` (Windows) и `unshare` (Linux), прямо фиксируя `subprocess_is_sandbox=False`. `evaluate_untrusted_code_execution()` работает fail-closed и отклоняет запуск недоверенного кода без активной сильной OS-песочницы. Подключено в `run_diagnostics` и `ws_probe_isolation`.
- **Фактические проверки (Linux Python 3.11)**: `PYTHONDONTWRITEBYTECODE=1 python3 tests/run_checks.py` — синтаксис OK, `ruff check --select F` OK, **723 тестов обнаружено, 0 падений, 68 помечены «нужен Windows»** (655 выполнены локально, включая реальный `git worktree` + `unittest` + откат). Проверка Windows Sandbox / AppContainer / Job Objects ожидает запуска на Windows 11 (`Ready for Local Verification`).
- **Следующий шаг (Итерация 5)**: безопасные версионируемые миграции SQLite с автобэкапом и откатом при ошибке (`UPDATE-001`, ЧАСТЬ 18.2) + единый локальный диагностический CLI-отчёт (`Mike/mike/local_doctor.py`), который на Windows 11 одним запуском проверяет Ollama, RTX 4050 VRAM, UIA, голос, изоляцию и все БД.

## Master Spec v4.0 — Итерация 5: Безопасные миграции SQLite и единый local_doctor CLI (2026-12-10)

- **Безопасные миграции SQLite (`Mike/mike/db_migrations.py`, `activity.py`)**: реализованы проверка `PRAGMA user_version` и `PRAGMA integrity_check` до/после миграции, согласованный SQLite `backup_database()`, контролируемый накат версионируемых шагов и автоматический откат `restore_database()` при любой ошибке без потери пользовательских данных. Подключено в `ActivityCenter._ensure_db()`.
- **Единый диагностический CLI (`Mike/mike/local_doctor.py`, `workspace_bridge.py`, `ui.py`)**: автономный запуск `python Mike/mike/local_doctor.py [--json] [--benchmark]` на ПК пользователя собирает реальный снимок CPU/RAM/RTX 4050 VRAM, установленных моделей Ollama, голоса (`tts.status()`), OS-изоляции (`sandbox_probe`) и целостности SQLite БД; также доступно через `ws_run_local_doctor`.
- **Фактические проверки (Linux Python 3.11)**: `PYTHONDONTWRITEBYTECODE=1 python3 tests/run_checks.py` — синтаксис OK, `ruff check --select F` OK, **726 тестов обнаружено, 0 падений, 68 помечены «нужен Windows»** (658 выполнены локально). Живой прогон `local_doctor.py --benchmark` на RTX 4050 и Windows CI ожидают проверки на ПК пользователя (`Ready for Local Verification`).
- **Следующий шаг (Итерация 6)**: углублённый `Model Router` + `Context Manager` (ЧАСТЬ 12.2 и 13.1 — выбор модели с учётом замеров `local_benchmark` и доступной VRAM, разделение бюджетов контекста Chat/Code/Research/Skills/RAG без автоскачивания) и расширение `Evaluation Engine` набору воспроизводимых регрессионных задач (`EVAL-001`).

## Master Spec v4.0 — Итерация 6: Context Manager, Resource-Aware Router и Evaluation Engine (2026-12-10)

- **`Context Manager` (`Mike/mike/context_manager.py`, `CTX-001`)**: реализованы раздельные бюджеты слоёв (`DEFAULT_LAYER_BUDGETS` для `session`, `memory`, `skills`, `project`, `history`), нормализующая дедупликация блоков (`deduplicate_blocks`), сжатие старой истории с сохранением последних реплик (`compress_history`) и `build_context_bundle()` с автоматической очисткой секретов через `sensitive_text` + `egress_manager`.
- **Resource-Aware `Model Router` (`Mike/mike/router.py`, `AI-001`)**: добавлена `route_with_resources()`, которая учитывает свободную VRAM (при `< 2200` МБ снижает `deep`/`default` до `fast` без ручного режима и ограничивает `num_ctx <= 4096`), замеры `benchmark_hint` (`tokens_per_sec < 6.0`) и фактически установленные модели Ollama без автоскачивания.
- **Объективный `Evaluation Engine` (`Mike/mike/evaluation_engine.py`, `workspace_bridge.py`, `ui.py`, `EVAL-001`)**: реализованы `EvalCase`, `evaluate_python_code_output()` (через AST + `unittest`), стандартный регрессионный набор `build_standard_eval_suite()` (JSON, factorial `unittest`, защита от `<untrusted_data>` prompt-injection, качество русского ответа, запрет эскалации `ToolRuntime` A→B) и `EvaluationEngine.run_suite()` (`ws_run_evaluation_suite`) без LLM-самооценки.
- **Фактические проверки (Linux Python 3.11)**: `PYTHONDONTWRITEBYTECODE=1 python3 tests/run_checks.py` — синтаксис OK, `ruff check --select F` OK, **729 тестов обнаружено, 0 падений, 68 помечены «нужен Windows»** (661 выполнен локально). Живой прогон маршрутизации и оценки на реальной Ollama / RTX 4050 ожидает ПК пользователя (`Ready for Local Verification`).
- **Следующий шаг (Итерация 7)**: унификация **Browser Agent** (`Mike/mike/chrome_control.py` CDP) и **Voice Mode** (`Mike/mike/voice.py` / `mike.py`) под единым `ToolRuntime` + `ExecutionContext` + `EgressManager`, а также проверка свежести и противоречий источников в `Research Engine` (`web_tools.py`).

## Master Spec v4.0 — Итерация 7: Унификация Browser Agent, Voice Mode и Research Engine (2026-12-10)

- **Browser Agent (`Mike/mike/chrome_control.py`, `workspace_bridge.py`, `ui.py`)**: подключён `EgressManager` в `_validate_target_url()` (блокировка облачных ИИ-хостов, секретов в URL и SSRF), добавлена fail-closed защита `fill_form_field()` от ввода паролей/2FA/CVV/секретов с рекомендацией `Control Handoff`, санитизация текста в `extract_page_text()`, а также единый шлюз `browser_tool_descriptor()` / `execute_browser_action()` (`ws_browser_action`) поверх `ToolRuntime` и `ExecutionContext` с автоматической taint-пометкой после чтения веб-страниц.
- **Voice Mode (`Mike/mike/execution_runtime.py`, `Mike/mike/mike.py`)**: добавлены кроссплатформенные `create_voice_execution_context()`, `voice_tool_descriptor()` и `execute_voice_action()` поверх `ToolRuntime` + `tool_registry.PERMISSIONS` (строгое разделение `read`/`write`, запрет автоодобрения чувствительных операций, соблюдение уровней A–D, taint и отмены); подключено в `mike.py`.
- **Research Engine (`Mike/mike/web_tools.py`, `workspace_bridge.py`, `ui.py`)**: добавлены `sanitize_untrusted_web_text()` и `assess_research_sources()` (`ws_assess_research_sources`) — проверка валидности URL и egress-политики, классификация свежести (`fresh`/`aging`/`stale`/`undated`), подсчёт уникальных доменов и автоматическое выявление противоречий (`polarity_conflict` и `numeric_conflict`) с обязательным флагом `requires_taint=True`.
- **Фактические проверки (Linux Python 3.11)**: `PYTHONDONTWRITEBYTECODE=1 python3 tests/run_checks.py` — синтаксис OK, `ruff check --select F` OK, **735 тестов обнаружено, 0 падений, 68 помечены «нужен Windows»** (667 выполнены локально, включая все 6 новых кроссплатформенных тестов `test_v28_browser_voice_research.py`). Живой Chrome CDP, Windows UIA и микрофон/динамики ожидают проверки на ПК пользователя (`Ready for Local Verification`).
- **Следующий шаг (Итерация 8)**: усиление **Coding Agent** (`Mike/mike/agent_orchestrator.py` + `Mike/mike/local_code.py` — обязательный diff-контроль, автоматический откат сломанной правки при регрессии тестов/AST и привязка к `ContextManager` + `route_with_resources`) и расширение **E2E-сценариев приемки** (E2E-01..E2E-07 в едином кроссплатформенном test suite).

## Master Spec v4.0 — Итерация 8: Транзакционный Coding Agent и сквозная приёмка E2E-01..E2E-07 (2026-12-10)

- **Транзакционный Coding Agent (`Mike/mike/local_code.py`, `Mike/mike/agent_orchestrator.py`)**:
  - В `local_code.py` добавлена `apply_verified_edit()` — безопасная правка внутри проекта (`safe_project_path`, запрет секретов и traversal) с построением unified diff, проверкой Python AST, запуском объективной `verify_command` (`PYTHONDONTWRITEBYTECODE=1`) / `verify_fn` и **автоматическим откатом файла** при любой синтаксической или тестовой регрессии.
  - В `agent_orchestrator.py` добавлены `prepare_coding_session()` (связка `ContextManager` + `MIKE.md` + AST Repo Map + `router.route_with_resources()` + `ExecutionContext`) и `apply_transactional_code_edit()` поверх `ToolRuntime`.
- **Единый сквозной приёмочный пакет E2E-01..E2E-07 (`Mike/tests/test_v29_coding_agent_and_e2e_acceptance.py`)**: 7 реальных кроссплатформенных сквозных тестов без заглушек (планирование/контекст/VRAM-маршрутизация; делегирование/анти-эскалация/идемпотентность SQLite; транзакционный Coding Agent с автооткатом; Research Engine + Browser Agent + Egress + Taint; LearningEngine VS Code + экспорт/откат `SKILL.md`; EvaluationEngine + откат миграций БД + `local_doctor`/`sandbox_probe`; SelfImprovementEngine с реальным `git worktree`, `unittest` и откатом).
- **Фактические проверки (Linux Python 3.11)**: `PYTHONDONTWRITEBYTECODE=1 python3 tests/run_checks.py` — синтаксис OK, `ruff check --select F` OK, **742 теста обнаружено, 0 падений, 68 помечены «нужен Windows»** (674 теста реально выполнены локально). Windows-зависимые проверки (реальный Ollama на RTX 4050, UIA, Chrome CDP, микрофон/TTS) ожидают ПК пользователя (`Ready for Local Verification`).
- **Следующий шаг (Итерация 9)**: подготовить финальный **Windows 11 Local Verification & Packaging Kit** — автоматический скрипт локальной приёмки на ПК пользователя (`Mike/tests/windows_acceptance_runner.py`, проверяющий реальные Ollama/RTX 4050, UIA, голос и генерирующий Markdown-отчёт для перевода статусов в `Windows Verified`/`Hardware Verified`) + ревью инсталлятора `Mike/installer/mike_setup.py` и `Mike/mike_installer.iss` на предмет сохранения пользовательских БД и настроек при обновлении.

## Master Spec v4.0 — Итерация 9: Windows 11 Acceptance Kit и защита данных при обновлении (2026-12-10)

- **Автономный раннер локальной приёмки (`Mike/tests/windows_acceptance_runner.py`)**: одной командой `python Mike/tests/windows_acceptance_runner.py --benchmark --eval --out windows_acceptance_report.md` на ПК пользователя прогоняет `tests/run_checks.py` (включая все 68 Windows-тестов), `local_doctor` с замером RTX 4050 и `EvaluationEngine`, вычисляет строгий вердикт (`Integration Tested` / `Windows Verified` / `Hardware Verified`) без подделки статусов и сохраняет Markdown + JSON отчёт.
- **Защита пользовательских данных в инсталляторе (`Mike/installer/mike_setup.py`, `Mike/installer/mike_installer.iss`)**:
  - В `mike_setup.py` добавлена функция `backup_user_data()` и CLI-флаг `--backup`, выполняющие согласованный SQLite-бэкап (`db_migrations.backup_database` + `check_integrity`) для `mike_activity.db`, `mike_workspace.db`, `playbooks.db`, `knowledge.db` и копирование пользовательских конфигов с `manifest.json` (без дублирования `*.secret`).
  - В `mike_installer.iss` добавлены `Excludes: "*.db,*.db-wal,*.db-shm,settings.json,memory.json,notes.md,history.json,*.secret"` и `CloseApplications=yes` / `RestartApplications=no` для безопасного обновления без затирания пользовательских данных.
- **Фактические проверки (Linux Python 3.11)**: `PYTHONDONTWRITEBYTECODE=1 python3 tests/run_checks.py` — синтаксис OK, `ruff check --select F` OK, **746 тестов обнаружено, 0 падений, 68 помечены «нужен Windows»** (678 тестов реально выполнены локально, включая 4 новых теста `test_v30_acceptance_runner_and_updater.py`).
- **Следующий шаг**: выполнить финальный живой прогон на твоём ПК с Windows 11 + RTX 4050 через `python Mike/tests/windows_acceptance_runner.py --benchmark` и прислать сгенерированный `windows_acceptance_report.md` (после чего переведём подтверждённые требования в `Windows Verified` / `Hardware Verified` и при необходимости точечно докрутим найденные на реальном железе нюансы).

## Master Spec v4.0 — Итерация 10: Единый аудит безопасности/телеметрии и строгий валидатор приёмки (2026-12-10)

- **Единый агрегатор аудита и телеметрии (`Mike/mike/telemetry_audit.py`, `SEC-001`)**: реализованы `collect_audit_snapshot()`, `render_audit_markdown()` и `export_audit_snapshot()` — собирают события `execution_runtime.RUNTIME`, аудит `tool_registry.PERMISSIONS`, журнал исходящего трафика `egress_manager.EGRESS` и статусы задач `ActivityCenter` с рекурсивным редактированием секретов (`sensitive_text.redact_sensitive_lines` + `_SECRET_INLINE_RE` + `egress_manager.contains_secret_pattern`) и экспортом в JSON/Markdown.
- **Fail-closed валидатор и автообновление матрицы приёмки (`Mike/tests/apply_acceptance_report.py`, `UPDATE-001`)**: реализованы `validate_acceptance_report()`, `apply_updates_to_requirements_text()` и `apply_report_file()` — строго отклоняют отчёты не с `win32`, а также отчёты с упавшими или пропущенными Windows-тестами, и автоматически переводят подтверждённые требования (`COMP-001`, `VOICE-001`, `UPDATE-001` → `Windows Verified`; `AI-001`, `EVAL-001` → `Hardware Verified` при успешном GPU + Ollama + benchmark) в `docs/MIkee-requirements.md`.
- **Подключение в мост UI (`Mike/mike/workspace_bridge.py`, `Mike/mike/ui.py`)**: добавлены методы `export_audit_snapshot` / `ws_export_audit_snapshot` и `route_with_resources` / `ws_route_with_resources`.
- **Фактические проверки (Linux Python 3.11)**: `PYTHONDONTWRITEBYTECODE=1 python3 tests/run_checks.py` — синтаксис OK, `ruff check --select F` OK, **749 тестов обнаружено, 0 падений, 68 помечены «нужен Windows»** (681 тест реально выполнен локально, включая 3 новых теста `test_v31_audit_telemetry_and_acceptance_apply.py`).
- **Следующий шаг**: выполнить финальный живой прогон на ПК с Windows 11 + RTX 4050 (`python Mike/tests/windows_acceptance_runner.py --benchmark` → `python Mike/tests/apply_acceptance_report.py windows_acceptance_report.json`) для закрытия статусов `Windows Verified` / `Hardware Verified`, либо перейти к Итерации 11 (UI-панели в `ui.html` для `ws_run_local_doctor`, `ws_export_audit_snapshot`, `ws_run_evaluation_suite` и `ws_route_with_resources`).

## Master Spec v4.0 — Итерация 11: UI-панель диагностики, аудита, оценки качества и маршрутизатора (2026-12-10)

- **Живая панель «Диагностика и аудит» (`Mike/mike/ui.html`)**:
  - В навигацию настроек добавлена категория `data-ssec="diagnostics"` («Диагностика и аудит») и кнопка быстрого перехода из `view-activity` (`openDiagnosticsPanel()`), интегрированная с `filterSettingsView()`.
  - Подключены все 4 интерактивных блока поверх уже готовых эндпоинтов `ui.Api` / `workspace_bridge`:
    1. **Local Doctor и OS-изоляция** (`ws_run_local_doctor(false/true)`, `ws_probe_isolation`) — вывод CPU/RAM/GPU/VRAM, Ollama, целостности SQLite БД и честных флагов OS-изоляции (`subprocess_is_sandbox=false`).
    2. **Единый аудит безопасности и телеметрии** (`ws_export_audit_snapshot`) — выбор лимита записей, сбор сводки (`ToolRuntime`, `PERMISSIONS`, `Egress`, `ActivityCenter`), экранированное превью и экспорт в `.md`/`.json`.
    3. **Независимая оценка качества и замер моделей** (`ws_run_evaluation_suite`, `ws_run_local_benchmark`) — запуск объективного Evaluation Suite на установленной модели Ollama (без автоскачивания) и локального замера TTFT / tok/s.
    4. **Проверка маршрутизации по ресурсам** (`ws_route_with_resources`) — проверка выбранного профиля (`level`), модели, `num_ctx`, причины и предупреждений при заданной свободной VRAM.
- **Контрактные и интеграционные тесты (`Mike/tests/test_v32_ui_diagnostics_and_audit_panel.py`)**: 3 новых кроссплатформенных теста, проверяющих разметку/обработчики `ui.html`, AST-соответствие всех JS-вызовов методам `ui.Api` и реальную форму ответов `workspace_bridge`.
- **Фактические проверки (Linux Python 3.11)**: `PYTHONDONTWRITEBYTECODE=1 python3 tests/run_checks.py` — синтаксис OK, `ruff check --select F` OK, **752 теста обнаружено, 0 падений, 68 помечены «нужен Windows»** (684 теста реально выполнены локально). Рендеринг в реальном pywebview-окне Windows 11 и живые замеры RTX 4050 ожидают ПК пользователя (`Ready for Local Verification`).
- **Следующий шаг**: живой прогон локальной приёмки на Windows 11 + RTX 4050 (`python Mike/tests/windows_acceptance_runner.py --benchmark --eval` → `python Mike/tests/apply_acceptance_report.py windows_acceptance_report.json`) для закрытия статусов `Windows Verified` / `Hardware Verified`, либо Итерация 12 (UI-панель самообучения `LearningEngine` и `SelfImprovementEngine` в `ui.html`).

## Master Spec v4.0 — Итерация 12: UI-панель управляемого самообучения и безопасного самоулучшения (2026-12-10)

- **Fail-closed мост для `LearningEngine` и `SelfImprovementEngine` (`Mike/mike/workspace_bridge.py`, `Mike/mike/ui.py`)**:
  - Добавлены `rollback_learning_skill` / `ws_rollback_learning_skill` (откат версии `SKILL.md` строго с `explicit_consent=True`).
  - Добавлены `list_self_improvement_proposals` / `ws_list_self_improvement_proposals`, `create_self_improvement_proposal` / `ws_create_self_improvement_proposal` (защищённые файлы безопасности отклоняются fail-closed через `is_protected_path`), `apply_self_improvement_proposal` / `ws_apply_self_improvement_proposal` и `rollback_self_improvement_proposal` / `ws_rollback_self_improvement_proposal` (применение и откат требуют `explicit_consent=True`, состояние хранится в `paths.DATA_DIR/self_improvement`).
- **Живые карточки в `view-study` (`Mike/mike/ui.html`)**:
  - Карточка `learningEngineCard` — запуск практического курса VS Code/Python (`ws_run_vscode_practice`), экспорт версионированного `SKILL.md`, выбор числа повторов, чекбокс явного согласия `learningConsentCheck` и откат версии `SKILL.md` (`ws_rollback_learning_skill`).
  - Карточка `selfImproveCard` — создание предложений (`ws_create_self_improvement_proposal`), загрузка списка (`ws_list_self_improvement_proposals`), чекбокс явного согласия `siApplyConsentCheck` и кнопки применения/отката (`ws_apply_self_improvement_proposal` / `ws_rollback_self_improvement_proposal`).
- **Контрактные и интеграционные тесты (`Mike/tests/test_v33_ui_learning_and_self_improvement.py`)**: 3 кроссплатформенных теста (UI-разметка + AST-контракт `ui.Api`, полный цикл практики + экспорт/откат `SKILL.md` с проверкой согласия, блокировка защищённых файлов безопасности и fail-closed согласие в `SelfImprovementEngine`).
- **Фактические проверки (Linux Python 3.11)**: `PYTHONDONTWRITEBYTECODE=1 python3 tests/run_checks.py` — синтаксис OK, `ruff check --select F` OK, **755 тестов обнаружено, 0 падений, 68 помечены «нужен Windows»** (687 тестов реально выполнены локально).
- **Следующий шаг**: живой прогон локальной приёмки на Windows 11 + RTX 4050 (`python Mike/tests/windows_acceptance_runner.py --benchmark --eval` → `python Mike/tests/apply_acceptance_report.py windows_acceptance_report.json`) для закрытия статусов `Windows Verified` / `Hardware Verified`, либо Итерация 13 (подключение UI-панели проверки источников `ws_assess_research_sources` и Browser Agent `ws_browser_action` с контролем Egress и Control Handoff).

## Master Spec v4.0 — Итерация 13: UI-панели Research Engine и Browser Agent (2026-12-10)

- **Живые панели в `view-cowork` (`Mike/mike/ui.html`)**:
  - **`researchSourcesCard`** — ввод JSON-списка источников (с кнопкой быстрого примера `fillResearchSourcesExample()`), год отсчёта и запуск `ws_assess_research_sources(sources, refYear)` с отображением сводки `summary_ru`, обязательного флага `requires_taint`, доменов, валидности URL/Egress, свежести и выявленных противоречий.
  - **`browserAgentCard`** — выбор действия Chrome CDP (`list_tabs`, `extract_page_text`, `new_tab`, `navigate_tab`, `fill_form_field`, `click_element`, `activate_tab`, `close_tab`), параметры (`tab_id`, `url`, `selector`, `value`), чекбокс явного согласия `browserConsentCheck`, вызов `ws_browser_action(action, params, consent)` и выделенный баннер **Control Handoff** при `handoff_recommended=true` (блокировка ввода паролей/2FA/CVV).
- **Контрактные и интеграционные тесты (`Mike/tests/test_v34_ui_research_and_browser_panel.py`)**: 3 кроссплатформенных теста (разметка + AST-контракт `ui.Api`, проверка свежести/доменов/`requires_taint` через `assess_research_sources`, блокировка пароля с `handoff_recommended=True` и блокировка облачного ИИ-хоста `api.openai.com` через `run_browser_action`).
- **Фактические проверки (Linux Python 3.11)**: `PYTHONDONTWRITEBYTECODE=1 python3 tests/run_checks.py` — синтаксис OK, `ruff check --select F` OK, **758 тестов обнаружено, 0 падений, 68 помечены «нужен Windows»** (690 тестов реально выполнены локально).
- **Следующий шаг**: живой прогон локальной приёмки на Windows 11 + RTX 4050 (`python Mike/tests/windows_acceptance_runner.py --benchmark --eval` → `python Mike/tests/apply_acceptance_report.py windows_acceptance_report.json`) для перевода требований в `Windows Verified` / `Hardware Verified`, либо финальная **Итерация 14 (Release Hygiene & Documentation Polish)** — проверка чистоты репозитория, обновление `Mike/README.md` под все новые возможности `v22–v34` и единый интерактивный чеклист запуска на Windows 11.

## Master Spec v4.0 — Итерация 14: Release Hygiene, 100% Local AI Guardrail и актуализация документации (2026-12-10)

- **Защита репозитория от утечки локальных данных (`.gitignore`)**: добавлены правила для `*.db`, `*.db-wal`, `*.db-shm`, `*.db.bak*`, `*.secret`, `windows_acceptance_report.md`, `windows_acceptance_report.json`, `__pycache__/` и `*.py[cod]`.
- **Актуализация `Mike/README.md`**: добавлена секция «Архитектура автономности, аудит и локальная приёмка (v22–v35)» с описанием всех подсистем, трёх новых UI-панелей и точных PowerShell-команд для бэкапа, диагностики `local_doctor.py`, приёмки `windows_acceptance_runner.py` и автообновления матрицы `apply_acceptance_report.py`.
- **Регрессионные тесты гигиены и CLI (`Mike/tests/test_v35_release_hygiene_and_cli_entrypoints.py`)**:
  - Проверка правил `.gitignore`.
  - Автоматический AST-сканер всех модулей `Mike/mike/*.py` на отсутствие импортов облачных LLM SDK (`openai`, `anthropic`, `cohere`, `groq`, `mistralai`, `google.generativeai`, `google.genai`).
  - Живая проверка запуска `--help` в subprocess для всех 4 CLI-точек входа (`local_doctor.py`, `mike_setup.py`, `windows_acceptance_runner.py`, `apply_acceptance_report.py`).
- **Фактические проверки (Linux Python 3.11)**: `PYTHONDONTWRITEBYTECODE=1 python3 tests/run_checks.py` — синтаксис OK, `ruff check --select F` OK, **761 тест обнаружен, 0 падений, 68 помечены «нужен Windows»** (693 теста реально выполнены локально).
- **Итог кроссплатформенного цикла (`v22–v35`)**: весь программный, тестовый и UI-контур реализован и подтверждён как `Integration Tested`. Единственный оставшийся рубеж до `Windows Verified` / `Hardware Verified` — живой прогон на ПК пользователя (Windows 11 + RTX 4050).

## Master Spec v4.0 — Итерация 15: One-Click Windows 11 Верификатор и статус приёмки в UI (2026-12-10)

- **One-click PowerShell-скрипт локальной приёмки (`Mike/installer/verify_windows.ps1`)**: одной командой `.\Mike\installer
erify_windows.ps1` на Windows 11 проверяет ветку `mikee-unification-work`, делает бэкап БД/настроек (`mike_setup.py --backup`), запускает `windows_acceptance_runner.py --benchmark --eval` и применяет fail-closed валидатор `apply_acceptance_report.py` без автоскачивания моделей Ollama.
- **Статус приёмки в UI и мосте (`Mike/mike/workspace_bridge.py`, `Mike/mike/ui.py`, `Mike/mike/ui.html`)**:
  - Добавлены `get_acceptance_status` / `ws_acceptance_status` — читают сводку матрицы `docs/MIkee-requirements.md` и (при наличии `windows_acceptance_report.json`) прогоняют read-only fail-closed валидацию через `apply_acceptance_report.validate_acceptance_report()`.
  - В раздел **Настройки → Диагностика и аудит** добавлен 5-й блок «Статус локальной приёмки (Windows 11 / RTX 4050)» (`acceptanceStatusOutput`, `runAcceptanceStatusUi()`).
- **Кроссплатформенные тесты (`Mike/tests/test_v36_windows_verifier_and_acceptance_status.py`)**: 3 новых теста (проверка пайплайна и отсутствия `ollama pull` в `verify_windows.ps1`, fail-closed отклонение Linux-отчёта и принятие валидного Windows/RTX-отчёта в `get_acceptance_status`, AST-контракт `ws_acceptance_status`).
- **Фактические проверки (Linux Python 3.11)**: `PYTHONDONTWRITEBYTECODE=1 python3 tests/run_checks.py` — синтаксис OK, `ruff check --select F` OK, **764 теста обнаружено, 0 падений, 68 помечены «нужен Windows»** (696 тестов реально выполнены локально).

## Master Spec v4.0 — Windows 11 + RTX 4050 Live Verification Checkpoint (`v37`, 2026-12-10)

- **Фактический живой прогон на ПК пользователя (`win32`, `2026-12-10T11:39:57Z`)**:
  - Оборудование: **16 ядер CPU, 15.8 ГБ RAM, NVIDIA GeForce RTX 4050 Laptop GPU (6141 МБ VRAM)**, `Ollama` доступен (`True`, 3 локальные модели: `qwen3.5:9b-q4_K_M`, `qwen3.5:4b`, `qwen3.5:4b-q4km`).
  - Автобэкап `mike_setup.py --backup`: `ok: true`, `errors: []` (`mike_activity.db`, `mike_workspace.db`, `settings.json`, `history.json`).
  - Полный набор автотестов `tests/run_checks.py` на Windows 11: **791 / 791 реально выполнено, 0 падений, 0 пропущено (`exit code: 0`)**.
  - Fail-closed валидатор `apply_acceptance_report.py`: `ok: true`, `hardware_verified: true`.
- **Обновлённые статусы в `docs/MIkee-requirements.md`**:
  - `AI-001`, `EVAL-001` → **`Hardware Verified`**
  - `COMP-001`, `VOICE-001`, `UPDATE-001` → **`Windows Verified`**
- **Открытое наблюдение**: `EvaluationEngine` на локальной модели показал `75.0%` (3/4 или 4/5 кейсов); при необходимости можно разобрать конкретный кейс из `windows_acceptance_report.json` и довести оценку до `100%`.
## AI RUNTIME / MEMORY / TASK MANAGER — shutdown restoration regression coverage (2026-12-10)

- Fresh audit: TaskRegistry remains the single in-memory worker registry in Mike/mike/background_tasks.py. The current roadmap also records the separate SQLite-backed activity tracker and recover_after_restart in Mike/mike/activity.py; this pass does not introduce another manager or claim that TaskRegistry itself persists tasks across process restarts.
- Selected one narrow gap in the existing wait_or_restore(wait, restore) lifecycle helper: its two critical rollback paths (shutdown timeout/false result and shutdown exception) had no focused regression tests in Mike/tests/test_background_tasks.py.
- Added two tests: a false shutdown result invokes restore exactly once and returns false; an exception invokes restore exactly once and is re-raised unchanged. No production code, task-state schema, storage format, ToolRegistry or PermissionManager contract changed.
- Test commit: 3ab35fbdb29460af2713c24e03174affc6af2313 — https://github.com/ChillKailh/Mikee/commit/3ab35fbdb29460af2713c24e03174affc6af2313. Changed file: Mike/tests/test_background_tasks.py only.
- Validation: source was re-fetched and reviewed; local test execution was not available in the GitHub connector environment. CI for this exact commit has not yet been confirmed; do not treat the tests as executed until matching Windows and Linux jobs complete.
- Residual risk: these tests cover service restoration around shutdown failure, not durable task recovery, scheduler persistence, process-crash recovery, or concurrent activity-store transitions. Those belong to the existing activity.py tracker and require separate integration review.
- Next priority: inspect activity.py recovery semantics and its SQLite tests together, especially whether interrupted/running tasks are classified safely and whether repeated recovery is idempotent. Do not duplicate ActivityTracker or change persisted statuses without a migration/contract review.
- main remains unchanged; no merge or PR was created. All changes remain on mikee-unification-work.


## INTEGRATION / QUALITY — idempotent activity recovery (2026-12-10)

- Fresh audit at HEAD `2004cb0cd54d31468cec6b51839dba8056035a82`: branch comparison against `main` reported 86 commits ahead / 0 behind; recent commits from the 05:00 direction added shutdown restoration tests, and CI for `3ab35fbdb29460af2713c24e03174affc6af2313` completed successfully (run [48456437431](https://github.com/ChillKailh/Mikee/actions/runs/48456437431)). The roadmap explicitly assigned activity recovery idempotency review as the next priority.
- Selected one narrow integration-quality issue in `ActivityCenter.recover_after_restart()`: safe tasks already in `queued` were rewritten on every recovery pass, changing `updated_at` despite no state transition. This could make unchanged queued work appear freshly modified and produce misleading ordering/activity metadata.
- Changed `Mike/mike/activity.py` so safe `running` tasks transition to `queued`, while already queued safe tasks remain untouched; both remain reported in `auto_resumed`. Risky queued tasks still move to `waiting_confirm`.
- Added `test_recovery_keeps_already_queued_safe_task_unchanged` in `Mike/tests/test_activity_hooks_multiagent.py`, pinning `updated_at` and verifying two recovery passes do not rewrite the record.
- Commits: implementation `7942c96ec64eed585587139c7f48e92f72c62c28`; regression test `2ddff479bb8f5cd05da1b3506f757e5c9966b68f`. Both are on `mikee-unification-work`; no main/PR/merge changes.
- Validation at documentation update time: source and test edits were re-fetched for review; local Python tests were unavailable in the GitHub connector environment. CI for the new test commit is pending/not yet confirmed. Do not mark the change validated until the exact commit has successful Windows and Linux jobs.
- Residual scope: this change does not establish durable scheduler recovery, crash-safe execution resumption, or atomicity of concurrent user actions and recovery. Those require separate lifecycle/concurrency tests and contract review.
- Next: inspect recovery under concurrent pause/cancel and verify the exact test commit on Windows/Linux CI; then consider SQLite integration coverage for persisted activity transitions.


## FOUNDATION / ARCHITECTURE — current-head integration and CI triage (2026-12-11)

- Verified branch ref at start of pass: `7736ff36ed37a099ba3b9dbf78646f929ae3a2c2` (merge commit importing the v38 UX/Vision/PTT/lecture bundle). GitHub compare reports `mikee-unification-work` **137 ahead / 0 behind** `main`; merge base remains `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. This is a large branch delta; do not infer that every changed subsystem has passed CI from earlier checkpoints.
- Latest push workflow for this exact HEAD: run [48543001463](https://github.com/ChillKailh/Mikee/actions/runs/48543001463). Linux syntax and Ruff job passed. Windows job failed in the required test suite: **801 tests, 3 failures**; installer build was skipped because the test step failed. Exact failures from Windows job log:
  1. `test_xlsx_create_read_and_edit_with_formulas`: runtime reports `openpyxl` missing. `Mike/mike/requirements.txt` includes openpyxl, but the workflow installs `Mike/mike/requirements.lock`, which does not include it. Confirmed dependency-manifest/lock inconsistency.
  2. `test_worktree_lifecycle_and_diff`: merge of a freshly created temporary worktree is rejected with “Можно сливать только временные ветки mike/wt-*.” The test expects the generated branch to qualify. The exact branch-discovery mismatch is not yet isolated; do not weaken the protected-branch guard.
  3. `test_cli_entrypoints_help_exit_cleanly`: `local_doctor.py --help` exits 1 because argparse writes Russian help text through Windows CP1252 and raises `UnicodeEncodeError`. This is a reproducible CLI encoding defect.
- Architecture correction from fresh source inspection: `Mike/mike/execution_runtime.py` now contains `ExecutionContext`, `AgentMessage`, `ToolRuntime` and global `RUNTIME`, all intended to use `tool_registry.PERMISSIONS`. However, `Mike/mike/agent_orchestrator.py` imports `ToolRegistry` and creates a separate module-level `_REGISTRY = ToolRegistry()`; its mutation authorization path calls `_REGISTRY.evaluate_descriptor()`. This does not change the descriptor decision algorithm, but it splits bounded audit history from the shared `PERMISSIONS` audit log and contradicts the single shared registry/audit contract. Confirm all call sites and tests before consolidating; preserve any intentionally request-local registry only where explicitly scoped.
- The current ToolRegistry is metadata/policy/audit only; ToolRuntime owns controlled invocation and lifecycle events. Keep those responsibilities separate. Do not introduce another PermissionManager. The earlier assumption that no ExecutionContext exists is obsolete at this HEAD.
- Files inspected at this HEAD: `Mike/mike/tool_registry.py`, `Mike/mike/execution_runtime.py`, `Mike/mike/agent_orchestrator.py`, `Mike/mike/mcp_connectors.py`, `Mike/mike/plugin_runner.py`, `Mike/mike/skills.py`, `Mike/mike/activity.py`, `Mike/mike/requirements.txt`, `Mike/mike/requirements.lock`, `Mike/mike/office_tools.py`, `Mike/mike/git_worktree.py`, `Mike/mike/local_doctor.py`, related regression tests, and `.github/workflows/mike-windows.yml`.
- No production code changed in this Foundation pass: the three Windows failures need separate owner-led fixes and focused tests; the private orchestrator registry needs a call-site/semantics review before replacement. Local test execution is unavailable through the GitHub connector. No claim is made that the current HEAD passes CI.
- Next priorities: (1) 06:00 triage the three exact Windows failures and assign dependency-lock, worktree-test/branch-discovery, and CLI-encoding fixes to their owners; (2) 08:00 review whether `agent_orchestrator._REGISTRY` can safely use `tool_registry.PERMISSIONS`, with a regression asserting permission decisions appear in the shared audit log; (3) verify all fixes on a single exact commit with Linux and Windows jobs, then require installer build success.
- Main remains unchanged; no merge or PR was created. This checkpoint is documentation of verified current-HEAD facts, not a declaration that the release is ready.

 
## AI RUNTIME / MEMORY / TASK MANAGER — risky queued-task recovery idempotency (2026-12-11)

- Fresh audit: branch was at `f89054351b30f6d195d073f3d03d11f509637765`, 138 commits ahead / 0 behind `main`; merge base remains `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The roadmap's prior integration checkpoint already covered idempotency for safe queued tasks; this pass adds the complementary risky-queued path, without changing `ActivityCenter` or persisted status semantics.
- Selected one narrow regression gap in `ActivityCenter.recover_after_restart()`: a risky task already queued must transition to `waiting_confirm` once, preserve context and partial result, and remain untouched on subsequent recovery calls.
- Added `test_recovery_moves_risky_queued_task_to_confirmation_once` in `Mike/tests/test_activity_hooks_multiagent.py`. It verifies the first transition, retained context/result summary, and that a second recovery neither reports nor rewrites the task.
- Test commit: `70aecf9839974ddbea9e2dccb406c76bfdad5eab` — https://github.com/ChillKailh/Mikee/commit/70aecf9839974ddbea9e2dccb406c76bfdad5eab. Only the test file changed; production code and database schema are unchanged.
- Validation: source was re-fetched after the write. Local Python tests were not run in this GitHub connector environment. CI for this exact test commit must be checked before claiming execution or success.
- Current-head CI context: the latest run found in the branch history was run [48543001463](https://github.com/ChillKailh/Mikee/actions/runs/48543001463) for code commit `7736ff36ed37a099ba3b9dbf78646f929ae3a2c2`; Linux syntax/Ruff passed, Windows had 801 tests with 3 failures (locked openpyxl dependency mismatch, worktree branch-guard/test mismatch, and Windows CP1252 help-output failure). It does not validate this new test commit.
- Residual risk: this regression covers sequential repeated recovery in one ActivityCenter/SQLite process. It does not prove cross-process concurrent transactions, crash-safe external side-effect replay, or scheduler rehydration.
- Next: verify this exact test commit on Windows/Linux CI; then inspect cross-instance SQLite concurrency only with deterministic tests and without weakening protected status transitions. Keep the existing ActivityCenter as the sole persisted task-state store.
- `main` unchanged; no merge or PR created.


## FOUNDATION / ARCHITECTURE — shared ToolRegistry audit integration (2026-12-11)

- **Исходная спецификация:** предыдущий FOUNDATION / ARCHITECTURE checkpoint на HEAD `7736ff36ed37a099ba3b9dbf78646f929ae3a2c2` обнаружил, что `Mike/mike/agent_orchestrator.py` создавал отдельный module-level `ToolRegistry()`, хотя `execution_runtime.py` и остальные общие adapters используют `tool_registry.PERMISSIONS`.
- **Проверка перед реализацией:** на HEAD `a0d4eda9d16b82324d13b9e7c1f7aeaaac8434f6` проблема сохранялась; `_REGISTRY` использовался только в fallback-пути `AgentOrchestrator._authorize()`. Явный `approval_fn` и tainted-session отказ оставлены без изменения.
- **Реализация:** `Mike/mike/agent_orchestrator.py` теперь импортирует общий модуль `tool_registry` и записывает fallback-решения через `tool_registry.PERMISSIONS.evaluate_descriptor()`. Удалён отдельный экземпляр реестра. Правило разрешения и пользовательский approval UX не менялись.
- **Регрессия:** `Mike/tests/test_agent_orchestrator.py` добавляет проверку отказа без согласия и разрешения при явном согласии, а также подтверждает, что оба решения попадают в общий audit log с ожидаемыми флагами. Старые тесты остаются без изменений.
- **Коммиты:** реализация `c2fc2b6ec3c66b44ffdff83765065e54fbeb8be0`; тест `8f02c93c3ec1b0e23cf6812ead5e3f40824f36f6`.
- **Статус:** implemented; regression test committed; Linux syntax/Ruff CI для тестового commit — success; Windows unittest job на момент записи ещё выполняется. Полный suite не объявляется пройденным до завершения exact-SHA CI. Локальный запуск тестов через GitHub connector недоступен.
- **Область эффекта:** объединён только аудит решений fallback-авторизации оркестратора. Это не доказывает, что все побочные эффекты всех подсистем уже проходят через единый ToolRuntime, и не устраняет отдельные Windows CI failures, зафиксированные выше.
- **Следующий шаг:** дождаться Windows job для `8f02c93c3ec1b0e23cf6812ead5e3f40824f36f6`; если он успешен, проверить общий permission audit на дополнительных execution paths. Отдельно владельцам профильных задач устранить dependency-lock/openpyxl, worktree branch validation и Windows CLI encoding failures, не ослабляя защитные проверки.


## FOUNDATION / ARCHITECTURE — shared registry CI follow-up (2026-12-12)

- Fresh branch comparison: `mikee-unification-work` is **143 commits ahead / 0 behind** `main`; merge base remains `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. GitHub returned the roadmap blob SHA `28e89a7373444aebbbc91680effa454243ebeca0`. The connector did not expose the branch HEAD SHA or local worktree cleanliness, so neither is asserted here.
- Re-fetched `Mike/mike/agent_orchestrator.py`: the private module-level `_REGISTRY = ToolRegistry()` is gone. Fallback authorization now calls `tool_registry.PERMISSIONS.evaluate_descriptor(...)`. The explicit `approval_fn` and tainted-session refusal paths remain separate and unchanged. This confirms the shared-audit integration recorded below; it does not prove every tool execution path is routed through `ToolRuntime`.
- Reviewed implementation commit `c2fc2b6ec3c66b44ffdff83765065e54fbeb8be0` and regression-test commit `8f02c93c3ec1b0e23cf6812ead5e3f40824f36f6`. The latter's exact push workflow is [run 48722050868](https://github.com/ChillKailh/Mikee/actions/runs/48722050868): Linux syntax/Ruff passed; Windows required checks failed. Windows log reports **803 tests, 3 failures**: missing `openpyxl` from the installed lock environment, worktree lifecycle test rejected by the `mike/wt-*` branch guard, and `local_doctor.py --help` UnicodeEncodeError under CP1252. Installer build was skipped because tests failed. These are the same three known failure classes, not evidence that the shared-registry regression itself failed.
- Workflow source `.github/workflows/mike-windows.yml` installs `Mike/mike/requirements.lock` and runs `tests/run_checks.py`; installer build is downstream of that test step. The workflow triggers on `Mike/**`, `Python/**` and its own workflow file, so a roadmap-only commit does not trigger CI.
- This Foundation pass made no production-code changes. The shared-registry consolidation is already implemented by the other run; repeating it would conflict with completed work. No local test runner is available through the GitHub connector. Exact current branch HEAD and worktree cleanliness were not exposed by the available branch-search/compare responses.
- Next priorities: (1) fix the lockfile dependency and add a lock-vs-runtime dependency consistency check; (2) repair the worktree test/setup or branch identification without relaxing protected-branch checks; (3) force UTF-8 for Windows CLI output and add a subprocess regression under a non-UTF-8 console encoding. Then run the complete workflow on one exact commit and require both jobs plus installer build to succeed.
- `main` unchanged; no merge or PR created. This entry records CI evidence and current architecture only; it does not mark the Windows checkpoint complete.


## AI RUNTIME / MEMORY / TASK MANAGER — serialize concurrent activity recovery (2026-12-12)

- Fresh audit at branch HEAD `627938b43119cf2b88167e9744e328a5e2aec6ca`: comparison reports 144 commits ahead / 0 behind main (merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`). Existing activity recovery tests cover sequential idempotency for safe and risky queued tasks, but not two ActivityCenter instances sharing the same SQLite database.
- Selected one narrow race: two independent ActivityCenter instances could both read a queued task before either writes its recovery transition. Recovery now acquires SQLite's `BEGIN IMMEDIATE` write reservation before reading the snapshot, serializing recovery transactions across connections/processes while retaining the existing statuses and schema.
- Added a concurrent two-instance regression test asserting exactly one recovery call reports the risky task for confirmation and the persisted status ends at `waiting_confirm`.
- Files: `Mike/mike/activity.py`; `Mike/tests/test_activity_hooks_multiagent.py`. No new manager, store, schema, or public status was introduced.
- Validation: source diff reviewed. Local Python tests were not available in the GitHub connector environment. CI has not yet run for this change at the time of this roadmap update; do not treat the regression test as executed until the exact commit's Windows and Linux jobs finish.
- Existing CI context remains important: latest known run for shared-registry changes (run [48722050868](https://github.com/ChillKailh/Mikee/actions/runs/48722050868)) failed required Windows checks with the previously documented dependency-lock, worktree-guard/test, and CP1252 CLI encoding failures. This new change does not address those unrelated failures.
- Residual risk: this serializes recovery transactions but does not make every pause/cancel/update API a compare-and-swap state machine, nor does it guarantee replay safety for external side effects. SQLite lock contention may delay a concurrent writer up to the configured connection timeout.
- Next: add deterministic concurrent transition tests for pause/cancel versus recovery, then review whether task-state transitions should be expressed as conditional SQL updates without changing existing contracts. main remains unchanged; no merge or PR created.

- Follow-up after review: removed a no-op cleanup expression from the concurrency test; final test-file commit is `d693324c31732a0cd107bb6c09ec447f6826f845` (supersedes the intermediate test commit `21843c8f3b9bfe7ec8155725a8cfca9e9b1ef06c` named above). Exact final test commit workflow: [run 48917386283](https://github.com/ChillKailh/Mikee/actions/runs/48917386283); Linux syntax/Ruff passed, Windows required checks were still running at the last observation.


## INTEGRATION / SECURITY / QUALITY — project instruction trust-boundary audit (2026-12-12)

- Проверены актуальные `Mike/mike/agent_orchestrator.py`, `Mike/mike/execution_runtime.py`, `Mike/mike/activity.py`, регрессионные тесты ActivityCenter, корневые правила и этот roadmap в `mikee-unification-work`. Сравнение GitHub `main...mikee-unification-work`: **149 коммитов впереди, 0 позади**, merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. Ветка существует. Точный HEAD SHA и список последних commit refs через доступные GitHub actions в этом проходе независимо получить не удалось; не подменять это числом ahead.
- Проверка ActivityCenter подтвердила, что `recover_after_restart()` использует `BEGIN IMMEDIATE`, а безопасные уже queued задачи не перезаписываются. Существующие тесты покрывают повторное восстановление и конкурентное восстановление через два экземпляра ActivityCenter. Дублирующее исправление 05:00 не выполнялось.
- **Новый интеграционный риск:** `agent_orchestrator.load_project_instructions()` читает файлы проекта `MIKE.md`, `CLAUDE.md` или `.mike/instructions.md`. Результат напрямую добавляется в системные части prompt как «Инструкции проекта» в двух путях построения контекста (вызовы около строк 1160 и 1539 на проверенной версии файла). Поскольку содержимое проекта является внешними/пользовательскими данными и может включать prompt injection, сейчас оно не отделено от доверенных системных инструкций явной границей недоверенного контента. Это подтверждённая граница доверия в сборке prompt; эксплуатация и влияние на конкретный tool call в этом проходе не воспроизводились.
- Код не изменялся: безопасный контракт обработки project instructions должен быть согласован с Foundation и покрыт тестами на враждебные инструкции до изменения системной сборки prompt. Нельзя просто удалить поддержку файлов или менять роль сообщений без проверки совместимости всех режимов orchestrator.
- Workflow `.github/workflows/mike-windows.yml` проверен: Linux job выполняет syntax/Ruff; Windows job устанавливает `Mike/mike/requirements.lock`, запускает `tests/run_checks.py` и сборку установщика. Свежий run для точно установленного текущего HEAD не подтверждён; локальные тесты не запускались. Исторические CI-ссылки из более ранних записей не считаются доказательством для текущего branch tip.
- Сравнение branch/main показывает только счётчики и файлы diff; локальный worktree status недоступен через GitHub Connector. Секреты не запрашивались и не выводились. Main, PR и merge не затрагивались.
- **Следующий приоритет:** Foundation должен утвердить контракт безопасного включения project instructions в контекст модели (явное маркирование как недоверенных данных, исключение управляющих директив/разделение данных и инструкций, тесты на попытки переопределения system policy). После этого 07:00 проверит сквозную сборку prompt и отказ от несанкционированных действий. Не объявлять prompt-injection защиту завершённой до этих тестов.



## ARCHITECTURE IMPLEMENTATION — запрет расширения файловой области при делегировании (2026-12-12)

- **Исходная точка:** `mikee-unification-work`, HEAD перед изменением `2ad8477d2436864a085d99b7db2fed7c0b4a7389`. Сравнение с `main`: 150 коммитов впереди, 0 позади на момент начала; merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. Последняя запись AUDIT / PRIORITIZATION от 2026-12-12 фиксировала отдельный prompt trust-boundary риск; он не изменялся этим узким исправлением.
- **Подтверждённый дефект:** `ExecutionContext.delegate()` проверял запрошенные дочерние каталоги только когда у родителя уже была файловая область. При пустых `allowed_dirs` и `workspace_root` непустой `allowed_dirs` ребёнка принимался без проверки, хотя `parent.is_path_allowed()` возвращает false для такого каталога. Это позволяло дочернему контексту получить файловую область, отсутствующую у родителя.
- **Реализация:** в `Mike/mike/execution_runtime.py` запрос непустых дочерних каталогов теперь отклоняется, если у родителя нет ни `allowed_dirs`, ни `workspace_root`. Каждый запрошенный каталог проверяется через существующий `is_path_allowed()` и при наличии родительской области. Иные контракты делегирования не менялись.
- **Регрессия:** в `Mike/tests/test_v22_execution_runtime_and_fsm.py` добавлен `test_delegation_cannot_grant_directory_without_parent_scope`, который подтверждает отказ для родителя без файловой области и отсутствие разрешения на путь. Существующий тест успешного сужения областей остаётся без изменений.
- **Статусы:** implemented — да; regression test added — да; тесты локально — не запускались (локальный checkout/исполнитель тестов недоступен через GitHub Connector); CI — queued/in progress, не считать проверенным. Workflow run: https://github.com/ChillKailh/Mikee/actions/runs/48938730320. На последней проверке Linux job находился на установке Ruff, Windows job — в очереди.
- **Коммиты:** runtime `297759d79baad885f312d3accd880e54696eba4c`; regression test `f73770d72fa67bba248c2e7895add30001b23bf8`. Оба изменения сделаны только в `mikee-unification-work`; `main` не изменялась. CI должен быть проверен для test commit SHA, а не для последующего документационного коммита.
- **Ограничения:** это исправляет только делегирование файловых областей при отсутствии родительской области. Не доказывает полноту enforcement всех файловых операций или защиту от TOCTOU-гонок. Отдельный prompt-injection trust-boundary риск, зафиксированный аудитом 07:00, остаётся открытым.
- **Следующий приоритет для FOUNDATION / ARCHITECTURE:** согласовать контракт безопасной передачи project instructions как недоверенных данных; отдельно уточнить семантику пустого `allowed_tools` (не трактовать её как запрет/разрешение без проверки всех вызывающих сторон) и аудитировать файловые операции на непосредственную проверку области перед побочным эффектом. Не объединять эти задачи в один патч.

## PLUGINS / SKILLS / MCP — direct MCP execution permission audit (2026-12-13)

- Fresh audit: branch HEAD dcae80af99393c772495961b3b1bda0257e33b6b; compare with main: 153 ahead / 0 behind, merge base 107e243aa67d8b4e4b15030dc6a6b0adcc062d97. Latest commits include the file-scope delegation fix and its roadmap checkpoint. Local worktree state is not exposed by the GitHub connector.
- Confirmed execution-path gap: AgentOrchestrator._dispatch_tool() routes mcp_call_tool to mcp_connectors.call_tool(). However, mcp_call_tool is absent from _MUTATING_TOOLS; _authorize() therefore returns allow immediately, and execute_tool_with_runtime() describes it as an auto-approved read. The direct mcp_connectors.call_tool() helper also invokes the configured MCP server without calling tool_registry.PERMISSIONS.evaluate_descriptor(). This differs from the interactive MCP chat path, which evaluates the shared permission registry and requests confirmation for tools not configured read-only.
- Impact / confidence: source-path audit confirms that orchestrator MCP calls do not receive the same per-tool confirmation gate as interactive MCP calls. No live MCP server was invoked and no exploit was executed. Do not infer that every configured MCP tool is mutating; the direct helper currently lacks trusted per-tool effect metadata, so its safe default requires Foundation agreement.
- Selected action: record the bypass and request Foundation approval for a narrow fail-closed contract: classify direct orchestrator MCP calls as requiring explicit consent (including tainted-session refusal), and enforce the same consent inside the public call_tool() helper so direct callers cannot bypass it. A future read-only exception must be based on validated, user-controlled tool metadata—not model claims or server descriptions. Do not weaken the existing interactive MCP approval path.
- Files reviewed: Mike/mike/agent_orchestrator.py, Mike/mike/mcp_connectors.py, Mike/mike/tool_registry.py, Mike/tests/test_mcp_security.py, Mike/tests/test_plugins_skills_integration.py. Existing plugin execution requires shared-registry authorization and runs in a separate worker with Mike's OS privileges (process separation is not a security sandbox). Skills re-check protected steps and revoke grants when the plan/plugin fingerprint changes.
- Validation: static source-path review only. No code or tests changed; local tests not run. Latest known Windows workflow run 48938730320 failed the required unittest step; Linux syntax/Ruff job passed. The run is for test commit f73770d72fa67bba248c2e7895add30001b23bf8, not current documentation HEAD. Current HEAD has no confirmed CI run.
- Residual risks: direct MCP invocation remains insufficiently gated until the Foundation contract is approved and regression tests cover orchestrator dispatch, direct helper invocation, explicit denial, tainted context, cancellation and timeout. Plugin worker process isolation does not restrict filesystem/network/OS privileges. main unchanged; no merge or PR created.
- Next: Foundation to approve the MCP direct-call permission contract; then implement the narrow guard and regression tests on this branch, followed by exact-commit Windows/Linux CI.



## FOUNDATION / ARCHITECTURE — approve fail-closed direct MCP permission contract (2026-12-13)

- Fresh source review at the current work-branch ref: `Mike/mike/agent_orchestrator.py`, `Mike/mike/mcp_connectors.py`, `Mike/mike/tool_registry.py`, `Mike/mike/execution_runtime.py`, `Mike/tests/test_mcp_security.py`, and `Mike/tests/test_plugins_skills_integration.py`. Branch comparison: **154 commits ahead / 0 behind** `main`; merge base remains `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. Roadmap blob before this entry: `8cef7cc33d88a50d36c66da62b1b5600cda2d57b`. The connector did not expose a trustworthy branch-tip SHA or local worktree cleanliness; do not infer either from the ahead count.
- **Confirmed authorization gap:** orchestrator tool schema exposes `mcp_call_tool`, but it is absent from `_MUTATING_TOOLS`; `AgentOrchestrator._authorize()` therefore allows it through the non-mutating fast path. `_dispatch_tool()` calls the public `mcp_connectors.call_tool()` helper. That helper validates server configuration and enabled state, but it does not evaluate `tool_registry.PERMISSIONS`, request user consent, or receive taint state. By contrast, the interactive MCP path evaluates a descriptor and asks for approval unless the configured tool is read-only. Thus the direct orchestrator/helper path has a weaker gate. No live MCP server was invoked and no exploit was executed.
- **Foundation decision — contract approved, implementation pending:** every direct MCP tool invocation is **write/unknown by default and fail-closed**. It must use a stable `ToolDescriptor(origin="mcp", effect="write", auto_approve=False)` (or stricter effect when independently established) and the shared `tool_registry.PERMISSIONS`. No tool may be auto-approved based on model claims, tool descriptions, server-supplied metadata, or a name heuristic. A read-only exception is permitted only from trusted, locally configured allow-list metadata validated before invocation and represented by an explicit descriptor; absent such metadata, require consent.
- Consent must be explicit, per invocation, attributable to the current user action, and re-evaluated by the shared registry immediately before the side effect. A generic model argument, broad session flag, or prior unrelated approval is not consent. Tainted execution contexts must deny direct MCP calls unless a future separately approved contract defines a safe de-taint/approval flow; do not silently downgrade taint. The public `call_tool()` helper must enforce the same guard itself so callers cannot bypass orchestrator authorization. Keep the existing interactive MCP approval UX and its read-only policy intact.
- **Required implementation/test contract:** (1) include `mcp_call_tool` in the orchestrator's protected authorization path; (2) pass a verifiable per-call consent decision and taint state into the helper; (3) have the helper reject missing consent, tainted context, unknown server/tool and denied registry decisions before connecting/invoking; (4) record allow/deny decisions in the shared audit log without raw arguments or secrets; (5) cover orchestrator dispatch and direct helper calls, missing consent, explicit denial, tainted context, approved invocation, cancellation/timeout, and ensure the interactive read-only/approval tests remain unchanged. Preserve public return-shape compatibility where practical; if the signature changes, keep safe defaults so old callers fail closed rather than becoming implicitly trusted.
- **Related open trust-boundary issue:** project instruction files (`MIKE.md`, `CLAUDE.md`, `.mike/instructions.md`) are inserted into system prompt context. Treat their contents as untrusted project data, not policy-bearing system instructions. Foundation still needs a separate contract for explicit untrusted delimiting and instruction/data separation, followed by adversarial prompt-injection tests. Do not combine this with the MCP permission patch.
- CI context: the latest specifically documented run for the file-scope regression is [run 48938730320](https://github.com/ChillKailh/Mikee/actions/runs/48938730320): Linux syntax/Ruff passed; Windows unittest failed. This run is not evidence for the current branch tip. A push-run lookup for the recorded file-scope commit returned no associated runs. Local tests and local worktree status are unavailable through the GitHub connector. The three older Windows failure classes (lockfile dependency, worktree branch guard/test, CP1252 CLI output) remain unverified as fixed; do not repeat them as current failures without a fresh matching-SHA log.
- No production code or tests changed in this Foundation pass. The narrow contract is now approved for the Plugins/Skills/MCP implementation owner; avoid a second registry/permission manager. `main` unchanged; no merge or PR created.
- Next priorities: (1) implement this fail-closed direct MCP gate with focused regression tests; (2) define the separate project-instructions untrusted-data contract and adversarial tests; (3) obtain a fresh exact-HEAD Windows/Linux workflow result and resolve whichever failures its logs actually show.

## AI RUNTIME / MEMORY / TASK MANAGER — atomic terminal-state guard (2026-12-13)

- Fresh audit at branch HEAD before this task: `6a867c1dadb05162c2bb7134ca6d75b32c08d07e`; comparison with `main`: 155 ahead / 0 behind, merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The latest Foundation change only approved the separate direct-MCP permission contract; no competing ActivityCenter change was present.
- Confirmed race in `ActivityCenter.update_task()`: terminal-state protection used a separate `SELECT status` followed by an unconditional `UPDATE`. A second SQLite connection could commit a terminal transition between those statements, allowing the stale writer to overwrite it.
- Selected one narrow fix: move the terminal-state condition into the same SQL `UPDATE` predicate. Status changes now apply only when the persisted row is non-terminal or the requested status equals its existing terminal status. Metadata-only updates and updates retaining the same terminal status remain supported; schema and public API are unchanged.
- Added regression `test_update_task_cannot_overwrite_a_terminal_state`: stale active-state update after cancellation must preserve terminal status and metadata, while same-terminal result metadata remains writable.
- Files: `Mike/mike/activity.py`; `Mike/tests/test_activity_hooks_multiagent.py`. Implementation commit: `8b3e0651c85354ad99a34064b284700c392928d4`; test commit: `3a64255c57e250c55f12f57fdf5d4bc6cb41c87c`.
- Validation: source and test files re-fetched from GitHub after writes; final guard and test presence verified. Local Python tests were not run (no local runner available through the GitHub connector). No workflow run was returned for the exact test commit at the time of this entry; CI is **not yet verified**. Do not infer success from earlier workflow runs.
- Review: only the terminal-state guard and one regression test changed; no schema, status names, manager, permission path, or saved-data format changed. `main` unchanged; no merge or PR created.
- Residual risk: this protects terminal states from stale status writers, but does not define a full transition graph or resolve all competing non-terminal transitions (pause/resume/recovery). External side-effect replay remains a separate concern.
- Next: add deterministic tests and conditional transitions for pause/resume/recovery races, then run Windows unittest and Linux syntax/Ruff on the exact resulting commit. Current known CI context: run [48938730320](https://github.com/ChillKailh/Mikee/actions/runs/48938730320) had Linux syntax/Ruff successful and Windows unittest failed, but it targeted an earlier commit and is not evidence for this change.

## INTEGRATION / SECURITY / QUALITY — direct MCP contract integration checkpoint (2026-12-13)

- Fresh branch audit: `mikee-unification-work` HEAD is `96780b7efb04ae03d019cd4be0fa537bb12321dd`; comparison with `main` reports **158 commits ahead / 0 behind**, merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The latest commit is the 05:00 task-state follow-up (`Record atomic task terminal-state guard`); preceding implementation/test commits are `8b3e0651c85354ad99a34064b284700c392928d4` and `3a64255c57e250c55f12f57fdf5d4bc6cb41c87c`. GitHub connector does not expose local/uncommitted worktree state.
- Selected one integration verification task: check whether the Foundation-approved fail-closed direct-MCP permission contract has reached both orchestrator dispatch and the public MCP helper. This avoids taking over the 03:00 implementation.
- **Result: contract implementation is not yet present at current HEAD.** `Mike/mike/agent_orchestrator.py` still omits `mcp_call_tool` from `_MUTATING_TOOLS`; `_authorize()` therefore retains the non-mutating fast path, and `_dispatch_tool()` calls `mcp_connectors.call_tool(srv, t_nm, t_args)` without forwarding per-invocation consent or taint. `Mike/mike/mcp_connectors.py::call_tool()` has no consent/taint parameters and its inspected body does not evaluate `tool_registry.PERMISSIONS`. Existing registry checks around lines 813–827 belong to the separate interactive MCP flow. `Mike/tests/test_mcp_security.py` has no regressions for direct-helper missing consent, explicit denial, tainted context or orchestrator dispatch.
- This is a source-level integration finding, not a live exploit: no MCP server was invoked. Do not treat the direct-call contract as implemented or the MCP subsystem as secure until the 03:00 owner adds the Foundation-required guard and tests.
- CI: latest push workflow observed is [run 49058070057](https://github.com/ChillKailh/Mikee/actions/runs/49058070057), triggered for preceding code/test commit `3a64255c57e250c55f12f57fdf5d4bc6cb41c87c`, not current documentation HEAD `96780b7efb04ae03d019cd4be0fa537bb12321dd`. Linux syntax/Ruff job **passed**. Windows required checks **failed**; its log confirms 3 failures: missing `openpyxl` in the installed environment, worktree branch-guard test rejected by `mike/wt-*` policy, and `local_doctor.py --help` UnicodeEncodeError under CP1252. Installer build was skipped downstream. These are exact-run findings; no claim is made that the same failures reproduce on a later commit. Local tests were not run because no local runner is available through the GitHub connector.
- Review: no production code or tests changed in this pass; only this roadmap checkpoint is added. No secrets were accessed. `main` unchanged; no merge or PR created.
- Next: 03:00 implements the approved fail-closed MCP direct-call contract with safe defaults and the Foundation-mandated regressions. 07:00 then re-audits both entry points and tests consent, denial, taint, cancellation/timeout and unchanged interactive MCP behavior. Separately, the owners of the three Windows failures should fix their root causes without weakening the worktree protection or classifying real failures as platform-only.


## INTEGRATION / SECURITY / QUALITY — MCP contract and exact-run CI revalidation (2026-12-14)

- **Audit scope:** re-read the current roadmap and shared rules, then re-fetched `Mike/mike/agent_orchestrator.py`, `Mike/mike/mcp_connectors.py`, `Mike/mike/tool_registry.py`, and `Mike/tests/test_mcp_security.py` from `mikee-unification-work`. Branch comparison remains **160 commits ahead / 0 behind** `main`; merge base is `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The GitHub connector does not expose a trustworthy branch-tip SHA or local worktree cleanliness in this run; do not infer either from the comparison count.
- **One selected task:** revalidate whether the Foundation-approved direct-MCP fail-closed contract has landed, and obtain the exact Windows failure evidence for the latest recorded test commit. This is an integration audit only; implementation ownership remains with 03:00.
- **MCP result: still not implemented at the inspected branch ref.** `mcp_call_tool` remains absent from `_MUTATING_TOOLS`; `AgentOrchestrator._dispatch_tool()` calls `mcp_connectors.call_tool(srv, t_nm, t_args)` without per-invocation consent or taint. The public `call_tool()` helper validates server configuration but does not call `tool_registry.PERMISSIONS.evaluate_descriptor()`. The existing permission evaluation in the interactive MCP hub is a separate path. `Mike/tests/test_mcp_security.py` still has no direct-helper/orchestrator regressions for missing consent, explicit denial, tainted context, or direct invocation. No live MCP server was invoked; this is a source-path finding, not an exploit reproduction. Foundation's fail-closed contract recorded above remains the authority; 07:00 made no competing implementation.
- **Exact CI evidence:** [run 49058070057](https://github.com/ChillKailh/Mikee/actions/runs/49058070057), associated with test commit `3a64255c57e250c55f12f57fdf5d4bc6cb41c87c`, completed with failure. Windows job `150902867988`: **806 tests, 3 failures** — `test_xlsx_create_read_and_edit_with_formulas` (openpyxl unavailable in the test environment), `test_worktree_lifecycle_and_diff` (test merge target violates the enforced `mike/wt-*` branch policy), and `test_cli_entrypoints_help_exit_cleanly` (`local_doctor.py --help` raises CP1252 `UnicodeEncodeError`). Installer build was skipped because the required Windows check failed; no installer artifact was produced. Linux job `150902868202`: syntax and Ruff checks **passed**. This run targets the named test commit, not the current documentation tip. Local tests were not run; local execution/worktree status is unavailable through this connector.
- **Changes/review:** this checkpoint records evidence only; no production code or tests changed. The roadmap is the sole file changed by this pass. No secrets were accessed. `main`, pull requests and merges were not touched.
- **Residual risks / next owners:** 03:00 must implement the already-approved direct MCP guard and its regressions; 07:00 must then verify both direct entry points plus denial, taint, cancellation/timeout and unchanged interactive behavior. The three Windows failures remain open until their owning code/dependency/test changes are validated on a fresh exact-commit run. Do not treat the Linux job as overall CI success or claim MCP readiness.

 
## AI RUNTIME / MEMORY / TASK MANAGER — conditional lifecycle transitions (2026-12-15)

- Fresh audit at branch HEAD `b5a2b3f5ec3fc87f64aa24b632c36393d8ad942c`; compare with `main`: 161 ahead / 0 behind, merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The two commits after the previous 05:00 checkpoint are documentation-only MCP/CI coordination updates; no competing ActivityCenter implementation was found.
- Selected one bounded defect: pause/resume/confirm performed a status read followed by a status update without carrying the expected source state into SQL. A concurrent cancellation/confirmation could make the earlier decision stale.
- Added optional conditional predicates to the existing `ActivityCenter.update_task()`: `expected_statuses` and `reject_statuses`. Existing callers retain prior behavior when omitted. Pause/resume now require their observed source-state set in the UPDATE; confirmation/rejection require `waiting_confirm`; cancellation excludes all terminal states atomically. No schema, status names, manager, or persistence format changed.
- Added `test_stale_pause_and_confirmation_cannot_overwrite_concurrent_transitions` using two ActivityCenter instances over one SQLite file and controlled stale snapshots.
- Files: `Mike/mike/activity.py`, `Mike/tests/test_activity_hooks_multiagent.py`.
- Commits: implementation `d55a4ebcd893290ea0ef7b3a1effa06260573e86` ([commit](https://github.com/ChillKailh/Mikee/commit/d55a4ebcd893290ea0ef7b3a1effa06260573e86)); test mock correction `54176331083e0365af2241fb5fb88829f3995984` ([commit](https://github.com/ChillKailh/Mikee/commit/54176331083e0365af2241fb5fb88829f3995984)).
- Validation: source/test changes re-fetched before write; local Python tests were not run because no local runner is available through the GitHub connector. Workflow for implementation commit `d55a4ebcd893290ea0ef7b3a1effa06260573e86` is [run 49443713149](https://github.com/ChillKailh/Mikee/actions/runs/49443713149): Linux syntax/Ruff passed; Windows was still installing dependencies at the last query. The final test-only correction commit `54176331083e0365af2241fb5fb88829f3995984` has [run 49443742141](https://github.com/ChillKailh/Mikee/actions/runs/49443742141): Windows was installing Python and Linux was installing Ruff at the last query. Neither run had completed; do not treat the change as validated until matching Windows unittest and Linux syntax/Ruff jobs finish.
- Residual risk: conditional updates protect these user-driven transitions, but recovery still needs explicit coordination with pause/cancel and the external worker lifecycle. The test simulates a stale read deterministically; it is not a stress test of process-level scheduling. Existing latest CI evidence is [run 49058070057](https://github.com/ChillKailh/Mikee/actions/runs/49058070057), which failed on Windows (806 tests, 3 known failures: openpyxl environment, worktree branch-policy test, CP1252 CLI help) while Linux syntax/Ruff passed; it targets an earlier test commit, not this change.
- Next: verify this exact test commit on Windows/Linux, then add a separate deterministic recovery-versus-cancel regression without changing persisted statuses. `main` unchanged; no merge or PR.

## INTEGRATION / SECURITY / QUALITY — MCP and cross-stream CI recheck (2026-12-15)

- **Fresh branch comparison:** GitHub reports `mikee-unification-work` **165 commits ahead / 0 behind** `main`; merge base remains `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The connector does not expose a trustworthy branch-tip SHA or local worktree status in this run; the ahead count must not be used as a substitute for HEAD.
- **One selected task:** re-audit the Foundation-approved direct-MCP fail-closed contract after the latest 05:00 lifecycle changes, and verify exact CI outcomes for those lifecycle commits. No overlapping 03:00 MCP implementation was present in the fetched source.
- **MCP integration result:** the contract is still not implemented in the inspected branch files. `mcp_call_tool` remains absent from `AgentOrchestrator._MUTATING_TOOLS`; `_dispatch_tool()` calls `mcp_connectors.call_tool(srv, t_nm, t_args)` without per-invocation consent or taint; public `mcp_connectors.call_tool()` validates server configuration but does not independently evaluate the shared `tool_registry.PERMISSIONS`. Interactive MCP hub permission evaluation remains a distinct path. `Mike/tests/test_mcp_security.py` contains lifecycle/transport tests but no direct-helper or orchestrator authorization regressions for missing consent, explicit denial, tainted context, or direct invocation. No live MCP server was invoked; this is a source-path audit, not exploit reproduction.
- **05:00 coordination / exact CI:** roadmap now records conditional ActivityCenter transitions in `Mike/mike/activity.py` and `Mike/tests/test_activity_hooks_multiagent.py`, commits `d55a4ebcd893290ea0ef7b3a1effa06260573e86` and `54176331083e0365af2241fb5fb88829f3995984`. Exact runs [49443713149](https://github.com/ChillKailh/Mikee/actions/runs/49443713149) and [49443742141](https://github.com/ChillKailh/Mikee/actions/runs/49443742141) both completed: Linux syntax/Ruff **success**; Windows unittest **failure**; installer build **skipped**. The second Windows log confirms the three known failures remain: missing `openpyxl` in the test environment, worktree test rejected by the `mike/wt-*` protection rule, and CP1252 `UnicodeEncodeError` in `local_doctor.py --help`. These runs target the respective 05:00 commits, not the current branch tip. Local tests were not run; no local checkout is available through this connector.
- **Changes/review:** this run made no production-code or test changes because direct MCP authorization remains the 03:00 implementation responsibility and the current 05:00 work already has its owner. This entry is the sole documentation change. No secrets were accessed. `main`, pull requests and merges were not touched.
- **Residual risks / next owners:** 03:00 must implement the already-approved fail-closed direct-MCP gate and focused regressions. 07:00 must then verify both direct entry points, missing consent, explicit denial, tainted context, cancellation/timeout, and unchanged interactive MCP behavior. The three Windows failures remain open until corrected and validated on a fresh exact-commit run. Do not mark MCP secure or ActivityCenter fully validated from Linux success alone.
- **Next:** wait for the direct-MCP implementation and re-audit its real call graph; separately require a fresh exact-commit Windows/Linux run after the 05:00 changes.

## PLUGINS / SKILLS / MCP — direct MCP fail-closed implementation (2026-12-16)

- **Task:** `FT/03/direct-mcp-fail-closed` — implement the already Foundation-approved guard at both the orchestrator and public helper boundaries; no shared architecture contract changed.
- **Changes:** `Mike/mike/mcp_connectors.py` now requires literal `explicit_consent=True`, rejects tainted context before configuration lookup/connection, and evaluates the existing `tool_registry.PERMISSIONS` descriptor fail-closed (including policy exceptions). `Mike/mike/agent_orchestrator.py` classifies `mcp_call_tool` as mutating, blocks tainted calls before the approval callback, and forwards consent only after the normal orchestrator authorization succeeds. `Mike/tests/test_mcp_security.py` adds regressions for missing consent, tainted context despite consent, and non-boolean truthy consent.
- **Commits:** connector `6cb1b5a9be3e384e1b01a4db71b929c7e20284af`; orchestrator `2f9659ec5c8df799f8789bcd017d127b86408c32`; tests `41dfd38b6bdb9e649ec7abd36eba2eeb64057e4f`.
- **Verification:** source edits were applied through GitHub Contents API on `mikee-unification-work`. Local unit tests, syntax checks and lint were **not run** (no local checkout/runner exposed in this session). Exact-commit CI is pending/unverified; do not treat this task as complete until tests and Windows/Linux CI pass.
- **Review / residual risk:** this is a narrow guard, not a full MCP readiness claim. Re-audit every other direct caller of `call_tool()`; callers must supply consent from a trusted approval path, never from model/tool arguments. Verify interactive MCP behavior remains unchanged and add an orchestrator-level approval/denial test. Timeouts/cancellation remain covered only by existing lower-level lifecycle tests. No secrets read; `main` unchanged; no merge or PR created.
- **Next:** run `python tests/run_checks.py` and focused `test_mcp_security.py` on a checkout of the exact resulting branch tip; inspect push CI for the final commit, then have 07:00 independently validate direct and interactive MCP paths.

## FOUNDATION / ARCHITECTURE — direct MCP enforcement review (2026-12-16)

- **Fresh source state:** re-fetched this roadmap, `Mike/mike/agent_orchestrator.py`, `Mike/mike/mcp_connectors.py`, `Mike/mike/tool_registry.py`, `Mike/mike/execution_runtime.py`, and `.github/workflows/mike-windows.yml` from `mikee-unification-work`. GitHub compare reports **170 commits ahead / 0 behind** `main`; merge base remains `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The connector does not expose a trustworthy branch-tip SHA or local worktree cleanliness; do not infer HEAD from ahead count.
- **03:00 implementation is now present:** commits `6cb1b5a9be3e384e1b01a4db71b929c7e20284af` (public MCP helper guard), `2f9659ec5c8df799f8789bcd017d127b86408c32` (orchestrator mutating classification, taint rejection and forwarding consent after authorization), and `41dfd38b6bdb9e649ec7abd36eba2eeb64057e4f` (direct-helper regressions). The public `call_tool()` now rejects tainted context, requires `explicit_consent is True`, evaluates the shared `tool_registry.PERMISSIONS`, and fails closed if policy evaluation errors. The orchestrator marks `mcp_call_tool` mutating and passes consent only after its authorization path succeeds. This closes the previously observed default-allow route in the inspected paths.
- **Architecture review / residual trust boundary:** `explicit_consent` is a public Python keyword argument, so the helper itself cannot establish who supplied it. The orchestrator currently supplies it after `approval_fn` or the existing shared-registry authorization. Every other direct caller must be audited; model/tool arguments must never control this flag. For stronger defense-in-depth, consider an internal authorization capability/context object that cannot be constructed from untrusted tool arguments, while preserving a narrow compatibility wrapper if required. Do not claim all MCP call sites are covered until repository-wide caller inventory is complete.
- **Exact CI:** push run [49682173272](https://github.com/ChillKailh/Mikee/actions/runs/49682173272), triggered by test commit `41dfd38b6bdb9e649ec7abd36eba2eeb64057e4f`, completed. Linux syntax/Ruff **passed**. Windows unittest **failed: 810 tests, 4 failures**; installer build was skipped. Three known failures remain: missing `openpyxl` in the locked test environment; Worktree lifecycle test conflicts with enforced `mike/wt-*` branch policy; and `local_doctor.py --help` raises CP1252 `UnicodeEncodeError`. A fourth failure is newly introduced by the guard: `test_gap2_mcp_connectors_has_public_call_tool` expects the unconfigured-server error without supplying consent, but the new fail-closed helper returns `confirmation required` first. Keep fail-closed behavior; update this configuration-validation test to supply explicit test consent (or separately validate configuration without connecting), then add/retain a test that missing consent is rejected before any connection attempt.
- **Changes in this Foundation pass:** no production code or tests changed. This entry records the implementation and exact CI evidence. The branch tip SHA and local worktree state remain unavailable through this connector. No secrets read; `main` unchanged; no PR or merge.
- **Next priorities:** (1) 03:00: correct the backward-compatibility test without weakening authorization and audit every `call_tool()` caller; add orchestrator approval/denial coverage. (2) 07:00: independently inspect direct and interactive MCP paths, including taint, cancellation/timeout and audit records. (3) 06:00: re-run and verify a fresh exact-commit Windows/Linux CI after the correction; keep the three unrelated Windows failures open until fixed.


## AI RUNTIME / MEMORY / TASK MANAGER — enforce conditional transition predicates (2026-12-16)

- **Audit finding:** the prior conditional-transition change added `expected_statuses` and `reject_statuses` parameters and passed them from pause/resume/confirm/cancel, but `update_task()` did not actually include either predicate in its SQL `WHERE`. Existing tests focused on terminal-state protection and therefore did not expose a stale non-terminal confirmation overwrite.
- **Selected task:** `FT/AI-RUNTIME/enforce-conditional-transition-predicates`.
- **Implementation:** `update_task()` now applies `expected_statuses` as an SQL `status IN (...)` predicate and `reject_statuses` as `status NOT IN (...)`, in the same atomic UPDATE as the terminal-state guard. An explicitly empty expected-status set fails closed. No schema, status names, persistence format, or manager changed.
- **Regression:** added `test_stale_confirmation_cannot_reject_after_concurrent_approval`, which models a stale `waiting_confirm` observation after another ActivityCenter has already approved the task; the approved `running` state and action must remain unchanged.
- **Files:** `Mike/mike/activity.py`; `Mike/tests/test_activity_hooks_multiagent.py`.
- **Commits:** implementation `b065e3dc8e5f6bebd2dcebdc8fa953eae9f54c60`; regression `5913a6c137b368a051b75f90fc7b4d6edb3a8043`.
- **Validation:** source/test files were fetched from the work branch immediately before each conditional contents update. Local `python tests/run_checks.py`, focused unittest, syntax and Ruff were **not run** because no local checkout/runner is available through the GitHub connector. Exact-commit push CI must be checked after the final documentation commit; no CI result is claimed here.
- **Review / residual risk:** this closes the missing SQL preconditions for the existing user-driven transition methods. It does not yet prove recovery-vs-user-action ordering across processes, nor does the mocked stale-read test replace a process-level stress test. Existing transition return semantics (returning the latest row when a conditional UPDATE affects zero rows) remain unchanged.
- **Next:** add deterministic recovery-versus-cancel coverage and verify the exact final commit on Windows/Linux. `main` unchanged; no merge or PR.


## INTEGRATION / SECURITY / QUALITY — direct MCP post-implementation audit (2026-12-16)
- **Выбранная задача:** независимая интеграционная проверка реализации FT/03/direct-mcp-fail-closed после коммитов направления 03:00 и Foundation. Реализация не дублировалась.
- **Исходники:** повторно прочитаны Mike/mike/agent_orchestrator.py, Mike/mike/mcp_connectors.py, Mike/mike/tool_registry.py и Mike/tests/test_mcp_security.py из рабочей ветки. Сравнение ветки с main: 174 ahead / 0 behind; merge base 107e243aa67d8b4e4b15030dc6a6b0adcc062d97. Connector не предоставляет достоверный HEAD SHA или локальный worktree status.
- **Результат MCP:** прежний дефект закрыт на обоих проверенных прямых слоях: mcp_call_tool входит в _MUTATING_TOOLS; orchestrator отказывает tainted-вызову до approval и передаёт согласие в helper только после авторизации; публичный call_tool() сначала запрещает tainted, затем требует буквальное explicit_consent is True и вызывает общий PERMISSIONS.evaluate_descriptor(). Ошибки PermissionManager закрываются отказом до конфигурации/соединения. В тестах есть проверки отсутствующего согласия, tainted даже с согласием и truthy-значения вместо literal True.
- **Сквозной охват:** текущий MCP security suite содержит transport/cancellation tests для _call_tool_cancellable, но независимые тесты orchestrator approval/denial и audit record именно для прямого пути в просмотренном test_mcp_security.py не обнаружены. Это остаётся отдельным критерием интеграционной приёмки; не заявлять полную готовность MCP.
- **CI:** точный push run [49682173272](https://github.com/ChillKailh/Mikee/actions/runs/49682173272) относится к test commit 41dfd38b6bdb9e649ec7abd36eba2eeb64057e4f: Linux syntax/Ruff — success; Windows unittest — failure (810 tests, 4 failures). Три ранее известных класса: отсутствующий openpyxl, конфликт теста worktree с защитой mike/wt-*, CP1252 UnicodeEncodeError в local_doctor.py --help. Четвёртая ошибка: test_gap2_mcp_connectors_has_public_call_tool ожидает текст «не настроен», но без explicit consent получает fail-closed confirmation required. Тест несовместим с новым контрактом; исправлять его следует добавлением явного тестового согласия либо отдельной проверкой конфигурации, не ослабляя guard. Installer job пропущен.
- **Проверки:** локальные тесты и lint не запускались (локальный checkout/runner недоступен через GitHub connector). Интерактивный MCP путь сохранён в отдельной ветке исполнения с собственным registry check; live MCP server не запускался. Ревью было source-level, без изменения production code.
- **Изменения этого запуска:** только эта запись roadmap. Code tests не запускались.
- **Остаточные риски / следующий приоритет:** 03:00 — добавить/проверить orchestrator approval/denial regressions и учесть все прямые call sites; 07:00 — после этого проверить end-to-end связь approval → ToolRuntime → helper → registry audit и неизменность интерактивного read-only/approval UX. Отдельно владельцы CI должны устранить или явно классифицировать три платформенных/окруженческих ошибки и исправить несовместимый тест; затем требуется свежий Windows/Linux CI на одном exact commit.


## PLUGINS / SKILLS / MCP — align legacy helper test with direct-call consent (2026-12-17)

- **Task:** `FT/03/direct-mcp-consent-test-compat` — correct the legacy public-helper regression so it tests missing-server configuration only after supplying explicit test consent. The fail-closed production guard is unchanged.
- **Audit:** branch HEAD before the change was `95ba1a59440fa4cde17ed64034c4bf8c492d7e58`; compare against `main` reported 175 ahead / 0 behind, merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The current branch already contained the direct-helper guard and the failing test in `Mike/tests/test_v15_six_gaps_closed.py`. Latest Windows run `49701113179` failed with 4 failures; its log confirmed this test called the helper without consent and then expected the later configuration error. The three other failures are unrelated environment/worktree/Windows-encoding issues.
- **Change:** `Mike/tests/test_v15_six_gaps_closed.py` now passes `explicit_consent=True` for the configuration-validation assertion. This preserves the production fail-closed rule and keeps the test focused on the missing-server response.
- **Commit:** `8b6804efc8126bdd03b968f1b11ba9963564b78d` — [GitHub commit](https://github.com/ChillKailh/Mikee/commit/8b6804efc8126bdd03b968f1b11ba9963564b78d).
- **Validation:** exact source line and blob SHA were re-fetched immediately before update. Local unittest/Ruff were not run because no local checkout/runner is available through this connector. New exact-commit CI is not yet confirmed; do not infer success from the previous Linux syntax/Ruff run. The prior Windows failure log is evidence for the test mismatch, not a post-fix result.
- **Review / risks:** one test call site changed; no production code, permissions, runtime contracts, secrets, or `main` changed. The public helper's `explicit_consent` parameter remains a trust boundary: only a trusted approval path may supply it. Full direct-caller inventory and orchestrator approval/denial integration tests remain open.
- **Next:** verify the push CI for this commit; then add/validate orchestrator approval and explicit-denial coverage and independently audit every direct `call_tool()` caller. Keep the three unrelated Windows failures open and require Windows/Linux checks on the same exact commit.

 
## AI RUNTIME / MEMORY / TASK MANAGER — cancellation during restart recovery (2026-12-17)

- **Task:** `FT/AI-RUNTIME/recovery-cancel-ordering` — add deterministic cross-instance regression coverage for cancellation arriving while restart recovery holds its SQLite write transaction.
- **Audit:** branch HEAD before the change was `0f4d41ae88797ff016e22927a901ba84711a5d91`; compare with `main`: 177 ahead / 0 behind, merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The latest 05:00 checkpoint explicitly left recovery-vs-cancel ordering as the next priority. Existing tests covered concurrent recovery and stale user transitions separately, but not a cancel request waiting behind the recovery snapshot/commit.
- **Change:** added a deterministic threaded regression using two `ActivityCenter` instances over one SQLite file. It pauses recovery immediately after its transactional snapshot, starts cancellation from the second instance, then releases recovery and asserts cancellation is the final state. No production code, schema, persisted status, or manager contract changed.
- **Files:** `Mike/tests/test_activity_hooks_multiagent.py`; this roadmap entry.
- **Commit:** test commits `7ad3c44cbac2450c39fad747266e718c52f056ed` (regression body) and `7c3d7f20909be8261e3aeabca2b837e7a17b6afd` (missing test import correction; [GitHub commit](https://github.com/ChillKailh/Mikee/commit/7c3d7f20909be8261e3aeabca2b837e7a17b6afd)); roadmap commit pending this update.
- **Validation:** local focused unittest, `python tests/run_checks.py`, syntax and Ruff were not run because no local checkout/runner is available through the GitHub connector. Exact-commit Windows/Linux CI must be checked after the roadmap commit; no test success is claimed yet.
- **Review / residual risk:** test-only change; production transition semantics remain unchanged. The test verifies cancellation waits behind the SQLite recovery transaction and remains terminal afterward; it is not a multi-process stress test. No secrets accessed; `main` unchanged; no merge or PR.
- **Next:** inspect exact final-commit Windows/Linux CI and fix only failures attributable to this regression. If green, extend recovery ordering coverage to pause/confirmation only where a distinct untested race is demonstrated.


## INTEGRATION / SECURITY / QUALITY — recovery/cancellation regression CI audit (2026-12-17)

- **Selected task:** `FT/INTEGRATION/recovery-cancel-regression-ci-audit` — independently audit the latest 05:00 recovery-vs-cancellation regression and its platform CI evidence; do not duplicate the Task Manager implementation.
- **Pre-change audit:** branch `mikee-unification-work` currently points to `08394575693effd258cd82bc31c5e7b232bb40b0`. Compare against `main`: 181 ahead / 0 behind; merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. Recent 05:00 commits: `7ad3c44cbac2450c39fad747266e718c52f056ed` adds deterministic two-`ActivityCenter`/shared-SQLite cancellation-during-recovery coverage; `7c3d7f20909be8261e3aeabca2b837e7a17b6afd` adds the missing `contextmanager` import; `08394575693effd258cd82bc31c5e7b232bb40b0` corrects the roadmap's commit list. No production Task Manager code changed in those commits.
- **CI evidence:** latest available workflow runs are `49957438164` (test commit `7ad3c44...`) and `49957473898` (import-fix commit `7c3d7f...`); both concluded **failure**. In run `49957473898`, Linux syntax/Ruff job `153984178140` **passed**; Windows unittest job `153984178411` **failed**; installer step was **skipped**. The Windows job log/individual test failure list was not available through the read-only connector response in this audit, so no cause is inferred and no claim is made that the new race test itself failed. The latest run targets parent commit `7c3d7f...`; current branch tip `08394575693effd258cd82bc31c5e7b232bb40b0` is a documentation-only child commit and has no exact-tip CI run visible yet.
- **Review:** the regression is deterministic threaded coverage using two manager instances over one SQLite file; it is not a multi-process stress test. Recent source/test changes belong to 05:00 and were not modified by 07:00. No secrets inspected. No local checkout, local tests, lint, or worktree status available through this connector.
- **Changes:** this roadmap entry only. No production code or tests changed; no test command was run in this session. `main` unchanged; no merge or PR.
- **Residual risks / blockers:** Windows unittest remains red and installer build skipped; exact failing test names are not verified here. Current branch-tip CI is not confirmed. Do not mark recovery/cancellation integration complete based on the passing Linux syntax/Ruff job.
- **Next:** obtain Windows job diagnostics for run `49957473898`, identify whether failures are attributable to the recovery regression or pre-existing environment tests, then run focused `test_activity_hooks_multiagent.py` and full `python tests/run_checks.py` on the exact current branch tip; require Windows and Linux results for the same commit.


## FOUNDATION / ARCHITECTURE — approval callback contract audit (2026-12-18)

- **Fresh source state:** fetched the roadmap and current branch versions of `Mike/mike/agent_orchestrator.py`, `Mike/mike/mcp_connectors.py`, `Mike/mike/tool_registry.py`, `Mike/mike/execution_runtime.py`, and `.github/workflows/mike-windows.yml` from `mikee-unification-work`. GitHub compare reports **182 ahead / 0 behind** `main`; merge base remains `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The branch-search endpoint confirms the named branch exists, but the available connector did not expose its tip SHA or local worktree cleanliness; do not infer either from the ahead count.
- **MCP implementation re-check:** the current orchestrator classifies `mcp_call_tool` as mutating, rejects tainted calls before approval, and calls the public helper with `explicit_consent=True` only after `_authorize()` succeeds. The public helper rejects taint, requires the literal boolean `True`, evaluates the shared `tool_registry.PERMISSIONS`, and fails closed on policy errors. In the inspected production modules, the orchestrator is the direct caller of `mcp_connectors.call_tool()`; transport-level `session.call_tool()` is internal to the connector. This is a source-level inventory of the inspected files, not proof that no dynamically imported or external caller exists.
- **New contract gap / confirmed code fact:** `AgentOrchestrator._authorize()` invokes an injected `approval_fn` and currently normalizes its result with `bool(...)`. The callback has no declared result type or documented trust contract in the constructor. Consequently, any truthy return value (including a non-empty mapping such as an approval payload with `allow: false`) is treated as approval. The subsequent MCP helper records an authorized registry decision because the orchestrator passes literal `True`; that audit entry does not prove that the callback returned the boolean `True` or that its result was interpreted correctly. This is a potential authorization-integrity defect if any callback returns structured data; no exploit or concrete unsafe callback implementation was observed in this pass.
- **Recommended narrow fix:** define the callback contract as a strict boolean and accept only `result is True`; reject `False`, `None`, mappings, strings, integers, and exceptions. Remove the TypeError-based signature fallback or adapt legacy callback signatures explicitly at construction time, because retrying after a callback TypeError can invoke a callback twice if the TypeError originated inside it. Add tests for literal True, literal False, `{"allow": false}`, `{"allow": true}`, `1`, `None`, callback exception, and an internal TypeError with exactly one invocation. Preserve the existing shared Permission Registry check and audit record.
- **CI / validation:** workflow definition was re-fetched. Exact branch-tip SHA and matching CI could not be established through the available connector; querying the known prior commits returned no run for the previously documented 05:00 documentation tip, while the known 03:00 test commit still has its recorded failing run. No current-HEAD CI status is claimed. No local checkout or test runner is available in this session; no tests were run.
- **Changes:** this entry only. No production code or tests changed. The roadmap update is on `mikee-unification-work`; no secrets inspected, no change to `main`, no merge or PR.
- **Next priorities:** (1) 03:00 / implementation owner: make `approval_fn` strict-boolean and single-invocation, with the negative-value regressions above; (2) 07:00: independently inspect callback construction sites and prove the UI approval path returns a literal boolean; (3) 06:00: obtain exact branch HEAD and matching Windows/Linux CI after the fix, retaining the previously reported Windows dependency/worktree/UTF-8 failures until fresh evidence closes them.


## INTEGRATION / SECURITY / QUALITY — approval callback and Windows CI evidence (2026-12-18)

- **Selected task:** `FT/INTEGRATION/approval-callback-boundary-audit` — independently verify the approval callback boundary identified by Foundation and obtain exact diagnostics for the previously failing Windows job; do not implement the callback contract owned by 03:00/Foundation.
- **Pre-change audit:** GitHub compare reports `mikee-unification-work` **183 ahead / 0 behind** `main`, merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The branch search confirms the work branch exists. The connector does not expose the branch tip SHA or worktree cleanliness, so neither is claimed. Latest roadmap blob fetched immediately before this update: `5511d10915dbcb0e114cd6413c555e740e7d8ef6`.
- **Approval boundary re-check:** current `Mike/mike/agent_orchestrator.py` blob `508600ed74f1d493bd68cc047c9e98b5b1a8e62c` still implements `bool(self.approval_fn(...))` and retries the callback without `tainted` after any `TypeError`. This means structured truthy results can be interpreted as approval, and a callback that raises an internal `TypeError` may be invoked twice. The orchestrator constructor accepts `approval_fn`; inspected `Mike/mike/mike.py` blob `f2d96e031c774a644005a573716f00ad054f2d8e` contains no direct `approval_fn` or `AgentOrchestrator(` construction match. Therefore the concrete UI callback wiring/return type was **not located** in that entrypoint; no claim is made that the production UI path is safe or unsafe. This confirms the callback-contract risk in Foundation's audit but does not demonstrate a live exploit or a concrete structured-return caller.
- **Windows CI diagnostics:** fetched the complete failed job log for run [49957473898](https://github.com/ChillKailh/Mikee/actions/runs/49957473898), job `153984178411`. The job ran **812 tests; 3 failed**: (1) `test_xlsx_create_read_and_edit_with_formulas` because `openpyxl` is absent from the runner environment; (2) `test_worktree_lifecycle_and_diff` because the test attempts a merge rejected by the production guard (`Можно сливать только временные ветки mike/wt-*`); (3) `test_cli_entrypoints_help_exit_cleanly` because `local_doctor.py --help` writes Russian help text through Windows CP1252 and raises `UnicodeEncodeError`. The previously suspected fourth MCP helper failure is **not present** in this run's final failure summary. The Linux syntax/Ruff job `153984178140` passed. Installer build was skipped because the required Windows test job failed; the expected installer artifact was consequently absent. These are exact observed failures, not inferred causes.
- **Coordination / ownership:** the strict-boolean callback change and its negative tests remain with 03:00/Foundation because they define the approval callback contract. The three Windows failures should be routed to their owning areas: dependency/CI configuration for `openpyxl`, test fixture/branch-policy alignment for worktree lifecycle, and Windows CLI encoding for `local_doctor.py`. 07:00 must not weaken the production worktree guard or loosen approval semantics to make tests pass.
- **Changes:** this roadmap entry only. No production code or tests changed. No local checkout, local unittest, Ruff, or `python tests/run_checks.py` was run in this session. No secrets inspected; `main` unchanged; no merge or PR.
- **Validation / limitations:** run `49957473898` is evidence for its tested commit, not for the current branch tip. A push-run lookup for previously documented commit `08394575693effd258cd82bc31c5e7b232bb40b0` returned no runs; exact current branch-tip SHA and matching Windows/Linux CI remain unavailable. Passing Linux syntax/Ruff does not establish integration readiness.
- **Next:** after 03:00 lands strict-boolean/single-invocation callback handling, inspect all actual callback construction sites and add an orchestrator-level approval/denial regression. Separately require the three Windows failures to be fixed by their owners and obtain Windows + Linux results on one exact current commit.


## FOUNDATION / ARCHITECTURE — approval audit ordering and audit semantics (2026-12-19)

- **Fresh source state:** current branch tip obtained from GitHub is `0df7f86ed6246f1a50f42d63a8a69fb4ce0e923c`; compare reports **184 ahead / 0 behind** `main`, merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. Roadmap blob immediately before this entry: `e2105e1ed97db486cf34f4ebdfd70634877be359`. Local worktree cleanliness is not observable through the GitHub connector and is not claimed.
- **New confirmed ordering fact:** `AgentOrchestrator.execute_tool_with_runtime()` sets `runtime_consent=True` for mutating tools whenever an `approval_fn` is configured, then calls `ToolRuntime.execute()`. The handler passed to the runtime subsequently enters `_dispatch_tool()`, which calls `_authorize()` and invokes the approval callback. Therefore the shared Permission Registry can record the runtime-level tool request as authorized before the actual callback returns. The handler may still reject the action; this is **not evidence of an execution bypass**. It is an audit-semantics problem: an authorization event at the Runtime layer can be mistaken for completed user approval.
- **Relevant source facts:** `agent_orchestrator.py` lines 1073–1094 derive consent from callback presence and pass it to Runtime; lines 631–640 perform the callback authorization inside the handler. `execution_runtime.py` lines 401–421 converts the supplied consent and evaluates the registry before invoking the handler. `tool_registry.py` lines 139–164 classifies explicit consent. Blob SHAs at audit time: orchestrator `508600ed74f1d493bd68cc047c9e98b5b1a8e62c`, runtime `073e0a8e251155c91f5f5c797d3d4232661aaaa8`, registry `18fda321c4afbcdf780620ce94b9353b50bc90b8`.
- **Architecture recommendation:** separate policy eligibility from user approval. Do not pass synthetic `explicit_consent=True` to Runtime merely because a callback exists. Prefer a two-stage contract: (1) Runtime/registry checks context, scope, taint, cancellation and whether confirmation is required without recording approval; (2) a trusted approval result is obtained and represented as a typed, single-use authorization/capability bound to the exact tool descriptor, normalized arguments, task/session and expiry; (3) the final execution gate validates that capability and records the actual decision. If a smaller compatible interim change is chosen, ensure the Runtime audit event is named/typed as `confirmation_pending` or `policy_eligible`, never `authorized`, until the callback has returned literal `True`.
- **Required regression coverage:** assert that callback absence, callback false/exception, and a pending callback do not produce an authorized audit record; literal-True approval produces exactly one final authorization record; denial is recorded distinctly; callback is invoked once; and mismatched tool/args/task/session or expired/replayed capabilities are rejected. Preserve existing fail-closed behavior and do not weaken taint or permission-scope checks.
- **Coordination:** this is a Foundation contract clarification, not a duplicate implementation of the strict-boolean callback task already assigned to the 03:00/Foundation implementation owner or the independent boundary audit recorded by 07:00. The new finding concerns the earlier Runtime/registry decision and its audit meaning. Do not edit the same production code concurrently; implementation should be sequenced after the callback contract is resolved and coordinated with the Runtime owner.
- **Validation / limitations:** fetched the current orchestrator, ToolRegistry, ExecutionContext/ToolRuntime and workflow from the work branch. No production code or tests changed and no tests were run. The latest available Actions runs remain failed and target earlier commits; no run for current HEAD `0df7f86ed6246f1a50f42d63a8a69fb4ce0e923c` was present in the fetched recent-run list. The known Windows failures recorded above remain open pending newer exact-HEAD evidence. No claim is made about worktree cleanliness or a successful CI result.
- **Next priorities:** (1) 03:00/Runtime owner: agree on the separation between policy eligibility and trusted user approval, retaining strict-boolean callback semantics; (2) 06:00: turn the typed/single-use approval capability proposal into a bounded implementation specification with compatibility and audit-event schemas; (3) 07:00: verify audit event ordering and denial semantics end-to-end once the implementation lands.


## INTEGRATION / SECURITY / QUALITY — approval and MCP boundary revalidation (2026-12-20)

- **Selected task:** `FT/INTEGRATION/approval-mcp-boundary-revalidation` — re-check the 19 December approval-ordering concern, direct MCP helper guard, callback wiring, and exact-tip CI without taking over 03:00/05:00 implementation.
- **Pre-change audit:** GitHub branch API reports HEAD `e67573c1caf30171b03edb487be34cd6f1ef36d7` (parent `0df7f86ed6246f1a50f42d63a8a69fb4ce0e923c`). Compare `main...mikee-unification-work`: **185 ahead / 0 behind**, merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. Recent commits since the prior 07:00 checkpoint contain only the 19 December Foundation roadmap clarification; no 03:00 callback implementation commit is present in the fetched branch history. GitHub APIs do not expose local/uncommitted worktree state.
- **Approval callback remains unresolved:** `Mike/mike/agent_orchestrator.py` still calls `bool(self.approval_fn(...))` and retries without `tainted` after any `TypeError` (current source lines 577–585). The synthetic `runtime_consent=True` when a callback merely exists remains at the runtime dispatch path (around lines 1073–1094). `ToolRuntime.execute()` evaluates and records the explicit-consent decision before invoking its handler. The handler then performs the actual callback authorization. This preserves a possible audit-ordering misrepresentation; it is not proof of an execution bypass because the handler can still deny the side effect.
- **Callback construction inventory:** re-fetched `Mike/mike/mike.py`; no `approval_fn` or `AgentOrchestrator(` construction match was found. Therefore the concrete production UI callback wiring and its return type remain unidentified. Existing `Mike/tests/test_agent_orchestrator.py` contains basic allow/deny coverage but no strict-return or exactly-once TypeError regressions. Do not claim the callback issue fixed or the UI path verified.
- **Direct MCP boundary re-check:** `Mike/mike/mcp_connectors.py::call_tool()` still defaults `explicit_consent=False`, blocks tainted context, requires `explicit_consent is True`, and evaluates the shared Permission Registry before connecting. `Mike/tests/test_mcp_security.py` includes missing-consent, taint, and truthy-non-boolean denial tests. This is source/test evidence for the direct helper gate; no live MCP server was invoked. The orchestrator-level audit-ordering concern is separate and remains open.
- **CI:** latest workflow runs returned for this branch are still older failures, including [run 49957473898](https://github.com/ChillKailh/Mikee/actions/runs/49957473898) on commit `7c3d7f20909be8261e3aeabca2b837e7a17b6afd`. No workflow run for exact HEAD `e67573c1caf30171b03edb487be34cd6f1ef36d7` was present in the latest ten-run listing. Do not transfer older Windows/Linux results to this HEAD. Local unittest, Ruff, and `python tests/run_checks.py` were not run because no local checkout/runner is available through this connector.
- **Changes/review:** this checkpoint only; no production code or tests changed. The roadmap is the sole file updated. No secrets inspected; `main` unchanged; no merge or PR.
- **Residual risks / next:** (1) 03:00/Foundation owner: implement strict literal-boolean, single-invocation callback semantics; (2) Runtime/Foundation: separate policy eligibility from actual user approval in audit records; (3) locate and test the actual UI callback construction path; (4) obtain Windows and Linux results for one exact current commit. Keep MCP direct-helper coverage and existing worktree protections intact.

## PLUGINS / SKILLS / MCP — strict approval callback (2026-12-21)

- **Selected task:** `FT/03/strict-approval-callback`, previously identified in the Foundation and 07:00 audits. Scope is limited to the already documented callback contract: accept only literal `True`, invoke the callback once, and fail closed on all other results or exceptions. No new authorization capability or shared Runtime contract was introduced.
- **Pre-change audit:** branch `mikee-unification-work` was at `455e6b9a631aba6416912db97b8eeccff3c0f7a5`; compare against `main`: 186 ahead / 0 behind, merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. Read root `.mike-ai/RULES.md`, `Mike/AGENTS.md`, `Mike/.mike-ai/RULES.md`, `Mike/LESSONS.md`, the current orchestrator, its focused tests, MCP helper/tests, and this roadmap. No competing 03:00 implementation commit was present in the branch history at audit time. GitHub does not expose local worktree state; no cleanliness claim is made.
- **Implementation:** `Mike/mike/agent_orchestrator.py` now calls `approval_fn(tool_name, args, tainted=tainted)` exactly once and authorizes only when the returned object `is True`. False, `None`, truthy non-boolean values and callback exceptions deny the operation. The broad `TypeError` retry without `tainted` was removed, so an internal callback TypeError cannot trigger a second invocation. Existing taint handling and PermissionManager fallback remain unchanged.
- **Regression tests:** `Mike/tests/test_agent_orchestrator.py` adds three tests covering literal-True approval, rejection of false/None/truthy non-boolean results (including a structured allow dictionary), and exactly-once behavior when the callback raises an internal TypeError.
- **Commits:** implementation `cb95b953351ee9de88b62dbb8948bb8322e4737e`; tests `2016ff34d918a16cb38a9caa362baec32c5f4d6f`. Both are on `mikee-unification-work`; `main` was not modified and no PR/merge was created.
- **Validation:** post-commit GitHub reads confirmed the strict implementation and all three new tests. Local `python tests/run_checks.py`, unittest and Ruff were **not run** because no local checkout/runner is available through the connector. Windows Actions run [50700324881](https://github.com/ChillKailh/Mikee/actions/runs/50700324881) was observed **in progress** for the implementation commit `cb95b953`; this does not validate the later test commit `2016ff34`. No Linux result for the final commit was confirmed at this checkpoint.
- **Review / limitations:** only the callback branch in the orchestrator and focused unit tests were changed. The actual production callback construction/return-type wiring remains unidentified; callers that previously relied on the two-argument fallback will now fail closed and need explicit signature alignment, not a permissive retry. The separate Runtime audit-ordering issue (`runtime_consent` inferred from callback presence) remains open for Foundation/Runtime coordination and was intentionally not changed here.
- **Next:** verify Windows and Linux CI on the exact current branch tip; locate the actual production `approval_fn` construction and update it to the explicit keyword contract; then coordinate the separate policy-eligibility versus actual-approval audit semantics with Foundation and the Runtime owner.


## AI RUNTIME / MEMORY / TASK MANAGER — recovery/cancel regression proof audit (2026-12-21)

- **Selected task:** `FT/AI-RUNTIME/recovery-cancel-ordering-test-hardening` — re-evaluate whether the existing cancellation-during-recovery test actually proves that the cancellation write waits behind SQLite's recovery transaction; avoid duplicating the 03:00 approval callback implementation.
- **Pre-change audit:** branch HEAD fetched directly from GitHub immediately before this roadmap update: `db38615705f462f56eb4cf76bd08fa1099f1d7fe`. Compare `main...mikee-unification-work`: **189 ahead / 0 behind**, merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The branch tip includes the 21 December 03:00 strict-approval implementation and regression-test commits `cb95b953351ee9de88b62dbb8948bb8322e4737e` and `2016ff34d918a16cb38a9caa362baec32c5f4d6f), followed by documentation commit `db38615705f462f56eb4cf76bd08fa1099f1d7fe`. GitHub does not expose local/uncommitted worktree state; no cleanliness claim is made.
- **Task Manager source review:** re-fetched `Mike/mike/activity.py` and `Mike/tests/test_activity_hooks_multiagent.py`. Production recovery still starts `BEGIN IMMEDIATE` before selecting recoverable tasks; cancellation performs a conditional status update and terminal-state protection remains in `update_task()`. No production defect was established in this source review.
- **Regression-test limitation:** `test_cancel_waiting_on_restart_recovery_wins_without_reviving_task` pauses recovery after its snapshot. However, `cancel_update_started` is set in the test wrapper immediately before calling `original_update()`; it does not observe the SQLite UPDATE reaching the lock wait. The test then releases recovery immediately after that event and checks only the final `cancelled` state. Therefore it verifies the final state under a carefully overlapped schedule, but does **not strictly prove** that the cancellation SQL was blocked behind the recovery write transaction. This is a test-proof gap, not evidence that production cancellation is incorrect.
- **Narrow follow-up design:** instrument the second manager's connection at the actual status-UPDATE boundary, signal immediately before the SQLite execute call, and separately track cancellation completion. While recovery still owns the write transaction, assert cancellation has not completed; then release recovery, join both workers with bounded timeouts, and assert the terminal status/action. Keep cleanup in `finally` so a failed assertion cannot strand a worker. Prefer a deterministic synchronization hook over relying on a long sleep. This remains a test-only change; do not alter transaction or status contracts unless a failing regression demonstrates a production defect.
- **Coordination:** the 03:00 strict literal-boolean/single-invocation callback implementation is now present at the branch tip; do not repeat it. The separate Foundation proposal about policy eligibility versus actual approval audit semantics remains distinct and unresolved in the preceding Foundation entry. No overlap with that work is required for this Task Manager test audit.
- **CI:** latest exact branch-tip run list includes [run 50700335104](https://github.com/ChillKailh/Mikee/actions/runs/50700335104) for test commit `2016ff34d918a16cb38a9caa362baec32c5f4d6f`: Windows unittest **failed**; Python syntax and Ruff job **passed**. Windows diagnostics show the known failures in XLSX tests because `openpyxl` is unavailable, the worktree lifecycle test because the fixture attempts a merge rejected by the `mike/wt-*` production guard, and `local_doctor.py --help` because CP1252 cannot encode Russian output. The installer build step was skipped after the required test step failed. The preceding implementation-only run [50700324881](https://github.com/ChillKailh/Mikee/actions/runs/50700324881) also failed; it is superseded by the later test-commit run for current approval-test evidence. Neither run exercises the recovery/cancel regression specifically as a separate focused test result. Local `python tests/run_checks.py`, focused unittest and Ruff were not run because no local checkout/runner is available through this connector.
- **Changes:** this roadmap entry only. No production code or tests changed; no secrets inspected; `main` unchanged; no merge or PR.
- **Review / residual risks:** the recovery/cancel regression's synchronization assertion is weaker than its stated claim. Cross-process stress behavior remains untested. Windows CI remains red for the three observed unrelated classes; Linux syntax/Ruff passing does not establish unit or integration readiness. Exact CI for a later roadmap-only child commit is not claimed.
- **Next:** harden the recovery/cancel test at the SQLite UPDATE boundary, run the focused test and `python tests/run_checks.py` on one exact commit, then require matching Windows and Linux CI evidence. Keep the known Windows failures assigned to their owning test/CI areas; do not weaken the worktree guard or change production Task Manager behavior merely to obtain a green run.


## INTEGRATION / SECURITY / QUALITY — exact-tip approval and audit-ordering revalidation (2026-12-21)

- **Selected task:** `FT/INTEGRATION/approval-runtime-audit-ordering-revalidation` — verify the 03:00 strict callback implementation against the remaining Runtime/ToolRegistry audit-ordering concern; do not duplicate callback implementation or the 05:00 recovery/cancel test work.
- **Pre-change audit:** branch HEAD fetched from GitHub: `6454a3dfe7196e0352ad6654b8cbe61a1a419c9e` (latest commit `docs: уточнить доказательность теста отмены при восстановлении`, 2026-12-21 02:45:45 UTC). Compare `main...mikee-unification-work`: **190 ahead / 0 behind**, merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. Recent branch history includes 03:00 implementation `cb95b953351ee9de88b62dbb8948bb8322e4737e`, its regression tests `2016ff34d918a16cb38a9caa362baec32c5f4d6f`, and later 05:00/roadmap checkpoints. GitHub does not expose local/uncommitted worktree state; no cleanliness claim is made.
- **Callback implementation now verified:** current `Mike/mike/agent_orchestrator.py` invokes `approval_fn(tool_name, args, tainted=tainted)` once and authorizes only when the return object `is True`; callback exceptions deny. The broad TypeError retry is absent. Current `Mike/tests/test_agent_orchestrator.py` contains literal-True allow, false/None/truthy-nonboolean denial, and internal-TypeError exactly-once regression tests. This closes the previously reported callback truthiness/retry defect at the orchestrator method level.
- **Production wiring limitation:** current `Mike/mike/mike.py` contains no `AgentOrchestrator` construction or `approval_fn` reference. This file-level check does not establish that no wiring exists elsewhere; the concrete production UI callback construction and compatibility with the new keyword-only call remain unverified.
- **Separate audit-ordering issue remains:** `agent_orchestrator.py` still derives `runtime_consent=True` from the mere presence of `approval_fn` for mutating tools, then passes it as `explicit_consent` to `ToolRuntime.execute()`. `execution_runtime.py` calls `registry.evaluate_descriptor()` before invoking the handler; `tool_registry.py` records the resulting `AuditEntry` immediately. The actual callback is evaluated later in the handler path. Therefore the registry can record `authorized=True` before the callback result exists. This is a confirmed audit-semantics/order defect, not proof that the side effect executes without callback approval. Do not patch this shared Runtime contract without Foundation approval.
- **CI:** exact current HEAD `6454a3dfe7196e0352ad6654b8cbe61a1a419c9e` has **no workflow run** in the exact-head query. The latest relevant test-commit run [50700335104](https://github.com/ChillKailh/Mikee/actions/runs/50700335104) targets `2016ff34d918a16cb38a9caa362baec32c5f4d6f`. Job summaries: Windows unittest **failed**; Python syntax/Ruff **passed**; installer step **skipped** after required checks failed. The three Windows failure classes already documented in the 05:00 entry remain the reported diagnostics. Local focused unittest, Ruff, and `python tests/run_checks.py` were not run because no local checkout/runner is available through the connector.
- **Changes/review:** this checkpoint updates only this roadmap. No production code or tests changed; no secrets inspected; `main` unchanged; no merge or PR. Branch HEAD was checked immediately before writing; no intervening branch movement was observed.
- **Residual risks / next:** (1) Foundation/Runtime owner: separate policy eligibility from actual callback approval so the registry cannot record authorization based on callback presence; define pending/approved/denied audit semantics; (2) identify the actual UI callback construction site and prove end-to-end keyword/return compatibility; (3) obtain Windows and Linux CI on one exact current commit; (4) retain the 05:00 recovery/cancel synchronization-proof gap as separate work owned by AI Runtime.

## AI RUNTIME / MEMORY / TASK MANAGER — recovery/cancel lock-order regression test (2026-12-22)

- **Selected task:** `FT/AI-RUNTIME/recovery-cancel-ordering-test-hardening`.
- **Audit:** branch HEAD before the change was `a5f63d990083a096124eef1c4589cb65319705f8`; `main...mikee-unification-work` was 192 ahead / 0 behind, merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The current recovery implementation uses `BEGIN IMMEDIATE`; the previous regression test signalled before calling `update_task`, so it did not observe the actual SQL write boundary.
- **Change:** `Mike/tests/test_activity_hooks_multiagent.py` now observes the cancellation connection's `UPDATE activity_tasks` execution. While recovery deliberately holds its transaction after taking the snapshot, the test asserts that the UPDATE has not returned; it then releases recovery and verifies both workers finish and the final task state/action are `cancelled` / `Отменено пользователем`. No production code, storage schema, or architecture contract changed.
- **Commit:** `4e8644651eb2563a7bcb8f475901845cb1c5de66` — [test: verify cancellation waits for recovery SQLite lock](https://github.com/ChillKailh/Mikee/commit/4e8644651eb2563a7bcb8f475901845cb1c5de66).
- **Tests:** focused unittest and `python tests/run_checks.py` were not run in this connector-only environment. The 200 ms non-completion assertion is a synchronization regression guard, not a formal proof of OS-level lock ownership; multi-process coverage remains open.
- **CI:** no run for this exact commit was confirmed at the time of this entry. Prior CI results apply only to their own SHAs and are not carried forward.
- **Review/risks:** only the existing test module changed. No secrets inspected; main unchanged; no merge or PR. A scheduling delay could make the wait assertion pass before the worker enters SQLite, although the test now observes the SQL boundary rather than a wrapper around `update_task`. A follow-up may use a deterministic lock/busy-timeout signal if SQLite exposes a portable way to observe it.
- **Next:** run the focused test repeatedly and `python tests/run_checks.py`; then obtain Windows and Linux CI for the same SHA. Keep multi-process recovery/cancel testing separate from this same-process lock-order test.

## INTEGRATION / SECURITY / QUALITY — exact-tip approval audit-ordering revalidation (2026-12-22)

- **Selected task:** `FT/INTEGRATION/approval-audit-ordering-revalidation` — re-check the unresolved consent/audit boundary after the 03:00 strict callback work and the 05:00 recovery/cancel test update. No parallel PermissionManager or Runtime contract was introduced.
- **Pre-change audit:** GitHub branch API reports HEAD `ce5a3d97f786602b9e3efd94e726a4d87a94eebf` (`docs: record recovery cancellation lock test`, 2026-12-22 02:26:48 UTC). Compare `main...mikee-unification-work`: **194 ahead / 0 behind**, merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The latest branch history includes the 03:00 strict callback implementation/tests, the 05:00 SQLite recovery/cancel test commit `4e8644651eb2563a7bcb8f475901845cb1c5de66`, and its roadmap follow-up `ce5a3d97f786602b9e3efd94e726a4d87a94eebf`. GitHub does not expose local/uncommitted worktree state; no cleanliness claim is made.
- **03:00 callback result re-verified:** `AgentOrchestrator._authorize()` now calls the callback once with `tainted=...`, accepts only the literal object `True`, and fails closed on other values/exceptions. `test_agent_orchestrator.py` covers literal-True approval, false/None/truthy non-boolean denial, and exactly-once behavior on internal `TypeError`. This callback fix is present; do not duplicate it.
- **Remaining cross-layer defect re-confirmed:** `execute_tool_with_runtime()` still sets `runtime_consent=True` for mutating tools whenever `approval_fn` merely exists, then passes that value as `explicit_consent` to `ToolRuntime.execute()`. Runtime converts the value to boolean and calls `registry.evaluate_descriptor()` before invoking the handler. The handler later reaches `_authorize()`, where the actual callback is evaluated. Thus the shared registry can record `authorized=True` before the callback has returned. This is a confirmed audit-ordering/semantic defect, **not evidence of an execution bypass**: the handler can still deny the side effect.
- **Contract ownership / decision:** this requires a coordinated Runtime/PermissionManager contract change (separate policy eligibility/confirmation-pending from an actual approved decision). The existing roadmap recommendation is not sufficient evidence that Foundation has approved a final contract. 07:00 therefore did not edit production Runtime, registry, or callback code. Foundation must record an explicit decision and the Runtime owner must implement it with regression coverage before integration can accept the path.
- **05:00 coordination / CI:** the latest push workflow run for the 05:00 test commit is [run 50953989197](https://github.com/ChillKailh/Mikee/actions/runs/50953989197), commit `4e8644651eb2563a7bcb8f475901845cb1c5de66`. Windows unittest job **failed**; Python syntax and Ruff job **passed**; installer build was **skipped** after required checks failed. The Windows job reached dependency installation and failed in the required-check step. This run is not for the current documentation-only HEAD `ce5a3d97f786602b9e3efd94e726a4d87a94eebf`. Exact-HEAD push and schedule queries returned no workflow runs. No Linux unit/integration result was established by this workflow; only the named syntax/Ruff job passed.
- **Local validation:** focused unittest, Ruff and `python tests/run_checks.py` were **not run**; this connector-only session has no checked-out working tree or local runner. No live MCP server or production UI interaction was performed.
- **Changes/review:** roadmap entry only. Production source and tests unchanged. Current source was re-fetched immediately before this entry; no secret-bearing files were read. `main` unchanged; no merge or PR. Branch HEAD and comparison were re-checked immediately before the roadmap update.
- **Residual risks / next:** (1) Foundation: explicitly approve/reject the proposed two-stage authorization/audit contract; (2) Runtime owner: prevent `explicit_consent` from being inferred from callback presence and ensure pending requests are not audited as approved; (3) add an integration regression proving audit state before callback, after approval, after denial and after callback exception; (4) identify the actual production UI callback construction and verify keyword compatibility; (5) rerun Windows and Linux integration checks on one exact code SHA, while separately tracking the current Windows failure.

## PLUGINS / SKILLS / MCP — approval callback wiring compatibility audit (2026-12-23)

- **Selected task:** `FT/03/approval-callback-wiring-audit` — verify the concrete callback contract after `FT/03/strict-approval-callback`; do not weaken literal-boolean authorization or introduce a second permission path.
- **Pre-change audit:** exact branch HEAD `696ab89c73f4b07efe52f423fd5415ee92124903` (`docs: record approval audit ordering revalidation`, 2026-12-22 04:46:58 UTC). Compare `main...mikee-unification-work`: **195 ahead / 0 behind**, merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. The current branch tip was obtained from the GitHub Branch API; GitHub does not expose a local worktree, so cleanliness is not claimed.
- **Confirmed interface mismatch:** `AgentOrchestrator._authorize()` invokes `approval_fn(tool_name, args, tainted=...)` and accepts only the literal return object `True`. The existing UI bridge `mike.approval_request(payload, cancel_event=None)` accepts a payload dictionary and returns a dictionary such as `{"allow": True}` / `{"allow": False, ...}`. These are not directly signature- or return-compatible. Passing the UI bridge directly as `AgentOrchestrator.approval_fn` would fail closed (keyword/signature exception or non-boolean result); it must not be made permissive by accepting truthy dictionaries.
- **Observed call sites:** the inspected `mike.py` and `local_code.py` pass the UI callback to `mcp_connectors.chat(..., approve=...)`, which uses the payload-dictionary protocol. No `AgentOrchestrator` construction or `approval_fn` wiring was found in the inspected `mike.py`, `code_agent.py`, `agent.py`, `multi_agent.py`, `core.py`, `desktop.py`, `telegram_bot.py`, `hooks.py`, `background_tasks.py`, or `agent_extensions.py`. This is a bounded source inspection, not proof that no other call site exists in the full repository.
- **Adjacent registry-path review:** Code Agent builds a request-scoped metadata `ToolRegistry` in `local_code._registry_for_tools()`; its handler checks that registry and evaluates the shared `tool_registry.PERMISSIONS` before local dispatch. MCP `_Hub` routes `kind == "extra"` to that handler. The MCP hub branch itself does not evaluate the shared permission manager for `extra`, but the inspected outer handler does. No direct authorization bypass was confirmed in this path. The request-scoped registry remains an architectural convergence item already covered by Phase 4; do not duplicate it with another registry or silently replace it.
- **Contract decision required:** Foundation should decide whether the orchestrator callback gets a dedicated typed boolean adapter or a separate explicitly named approval protocol. Keep the current strict fail-closed behavior until that decision is recorded. Add a wiring-level regression for allow, deny, callback exception, tainted propagation and exactly-once invocation after the adapter is approved.
- **CI evidence:** exact HEAD `696ab89c73f4b07efe52f423fd5415ee92124903` has no push/schedule workflow run and no commit status checks. Latest relevant run [50953989197](https://github.com/ChillKailh/Mikee/actions/runs/50953989197) targets 05:00 test commit `4e8644651eb2563a7bcb8f475901845cb1c5de66`: Linux syntax/Ruff **passed**; Windows unittest **failed, 4 of 815**; installer build **skipped**. Windows failures: Node JS syntax subprocess timed out after 15 seconds; XLSX test lacked `openpyxl`; worktree fixture attempted a merge rejected by the `mike/wt-*` guard; `local_doctor.py --help` raised CP1252 `UnicodeEncodeError`. These are not attributed to this Plugins/Skills/MCP audit.
- **Validation / changes:** source-level GitHub review only. Local unittest, `python tests/run_checks.py`, Ruff and live MCP checks were **not run** because this connector session has no checked-out working tree/runner. This is a documentation/audit checkpoint; no production code or tests changed.
- **Review / residual risks:** the callback contract mismatch is a compatibility risk if the UI callback is ever wired directly to the orchestrator, but no such direct binding was established in the inspected files. Runtime's separate `runtime_consent`-from-callback-presence audit-ordering issue remains owned by Foundation/AI Runtime and is not changed here. No secret-bearing files were read; `main` unchanged; no merge or PR.
- **Next:** Foundation records the callback adapter contract; then the owning integration path adds an end-to-end approval/denial regression and verifies audit state before/after callback. Separately, retain the Phase 4 request-scoped registry convergence item and obtain Windows/Linux checks on one exact code SHA.

## FOUNDATION — approval callback adapter decision (2026-12-24)

- **Decision:** retain the strict `AgentOrchestrator.approval_fn` contract as a dedicated boolean protocol: callable signature `approval_fn(tool_name, args, *, tainted=False)`; only the literal singleton `True` grants approval. Do not broaden acceptance to truthy values or dictionaries.
- **Compatibility boundary:** the existing UI bridge `approval_request(payload, cancel_event=None)` remains a separate dictionary protocol (`{"allow": True|False, ...}`). It must not be passed directly as `approval_fn`. A named adapter is required; it must construct the UI payload, call the bridge exactly once, and return `result.get("allow") is True` only when the response is a dictionary. Missing/invalid responses and exceptions fail closed.
- **Required adapter context:** bind the approval request to the active task's cancellation event; cancellation, timeout, UI closure, and callback exceptions must resolve as denial. Do not use a process-global or unrelated task cancellation event.
- **Taint disclosure gate:** the adapter must convey tainted/untrusted-input state in the approval prompt in a visible, unambiguous way before this wiring is accepted. The current inspected `approval_request` path does not demonstrate that it renders a taint warning; do not claim that taint is already surfaced.
- **Runtime ordering remains a separate P1:** callback presence must never be converted into `explicit_consent=True`. `ToolRuntime.execute()` must also reject non-boolean consent values rather than normalizing them with `bool(explicit_consent)`; the current runtime does perform this coercion, so a truthy non-boolean passed directly to the runtime can become consent before the registry's strict `is True` check. The registry must record pending/requested before user response and record granted/denied only after the actual boolean decision. The final authorization must remain bound to the exact descriptor/action and active execution context.
- **Compatibility and ownership:** AgentOrchestrator owns the typed boolean contract; the UI bridge owns interactive presentation and returns its legacy dictionary schema; the adapter owns strict protocol translation and cancellation binding; ToolRuntime/ToolRegistry own final authorization and decision audit. No second PermissionManager or registry is introduced.
- **Acceptance tests required before integration sign-off:** literal True grants; False/None/truthy non-boolean/dict at the typed boundary deny; UI dictionary `{"allow": True}` grants only through the adapter; malformed response/exception/cancel/timeout deny; exactly one UI request; taint warning is visible; audit is pending before response and granted/denied after response; no handler side effect occurs on denial. Existing strict callback tests remain unchanged.
- **Scope of this decision:** architecture contract only. No production wiring is approved by this entry because the current UI bridge's taint presentation and task-scoped cancellation binding are not yet proven in the inspected implementation.

## 05:00 — reject non-boolean ToolRuntime consent (2026-12-24)

- **Task:** `FT/AI-RUNTIME/runtime-consent-type-validation`.
- **Foundation basis:** the 2026-12-24 approval callback adapter decision requires `ToolRuntime.execute()` to reject non-boolean `explicit_consent` values instead of coercing them with `bool()`.
- **Implementation:** `ToolRuntime.execute()` now returns `invalid_consent` unless `type(explicit_consent) is bool`, before emitting a tool-request event or evaluating permissions. Added a regression covering `None`, integer values, string, dictionary and list inputs; all must deny and must not invoke the handler.
- **Files:** `Mike/mike/execution_runtime.py`; `Mike/tests/test_v22_execution_runtime_and_fsm.py`.
- **Code commit:** [`1727789843aa5ab5cb33878e304b8c9d080927f4`](https://github.com/ChillKailh/Mikee/commit/1727789843aa5ab5cb33878e304b8c9d080927f4).
- **Tests:** regression added but not executed; no local checkout or test runner was available in this run. `python tests/run_checks.py`, focused unittest and Ruff were not run.
- **CI:** no push workflow run and no commit status checks were present for the code commit when inspected. The latest available run [`50953989197`](https://github.com/ChillKailh/Mikee/actions/runs/50953989197) targets the earlier SQLite test commit, not this code SHA, and failed on Windows while Linux syntax/Ruff passed. It is not evidence for this change.
- **Review / scope:** diff limited to the runtime input guard and one regression test. No persistence format, registry, permission manager or UI protocol changed; `main` unchanged.
- **Residual risk / next:** this closes only direct non-boolean coercion at the `ToolRuntime.execute()` boundary. It does **not** resolve the separate ordering defect: `AgentOrchestrator.execute_tool_with_runtime()` still derives `runtime_consent=True` from callback presence before `approval_fn` returns. Next, implement the Foundation-approved pending → actual boolean decision → final authorization ordering, with task-scoped cancellation, taint disclosure and exactly-once UI adapter tests. Do not mark approval integration complete until those tests and Windows/Linux CI pass on the same SHA.


## FOUNDATION — post-fix Windows CI result (2026-12-25)

- **Exact code commit tested:** `1727789843aa5ab5cb33878e304b8c9d080927f4` (`fix: reject non-boolean tool consent values`). Current documentation branch HEAD at review time: `b75942b06c76be50dfc61231c248519dcb50f665`; compare `main...mikee-unification-work`: **200 ahead / 0 behind**, merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. GitHub API exposes branch state, not local worktree cleanliness.
- **CI:** [workflow run 51488782168](https://github.com/ChillKailh/Mikee/actions/runs/51488782168), push event for the exact code commit. Linux syntax and Ruff job **passed**. Windows job **failed**: 816 tests, 3 failures; installer build was skipped because required checks failed. The failures were `test_xlsx_create_read_and_edit_with_formulas` (missing `openpyxl` from the installed lock dependencies), `test_worktree_lifecycle_and_diff` (fixture attempted a merge rejected by the `mike/wt-*` guard), and `test_cli_entrypoints_help_exit_cleanly` (`local_doctor.py --help` raised CP1252 `UnicodeEncodeError`). These are the observed failures in the job log; they are not evidence of a regression in the consent guard.
- **Authorization status:** the latest source still contains `runtime_consent = True` when a mutating action has an `approval_fn`. The new strict type guard in `ToolRuntime.execute()` therefore prevents non-boolean coercion but does not fix the upstream synthetic-consent ordering defect. ToolRegistry still records an `authorized=True` decision when passed that synthetic `True`, before the callback result is known. No execution bypass was established; the audit semantic/order defect remains P1.
- **Validation limits:** no CI run or check-runs were found for the current documentation HEAD `b75942b06c76be50dfc61231c248519dcb50f665`; the workflow run above tests the parent code commit, not the current docs HEAD. No local unittest, Ruff, full check suite, live UI approval, or installer build succeeded in this session. No production source changed in this Foundation pass.
- **Next:** (1) Runtime owner: replace callback-presence-derived consent with an explicit pending → user decision → final authorization flow; do not mark pending as authorized in audit. (2) Add regressions for audit state before callback, after allow/deny/exception/cancel, plus no side effect on denial. (3) Quality: fix the three Windows failures without weakening the worktree guard, then run Windows and Linux checks on one exact code SHA and build the installer.


## 05:00 — повторный аудит порядка пользовательского подтверждения (2026-12-25)

- **Исходная точка:** `mikee-unification-work` HEAD `94a9885ebf98664463c7ba058fcb015256e1ca10`; сравнение с `main`: **201 ahead / 0 behind**, merge base `107e243aa67d8b4e4b15030dc6a6b0adcc062d97`. GitHub API подтверждает состояние ветки, но не предоставляет локальное рабочее дерево; его чистота не заявляется.
- **Задача:** продолжить `FT/AI-RUNTIME/runtime-consent-type-validation` в части следующего P1 — убрать синтетическое разрешение до реального решения пользователя.
- **Подтверждённое состояние исходников:** в `Mike/mike/agent_orchestrator.py` `execute_tool_with_runtime()` всё ещё задаёт `runtime_consent = True`, если задан `approval_fn`; затем `ToolRuntime.execute()` выполняет проверку разрешений и вызывает handler, а уже внутри `_dispatch_tool()` вызывается `_authorize()` и фактический callback. Следовательно, audit ToolRegistry может записать `authorized=True` до результата callback. Строгая проверка bool в ToolRuntime не устраняет эту проблему порядка.
- **UI boundary:** `Mike/mike/mike.py::approval_request(payload, cancel_event=None)` уже умеет учитывать переданный cancel event и закрывает запрос при отмене/таймауте, но показанный UI payload содержит `detail` без явного taint-warning. В проверенном `mike.py` не найдено ни одного вызова-конструктора `AgentOrchestrator(...)`; это ограниченная проверка одного файла, не доказательство отсутствия всех возможных точек подключения.
- **Решение по безопасности:** производственную проводку не менять. Foundation-контракт требует одновременно task-scoped cancellation, видимого предупреждения tainted/untrusted input, однократного вызова UI bridge и последовательности pending → фактическое решение → granted/denied. В текущем коде эти условия не доказаны вместе; простая замена `runtime_consent` на `allow_mutations` заблокировала бы callback до его вызова, а перенос callback без адаптера/передачи контекста рискует нарушить exactly-once и отмену. Нужна согласованная точка создания per-task adapter и тестируемая передача результата авторизации без повторного вызова.
- **CI:** точный кодовый SHA `1727789843aa5ab5cb33878e304b8c9d080927f4`, run [51488782168](https://github.com/ChillKailh/Mikee/actions/runs/51488782168), завершился **failure**: Windows unittest — 816 тестов, 3 ошибки; installer build — skipped. Linux syntax и Ruff — **passed**. Windows ошибки: отсутствующий `openpyxl` в установленном lock-наборе; fixture worktree попытался выполнить merge, запрещённый защитой `mike/wt-*`; `local_doctor.py --help` получил CP1252 `UnicodeEncodeError`. Это не доказанная регрессия consent guard. Для текущего документационного HEAD `94a9885...` push/schedule workflow runs и commit status checks отсутствуют.
- **Проверки этого запуска:** GitHub branch API, compare API, свежие roadmap/source files, commit history, workflow runs/jobs и Windows job log изучены. Локальные unittest, `python tests/run_checks.py`, Ruff и live UI approval **не запускались**: checkout/runner в этой сессии недоступен. Незакоммиченные локальные изменения проверить невозможно.
- **Изменения:** только эта запись в Roadmap; производственный код, тесты, схемы сохранения и PermissionManager не изменялись. `main` не затронута.
- **Следующий приоритет:** Foundation/Runtime определить и реализовать task-scoped adapter factory/точку передачи результата, которая сохраняет строгий bool-контракт, cancellation event, видимое taint disclosure и exactly-once. После этого добавить интеграционные проверки pending/granted/denied/exception/cancel/timeout и отсутствия side effect при отказе; получить Windows и Linux CI на одном кодовом SHA.
