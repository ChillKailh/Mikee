# MIkee: current module map

This map describes the existing application; it is not a migration directive. Names below are based on the current source inventory. Keep modules in place until their behavior is covered by tests and a reviewed extraction plan.

## Runtime boundaries

- **Application entry/lifecycle:** `mike.py`, `core.py`, `background_tasks.py`, `supervisor.py`
- **Desktop UI:** `ui.py`, `ui.html`, `tray.py`, `home.py`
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

## Do not do

- Do not replace the UI with a new framework as part of this refactor.
- Do not delete old code merely because it looks unused; verify references, launch paths, tests and compatibility first.
- Do not move user-data folders or rewrite settings/history/memory formats without an explicit migration plan and backup.
- Do not relax tool approvals, secret filtering, project path restrictions or command validation.
- Do not perform live network, microphone, desktop-control or Windows-only integration tests in this environment.

## CI baseline

The workflow should run when application source or the `Python/` resources directory changes. A workflow path-trigger update is included in this work branch. CI results must be inspected after GitHub starts the new run; a trigger change alone does not establish that checks pass.
