# MIkee: current module map

This map describes the existing application; it is not a migration directive. Names below are based on the current source inventory. Keep modules in place until their behavior is covered by tests and a reviewed extraction plan.

## Runtime boundaries

- **Application entry/lifecycle:** `mike.py`, `core.py`, `background_tasks.py`, `service_lifecycle.py`, `supervisor.py`
- **Desktop UI:** `ui.py`, `ui.html`, `tray.py`, `home.py`. `ui.Api` is the Python side of the `window.pywebview.api` contract; `TestUIBridgeContract` compares JavaScript API calls against the Python surface and exercises key dispatch/validation paths.
- **AI and local models:** `brain.py`, `local_llm.py`, `router.py`, `config.py`, `settings.py`
- **Voice:** `stt.py`, `vad_gate.py`, `tts.py`, `voice.py` (where present; verify exact active entry points before extraction)
- **Agents and code mode:** `agent.py`, `agent_extensions.py`, `code_agent.py`, `local_code.py`, `local_research.py`
- **Tools and integrations:** `builtin.py`, `web_tools.py`, `mcp_connectors.py`, `plugins.py`, `plugin_runner.py`, `skills.py`, `desktop.py`, `pc.py`, `commands_pc.py`, `apps.py), `macros.py`
- **Knowledge and personalization:** `knowledge.py`, `experts.py`, `learning.py`, `diary.py`, `handnotes.py`
- **External services/background:** `telegram_bot.py`, `background_tasks.py`, `conditions.py`, `usage.py`
- **Paths and secrets:** `paths.py`, `secret_store.py`

Some names may have changed or may not be present in every revision; validate against the branch tree before moving code.

## Refactor order (low-risk)

1. Add tests around public interfaces and lifecycle before moving modules.
2. Extract cohesive helpers/services from the central entry file, one responsibility at a time.
3. Preserve current UI bridge names and callback contracts; add contract tests.
4. Keep Ollama client and model configuration centralized; preserve cancellation and streaming.
5. Preserve permission/approval boundaries for tools, desktop actions and local commands.
6. Keep user data paths and migration logic stable; any migration must be backed up and additive.
7. Update imports, packaging, docs and tests in the same small change.

## Extracted pure helpers

The following helpers have been separated from `mike.py` and are intentionally side-effect free:

- `recurrence.py` — `RECUR_DAYS` and `parse_recurring` for recurring schedule phrases.
- `text_utils.py` — `norm`, `YES`, `NO`, `is_yes` and `is_no` for text normalization and confirmation phrases.
- `command_parser.py` — `COMPOUND_VERBS`, `NO_SPLIT`, `WRITE_TO_APP`, `split_compound`, `VERBS` and `canonical_verbs` for parsing and normalizing command text. It only parses; execution remains in the entry point.

`mike.py` currently re-exports these names as aliases to preserve its existing caller contract. Keep that compatibility layer until all references have been migrated and verified.

## Import and lifecycle review (2026-12-01)

### Import graph

- A static scan of the root-level application modules found **no confirmed direct cycle among top-level imports**. This is a source-level scan, not proof against every dynamic import path.
- The former deferred `local_code.py` ↔ `agent_extensions.py` link is now one-way: both use the independent `sensitive_text.py` sanitizer, and `local_code.py` keeps its old `_redact_sensitive_lines` and `SENSITIVE_TEXT` names as compatibility aliases. `agent_extensions.py` no longer calls back into `local_code.py`; a subprocess contract verifies that both modules import cleanly in either order.
- Other function-local imports connect `brain` with `core`/MCP, `settings` with secrets/MCP/audio, and MCP/tool execution with the model and web layers. Keep these lazy imports in place until their startup and error-handling contracts are tested.

### State and worker ownership

- `core.py` owns the shared UI instance, conversation `state`, `busy` lock and cancellation event.
- `local_llm.py` owns the shared model-request gate; keep the single serialization point.
- `mike.py` owns the ordered orchestration of core/app service groups, restoration, shutdown and restart; `service_lifecycle.py` supplies tested worker-generation primitives and cancellable restart-after-idle coordination. The idle reaper is a single shared waiter; repeated cancellation/recovery updates its pending callback instead of creating parallel join threads. `background_tasks.py` owns the long-task registry, including text, dictation, quick-chat, and synchronous-result UI actions such as AI-assisted skill creation. Lifecycle shutdown may exclude its own registered caller from joining, but still waits for every other task. Shutdown closes Telegram intake before task dispatch, then waits for TaskRegistry work and CodeSession before stopping voice/core services. Voice-triggered exit is handed to a separate lifecycle control thread after the final TTS reply, so the wake worker can return before it is joined; compound commands stop at exit.
- `voice.py` owns speech worker shutdown and thread tracking; `tts.py` separately owns voice warm-cache lifecycle.
- Telegram has its own worker-generation and queue lifecycle, and already has focused tests.

These are different ownership domains, not duplicate registries to merge automatically. In particular, preserve the current shutdown order and rollback behavior until tests prove it can be changed.

### Test coverage and next gate

- `background_tasks.TaskRegistry` and its wait/restore, exclusive-operation and replacement helpers have focused unit coverage.
- Telegram worker start/stop/restart and stale-generation behavior have focused tests.
- The helper contracts, UI bridge surface, and voice shutdown/resume behavior are covered without importing/running `mike.py` or activating a microphone. Shutdown ordering and voice-triggered handoff are guarded by source-level contract tests; full live application start/stop still requires a controlled run on the user's machine.
- The Ollama transport/profile audit is complete at source level. Remaining AI-runtime work should preserve the separate assistant/code fallback budgets and the task-specific research budgets; avoid unifying them without a measured compatibility test.
- Next safe step: continue the agent/tool ownership audit across `plugins.py`, `plugin_runner.py`, `agent_extensions.py`, built-in tools and desktop actions. Define the shared permission contract only after mapping the distinct execution and confirmation paths; keep MCP, explicit server read-only declarations and permanent user allowlists as separately testable inputs.

## Service lifecycle extraction (2026-12-01)

- Added `service_lifecycle.py`, a side-effect-free helper for joining, starting and stopping existing service worker groups.
- Core/app service startup delegates to separate helpers that preserve the two original policies: reuse live app workers by name, or refuse to duplicate a live core generation. Partial startup failures signal stop and retain only workers still alive after cleanup.
- Core/app service stop paths delegate thread joining against one shared deadline; the caller thread is never joined.
- The ordered application shutdown sequence closes registered task dispatch, stops CodeSession, and then waits for lecture, home, core and app services. The first failure stops later steps, restores background services once, and returns the failing step; exceptions restore and then propagate.
- `RestartWhenIdle` uses one shared reaper, accepts worker groups added during an active wait, cancels stale callbacks and rechecks the pending worker set before declaring the group idle.
- Tests cover shared timeout budgeting, never joining the current worker, reusable/generation startup, partial startup rollback, ordered shutdown, timeout rollback and exception rollback.
- Voice shutdown/resume contracts are covered by mocked tests for both shutdown events, wake-dependent microphone restart, waiting for speech workers before mic close, and mic close errors. Tests do not start a live audio device.

## Ollama transport and model profile audit (2026-12-01)

- Static scan of all 53 `Mike/mike/*.py` modules found the only direct local Ollama HTTP calls in `local_llm.py`: `POST /api/chat` and bounded `GET /api/tags`. No `/api/generate` use or other direct Ollama URL/open calls were found.
- `usage.py` now calls `local_llm.list_models()`; it no longer constructs an Ollama URL or performs its own HTTP/JSON parsing. The client owns timeout validation, bounded response reads, JSON validation and network error conversion.
- `brain.py`, MCP/code/research paths continue to route generation through `local_llm.chat()`; the model gate remains the single serialization point for generation. The small `/api/tags` metadata request intentionally does not hold that generation lock.
- `config.OLLAMA_MODELS` is the authoritative fast/default/deep registry. `config.MODELS` is now an alias to the same dictionary object, preserving old call sites without a copy that could drift. A unit test asserts object identity and usage-profile mapping.
- `features.py` has an independent network request for Open-Meteo weather/geocoding; it is not an Ollama transport.
- Context budgets are intentionally layered: `OLLAMA_CONTEXT_BY_LEVEL` covers fast/default/deep profiles; `OLLAMA_CONTEXT` is the shared general and Vision fallback; `CODE_OLLAMA_CONTEXT` is the separate code-mode fallback. Both Vision call paths now read the shared setting. `local_research.py` keeps stage-specific budgets (larger for planning/retrieval, smaller for synthesis) to control the context footprint.

## MCP approval policy review (2026-12-01)

- `integration_policy.py` contains a conservative name heuristic for auto-approving clearly read-only integration actions. The full action name is tokenized; any mutation, execution, sharing, configuration, or sensitive-access token (including simple plurals) requires confirmation. Explicit per-server `readonly_tools` and the user's permanent allowlist remain separate mechanisms. Permanent allowlist updates serialize the read-modify-write transaction, use a same-directory temporary file and atomic replacement; a storage failure keeps the choice session-only and leaves the previous file intact. `config.INTEGRATION_READONLY` is retained only as a legacy hint, not the authorization gate.

## Do not do

- Do not replace the UI with a new framework as part of this refactor.
- Do not delete old code merely because it looks unused; verify references, launch paths, tests and compatibility first.
- Do not move user-data folders or rewrite settings/history/memory formats without an explicit migration plan and backup.
- Do not relax tool approvals, secret filtering, project path restrictions or command validation.
- Do not perform live network, microphone, desktop-control or Windows-only integration tests in this environment.

## CI baseline

The workflow should run when application source or the `Python/` resources directory changes. A workflow path-trigger update is included in this work branch. CI results must be inspected after GitHub starts the new run; a trigger change alone does not establish that checks pass.
