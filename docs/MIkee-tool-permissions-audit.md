# Mikee — аудит границ разрешений инструментов

Дата аудита: 2026-12-01  
Рабочая ветка: `mikee-unification-work`  
Основание: статический обзор исходников и существующих unit/regression tests. Это не live-тест UI, аудио или действия Windows.

## Резюме

Mikee уже имеет несколько отдельных защитных контуров, но **единого реестра инструментов и общей модели разрешений ещё нет**. У разных подсистем свои правила: локальный Code Agent показывает карточки разрешений, screen-agent использует риск-эвристику и подтверждения, MCP имеет отдельную read-only политику, а локальные Plugins и Skills считаются доверенными расширениями, выбранными/созданными пользователем.

Не следует объединять их одной большой заменой. Миграция должна сохранять пользовательские сценарии и переводить каждый инструмент через адаптер, с тестами на старые и новые контракты.

## Инвентаризация текущих контуров

| Подсистема | Текущая граница доверия | Проверки/защиты | Ограничение |
|---|---|---|---|
| Built-in команды | Команды пользователя, распознавание и диспетчеризация в Mike | Отдельные подтверждения/ограничения для опасных операций | Правила и подтверждения распределены по маршрутизатору |
| Code Agent | Работа в выбранном проекте; выполнение команды/редактирование | Проверка пути, запрет symlink/junction и чувствительных файлов; shell без shell-chain, лимиты/таймаут/cancel; карточка подтверждения | Запущенная с разрешения команда всё равно имеет OS-права пользователя; подтверждения и инструменты не представлены общей capability-моделью |
| Screen Agent | Визуальный агент действует по пользовательской задаче | Ограничение шагов, отмена, подтверждение рискованных шагов, запрет ввода секретов/паролей | Риск определяется эвристикой по задаче, шагу и target; эвристика не заменяет общей policy |
| MCP | Пользователь выбирает серверы/инструменты; имя инструмента и его схема — недоверенные данные | HTTPS для удалённых серверов; DNS/IP проверка и закрепление проверенного IP; секреты DPAPI references; явный `readonly_tools`; auto-approval только по консервативной эвристике; подтверждение иных вызовов; ограничение/обёртка output | `readonly_tools` — явная настройка доверия пользователя; эвристика по имени не гарантирует семантику реального инструмента |
| Plugins | Файлы в локальной папке пользователя | Ограничение размера, проверка triggers/regex, защита от ссылок, Python-плагин в worker subprocess с timeout | Local plugin scripts считаются доверенными; PowerShell-плагины выполняются напрямую с полномочиями пользователя; единой карточки подтверждения на каждый запуск нет |
| Skills | Сценарии, сохранённые/импортированные пользователем | Schema validation, безопасный slug/path, ограничение размера, atomic save, self-recursion limit; generated skill preview перед сохранением | Сохранённый сценарий может запускать команды, PowerShell, plugins и keyboard actions по триггеру/расписанию; сохранение — это доверенная настройка |
| UI / Desktop API | Локальный pywebview bridge и кнопки интерфейса | Backend dispatch проверяет поддерживаемые action kinds; URL opening ограничен HTTP(S); файл не запускается из `open_path`; settings валидируются | Это локальная доверенная UI-граница, не общий permission registry; пользовательские действия могут напрямую менять окна/настройки/сценарии |

## Уже проверено тестами

- MCP auto-approval: чувствительные credential/API/account/finance/personal-data имена требуют подтверждения; смешанные/изменяющие операции блокируются от автоматического разрешения.
- MCP allowlist: malformed/missing file fail-closed; filtering; sorted/deduplicated atomic writes; failure preserves old file and removes temp; concurrent additions tested.
- MCP configuration/network: local vs remote HTTP policy; secret-reference validation; URL credentials/query/fragment/private/local hosts; DNS private/mixed/empty/failure; origin pinning and IP failover tests.
- Code Agent: project-path boundaries, sensitive file guard, command parsing and cancellation, approvals and import compatibility are covered in the existing regression suite.
- Screen Agent: secret-input refusal and risky action confirmation logic have regression tests.
- Skills/Plugins: schema/path/regex/size/timeout behavior is covered in existing tests.
- UI bridge: JS method contract, dispatch callback behavior, settings error normalization, HTTP(S) URL opening and shutdown-task registration have tests.
- Data migration: no-overwrite copying, one-time markers, symlink/junction rejection, bundled data seeding, and expert registry merge are already covered.

