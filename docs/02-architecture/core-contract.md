# Core contract

> Status: **Final** (v5) · Owner: core owners (to be named in `.github/CODEOWNERS`)

`src/sgauto/core` is the engine every module and the agent use. It must stay stable for years, so
it has a contract.

## 1. What core is (and is not)

| Core IS | Core is NOT |
|---|---|
| Product-agnostic engine: config, guards, browser/sessions, observer, locators, steps + checks, skills, help desk, actions, widgets, visual compare, DB engine, HTTP client, cache, state, waits, events, errors, logging, reporting | A place for ShipGlobal pages, tables, statuses, routes or business rules (those go to `domain`) |
| The owner of the **agent hooks** (interfaces the agent implements: `agent-hooks.md`) | Something that imports the agent or Claude |
| Imported only as `from sgauto.core import ...` | Something other code reaches into with deep imports |
| Versioned (core version + `CHANGELOG.md` in `src/sgauto/core/`) | Changed casually in a feature PR |

## 2. Public API (re-exported by `sgauto/core/__init__.py`; exact signatures fixed in Phase 1)

| Area | Exports |
|---|---|
| Config | `settings()` (typed, loaded once) |
| Guards | `assert_allowed_host()`, `assert_safe_link()` |
| Browser | `SessionManager`, `AccountPool`, `Navigator`, `BrowserMode` |
| Observer (H4) | `observe()`, `Observation` |
| Actors | `BaseActor` |
| Locators (H5) | `Fingerprint`, `Scope`, `LocatorSpec`, `name_fingerprints()`, `smart_locator()`, `register_strategy()`, `ElementFingerprint`, `set_fingerprint_sink()` |
| Steps (H1) | `step` decorator (does / needs / result / effect / skill), `Effect`, `Check`, `CheckResult`, check builders (`on_page`, `visible`, `hidden`, `enabled`, `has_text`, `has_value`, `count_is`, `url_matches`, `toast_shown`, `dialog_open`, `dialog_closed`) |
| Skills (H2) | `skills` registry, `SkillSpec` |
| Help desk (H3) | `Assist`, `NoAssist`, `set_assist()`, `Trouble`, `TroubleKind`, `Resolution`, `ResolutionKind`, `AssistContext`, `StepInfo`, `EvidenceRefs`, `Level`, `track_test()` |
| Actions | `verified` (click, fill, select, check, upload; each proves its effect, values never in errors), `ui_signals` (`set_loaders`, `wait_until_idle`, `toasts`, `wait_for_toast`) |
| Widgets | date picker, searchable dropdown, hidden select, dialog, carousel, tabs, data table, toast |
| Visual | `compare_screenshot()` (masks, threshold, baseline path) |
| Base classes | `BasePage`, `BaseComponent`, `DbModel` + `Row` (table models, typed rows), `Route`, `PageSignature`, `register_route()`, `match_route()` (H7) |
| DB | `database()`, `close_database()`, `Database` (`fetch_one`, `fetch_all`, `fetch_value`, `check_read_only`), `DbError` |
| HTTP | `HttpClient` (API-ready) |
| State (H8) | `run_id()`, `worker_id()`, `unique_name()`, `run_state()`, `is_owned_by_run()`, `checkpoint()`, `load_run()` |
| Waits | `poll_until(check, timeout_s=, message=, retry_on=)` (waits for a TRUTHY answer; raises `WaitTimeoutError`), `wait_for_cron()`, `next_cron_slot()`; the only place allowed to sleep |
| Events (H6) | `events` bus + event types |
| Errors (H9) | `SafetyViolationError`, `ConfigError`, infra errors, `AppBehaviourError`, `StepSkippedByHuman` |
| Constants | timeouts, browsers, tags, suites, confidence, levels, strategy kinds, error codes |

Anything not exported is internal and may change without notice.

## 3. How core is protected

1. No product knowledge → new modules never need core changes.
2. Only `sgauto.core` may be imported from outside (architecture test).
3. import-linter layer contracts fail the build.
4. `CODEOWNERS`: `src/sgauto/core/` needs a core owner's approval.
5. Semantic versioning: patch = fix, minor = new export, major = breaking change.
6. Core unit tests (`tests/unit/core/`) must pass before merge.
7. **Lock timing (D-39):** core is `0.x` through Phase 4; it becomes **v1 and locked at the end of
   Phase 5a**, after the first heal works end to end through the hooks. From then on
   `.claude/settings.json` denies Claude Code edits to `src/sgauto/core/**`.

## 4. How to request a core change (after v1)

1. Is it product-agnostic and needed by more than one module (or by the agent)? If not, it belongs
   in `domain`, the module or the agent.
2. Describe: problem, proposed API, why not outside core, impact.
3. A core owner approves the design **before** code; a decision is added to `decisions.md`.
4. The PR has code + unit tests + changelog + version bump + doc update here.
5. A breaking change migrates every module and the agent in the same PR.
