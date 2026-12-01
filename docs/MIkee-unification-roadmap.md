# MIkee Unification Roadmap

Status: initial planning commit, 2026-12-01  
Base: `main` at `db0bac91034f3506c130e5150096a49a171a7ebe`  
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
- **Phase 1 — Architecture contracts: in progress.** `service_lifecycle.py` now owns shared-deadline thread joins, app/core worker startup rollback, ordered shutdown rollback, and cancellable restart-after-idle coordination. Core services that could not stop within the shutdown timeout are restarted only after all old workers exit; repeated shutdown cancels the pending reaper. Shutdown now stops Telegram intake first, drains registered task dispatch, stops the CodeSession worker, and only then stops voice/core services. A tracked worker may be excluded from its own join only for controlled shutdown; all other tasks are still awaited. Tests cover generation transitions, cancellation, reaper deduplication, task-registry self-shutdown, partial startup failures, ordered shutdown, timeout rollback, and exception rollback. Voice shutdown/resume is tested with mocked mic/speech workers; no live audio is used in CI. The top-level import scan found no confirmed direct cycles; deferred runtime links remain.
- **Phase 2 — Core and AI runtime: in progress.** The Ollama HTTP transport is centralized in `local_llm.py`: `/api/chat` and `/api/tags` are the only direct local API endpoints found in a static scan of all 53 Python modules. `usage.py` consumes `local_llm.list_models()` rather than opening its own HTTP request. `config.OLLAMA_MODELS` is the authoritative profile dictionary and legacy `config.MODELS` is an alias to the same object. Profile routing still uses the shared fast/default/deep registry. Separate context fallbacks remain in place pending their own compatibility audit. Three pure helper groups have also been moved out of `mike.py`:
  - `recurrence.py`: recurring schedule phrase parsing.
  - `text_utils.py`: text normalization and yes/no confirmation helpers.
  - `command_parser.py`: splitting compound commands and normalizing command verbs; it only parses and does not execute tools.
  The previous names remain available as aliases in `mike.py`, so current call sites keep their interface.
- **CI: verified on the work branch.** At commit `014d6843737b851c4718abb5a0cbe9f005fd1bf5`, the Windows check completed with 382 tests and 0 failures; Linux syntax and Ruff checks also passed. Run: https://github.com/ChillKailh/Mikee/actions/runs/46614827943
- **Phase 3 — UI and voice: in progress.** A bridge contract test now verifies every `api().method` referenced by `ui.html` exists on `ui.Api`, and covers asynchronous dispatch, settings error normalization, and HTTP(S)-only URL opening. Full Windows UI/overlay interaction and live Jarvis playback still require a controlled run on the user's PC.
- **CI: verified on the work branch.** The current passing result will be recorded after the latest commit finishes its Windows and Linux jobs; previous runs have passed 384 tests with 0 failures.
- **Main branch: unchanged.** All current work remains on `mikee-unification-work`; no merge has been performed.
- **Runtime limitation:** this CI result is not a live launch/test on the user's Windows machine. UI, microphone, Jarvis playback, Ollama availability, installer and shutdown behavior still require a later controlled Windows validation.