Latest CI evidence at audit time: run **46682991674 SUCCESS**, Windows **485 tests, 0 failures**, Linux syntax and Ruff passed; diagnostic artifact inspected.  
Link: https://github.com/ChillKailh/Mikee/actions/runs/46682991674

## Risks / what is not claimed

1. **No unified registry yet.** The current permission surfaces are distributed and can drift.
2. **User-approved subprocesses are not sandboxed.** They can access resources permitted by the Windows user account; confirmation is not isolation.
3. **Local scripts are trusted code.** Plugins and saved skills can be powerful. The UI warns on generated script/keyboard skills, but the trust model remains user-managed.
4. **Risk heuristics are imperfect.** Screen-agent and name-based MCP checks are defensive layers, not formal proofs of safety.
5. **Explicit read-only configuration is a trust decision.** A server may label a tool read-only even if its real behavior is not.
6. **Live machine validation is pending.** Windows UI, mic/audio, Jarvis, Ollama, installer, shutdown and real integrations were not exercised in this CI pass.

## Recommended incremental implementation

### A. Contract only (first)
Define a small internal descriptor without changing behavior:
- stable tool id and display title;
- owning subsystem and trust origin;
- read/write classification and risk tags;
- argument/result schema and output size limit;
- whether confirmation is required and which UI owns it;
- cancellation/timeout/lifecycle contract;
- executable callback, isolated from the descriptor.

Write tests for descriptor validation and policy decision matrix.

### B. Registry and policy
Build a registry that only *routes* tools and centralizes decision logic. It must not auto-grant existing local Plugins/Skills merely because they are registered. Trust levels should be explicit and separate: built-in, project agent, screen, MCP, user-local extension. A denial must fail closed.

### C. Migrate one surface at a time
1. MCP adapter first (already has structured tool metadata and strong tests).
2. Code Agent adapter (keep existing approval-card payload and project-path protections).
3. Built-ins/UI actions with explicit safe/risky classification.
4. Plugins and Skills as explicitly user-trusted extension capability; never silently upgrade their trust.
5. Screen Agent only after per-step confirmation semantics are represented and tested.

### D. Compatibility and release gates
- Contract tests prove existing tool names and callbacks remain compatible.
- Decision matrix tests cover safe-read, mutating, sensitive, unknown and malformed calls.
- Shutdown/cancel tests ensure no tool keeps running after Mike exits.
- No destructive migration; no credential export; no main-branch merge without review.
- Keep CI green on Windows and static checks; live Windows validation remains separate.

## Status

The metadata contract is implemented in `Mike/mike/tool_registry.py` and tested in `Mike/tests/test_tool_registry.py`. It validates stable ids, origin/effect metadata, explicit read-only auto-approval eligibility, duplicate registration, immutable snapshots, and fail-closed unknown-tool decisions. The first narrow runtime adapter now registers Code Agent request-local tools and checks read-tool decisions through the registry; write/system tools remain subject to the existing approval/mode logic. MCP read auto-approval also uses the descriptor policy after the existing name heuristic. CI validation of this Code Agent adapter is pending. The next step is a narrow adapter migration only after the descriptor/policy contract is green.


## Registry adapter validation checkpoint — Code Agent

- **CI run 46684942439 SUCCESS** on commit `2e189c20bcca1cbd0a6f5128d37cef4a6d03b9e5`: Windows **502 tests, 0 failures**; Linux syntax and Ruff passed; diagnostic artifact inspected. Link: https://github.com/ChillKailh/Mikee/actions/runs/46684942439.
- The Code Agent's per-request tool inventory is now represented by descriptors and checked at dispatch: unregistered names fail closed; read tools must pass the descriptor read policy; write and system tools continue to follow existing confirmation and selected-mode rules.
- This adapter intentionally leaves user-selected `acceptEdits` behavior separate from registry auto-approval. A shell/program command remains individually confirmed.


## Registry concurrency tests

Two additional regression tests cover concurrent unique registrations and concurrent attempts to register the same identifier. The contract is that unique registrations are all preserved, and a duplicate race admits exactly one registration; these are exercised in CI.


## Registry prototype and adapters (update 2026-12-01)

- Mike/mike/tool_registry.py is an immutable metadata contract with validated IDs, origins/effects, explicit auto-approval flags, fail-closed decisions for unknown/unconfigured tools, and thread-safe registry operations. It does not execute handlers.
- Current narrow adapters: MCP read-candidate approval goes through a descriptor decision; Code Agent builds a request-local inventory and checks dispatch registration, with read descriptors eligible for explicit auto-approval and write/system/sensitive actions remaining confirmation/mode-gated.
- Allowed explicit auto-approval origins are builtin, MCP and Code Agent; it is constrained to non-sensitive read effects. Plugins, Skills, Desktop and Screen Agent are not permitted to self-opt into automatic approval.
- Regression tests now include concurrent distinct registration and duplicate-registration race behavior. Final CI run 46686933068 passed 504 Windows tests (0 failures) and Linux syntax/Ruff; its diagnostic artifact was inspected.
- These adapters are incremental. No claim is made that every action now flows through the shared registry or that subprocess execution is sandboxed.


## Descriptor input hardening — CI verified (2026-12-01)

Tool metadata title/description fields now reject control characters. Titles are single-line; descriptions allow newline/tab only among control characters. Regression coverage includes NUL, other controls and valid description formatting. CI run 46687625109 passed 505 Windows tests with zero failures, plus Linux syntax and Ruff; diagnostic checks.log was inspected.


## Screen Agent sensitive-input guard update (2026-12-01)

The typing refusal now recognizes additional credential/payment/security labels: passcode, credit card, bank account, security/access/authentication/backup codes, recovery phrase and private key, as well as password/PIN/CVV/OTP/2FA/seed. Tests include these labels and ordinary-text non-refusal. CI run 46688205663 passed 506 Windows tests with zero failures and Linux syntax/Ruff; diagnostics inspected. This remains a defensive text heuristic, not semantic guarantee or screen-wide secret detection.


## Shared sensitive-text sanitizer extension (2026-12-01)

The common sanitizer redacts more credential/security/payment field names when a value follows. Added unit coverage for PIN, Credit Card Number, Bank Account, Security Code, Recovery Phrase, Private Key and Backup Code, plus a normal-text preservation case. CI run 46688782566 passed 508 Windows tests with zero failures and Linux syntax/Ruff; diagnostic artifact inspected. It is still pattern-based and should not be treated as perfect secret detection.


## Screen Agent risky-action confirmation additions (2026-12-01)

Risk classification now recognizes English transfer/withdraw/cancel/refund/account closure/account deletion/revoke wording. Regression tests assert those labels require confirmation while ordinary article opening remains unconfirmed. CI run 46689521063 passed 509 Windows tests with zero failures and Linux syntax/Ruff; diagnostics inspected. Text matching remains heuristic.


## MCP personal-data auto-read boundary (2026-12-01)

Additional negative cases assert that read-like verbs cannot auto-approve tools referencing profiles, contacts, accounts, customer email, personal data, phone, address or PII. CI run 46690101211 passed 509 Windows tests with zero failures and Linux syntax/Ruff; diagnostics inspected.


## Bilingual risky-action confirmation update (2026-12-01)

Confirmation classification now includes Russian phrases for cancel/refund/close-account/revoke-access as well as English labels. The test-source syntax issue in an intermediate commit was fixed; final CI run 46690925327 passed 509 Windows tests with zero failures and Linux syntax/Ruff; diagnostics inspected.


## Project-path credential regression expansion (2026-12-01)

New path-guard regression inputs include .envrc/.env.local, credentials.toml, id_ed25519, service_account.json, application_default_credentials.json and terraform.tfstate. Existing refusal logic remains unchanged; CI run 46691572283 passed 509 Windows tests with zero failures and Linux syntax/Ruff; diagnostics inspected.


## Registry auto-approval defense-in-depth (2026-12-01)

The origin allowlist is now a named constant and is checked both when constructing descriptors and when evaluating decisions. Added tests for builtin/MCP/Code Agent permitted origin behavior. CI run 46692143204 passed 510 Windows tests with zero failures and Linux syntax/Ruff; diagnostics inspected.


## Conditional Code Agent skill-read inventory (2026-12-01)

Regression test now verifies load_skill metadata only when a skill catalog exists; no tool is fabricated for an empty inventory. The initial overly broad test was corrected after CI failure. Final CI run 46693296802 passed 511 Windows tests with zero failures and Linux syntax/Ruff; diagnostics inspected.


## Consolidated permission audit checkpoint (2026-12-01)

- Latest CI run 46693296802 passed 511 Windows tests, zero failures, and Linux syntax/Ruff; diagnostics inspected. Latest validated code commit: 2d6a7a1191d869ad9c0eeaeca2ecc6bcf0e4de86.
- Current branch compare: 274 ahead/0 behind; 42 changed files; main remains db0bac91034f3506c130e5150096a49a171a7ebe. Work is not merged.
- Additional test coverage this session includes registry thread races, descriptor metadata controls, explicit origin-gating, conditional skill reads, personal-data name blocks, sensitive credential-label redaction, bilingual Screen Agent secret/risk terms, and expanded project credential-file paths.
- Remaining architecture work and real-machine validation are still required; this prototype/audit does not assert universal registry enforcement or subprocess sandboxing.


## Credential path hardening checkpoint (2026-12-01)

- Path denylist now includes common OAuth/auth JSON files, vault-token files and secret YAML/TOML files; sensitive directories include `.secrets`, `secrets`, and `vault`.
- Added regression coverage for case variants and credential-file/directory families. Intermediate malformed test-source commits failed CI and were diagnosed; `test_mike.py` was restored from the prior green commit and the intended tests reapplied. Final run 46694906843 succeeded: Windows 511 tests, zero failures; Linux syntax/Ruff passed; artifact diagnostics inspected. https://github.com/ChillKailh/Mikee/actions/runs/46694906843
- Code checkpoint `e4cee3cab501590c69753aa30574af3f530b88ed`, branch 282 ahead/0 behind, 42 changed files, main unchanged. This is a path-based heuristic denylist, not a substitute for secret scanning or a sandbox.


## MCP sensitive identity/location and allowlist persistence hardening (2026-12-01)

- Sensitive tool-name filter covers identity and location data and mixed English/Russian forms. Composite checks catch social-security, national-ID, and mixed-language birth-date terms while avoiding false positives for public security advisories, social feeds, national parks, birth-rate statistics and public API documentation.
- Allowlist file load fails closed on malformed persisted entries and enforces count/name/file-size caps (5 MiB) before JSON parsing. Atomic persistence remains.
- CI run 46697973887 passed **514 Windows tests, 0 failures**; Linux syntax/Ruff passed; diagnostic artifact inspected. Code commit `7fd931277cfa080fe3d043c0168e40f52d7afb5d`; branch 314 ahead/0 behind, 42 files; main unchanged.


## Shared sanitizer: identity/location field coverage (2026-12-01)

The shared sensitive-text sanitizer now masks named passport, national ID, SSN, tax ID, birth date, driver's license, address, location and GPS/coordinates fields in addition to prior credentials, phone/email and key material. Regression tests added. CI run 46698700192: 514 Windows tests, zero failures; Linux syntax/Ruff passed; artifact inspected. Code commit `98b0e20edd0b46bea80e2314f98fa21331409946`; branch 317 ahead/0 behind, 42 files, main unchanged.


## Project memory and Skill PII refusal regressions (2026-12-01)

- Regression tests confirm passport/SSN/date-of-birth/home-address/GPS/tax-ID facts are refused by project memory approval and project Skill creation. CI run 46699559041 succeeded: 514 Windows tests, 0 failures; Linux syntax/Ruff passed; diagnostics inspected. Validated code commit `be52175a0ca2bc5f2a5ffec05ad8852c49b215ab`; branch 322 ahead/0 behind, 42 files; main unchanged.
