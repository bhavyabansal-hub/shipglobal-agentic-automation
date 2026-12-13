# Core contract

> Status: Draft · Owner: core owners (to be named in `.github/CODEOWNERS`)

`src/sgauto/core` is the engine every module uses. It must stay stable for years, so it has a contract.

## 1. What core is (and is not)

| Core IS | Core is NOT |
|---|---|
| Product-agnostic engine: config, guards, browser/sessions, locators, steps, actions, widgets, DB engine, HTTP client, cache, state, waits, events, errors, logging, reporting | A place for ShipGlobal pages, tables, statuses, routes or business rules (those go to `domain`) |
| Imported only as `from sgauto.core import ...` | Something other code reaches into with deep imports |
| Versioned (core version + `CHANGELOG.md` in `src/sgauto/core/`) | Changed casually in a feature PR |

## 2. Public API (re-exported by `sgauto/core/__init__.py`; names final in Phase 1)

| Area | Exports |
|---|---|
| Config | `settings()` (typed, loaded once) |
| Guards | `assert_allowed_host()`, `assert_safe_link()` |
| Browser | `SessionManager`, `AccountPool`, `Navigator`, `BrowserMode` |
| Actors | `BaseActor` |
| Locators | `Fingerprint`, `smart_locator()`, `register_strategy()` |
| Steps | `step` decorator (needs / does / result) |
| Actions | `verified` (click, fill, select, check, upload), `ui_signals` |
| Widgets | date picker, searchable dropdown, hidden select, dialog, carousel, tabs, data table, toast |
| Base classes | `BasePage`, `BaseComponent`, `BaseModel` |
| HTTP | `HttpClient` (API-ready) |
| State | `run_id()`, `unique_name()`, `run_state`, `is_owned_by_run()` |
| Waits | `poll_until()`, `wait_for_cron()` |
| Events | `events` bus + event types |
| Errors | `SafetyViolationError`, `ConfigError`, infra errors, `AppBehaviourError` |
| Constants | timeouts, browsers, tags, suites, confidence, strategy kinds, error codes |

Anything not exported is internal and may change without notice.

## 3. How core is protected

1. No product knowledge → new modules never need core changes.
2. Only `sgauto.core` may be imported from outside (architecture test).
3. import-linter layer contracts fail the build.
4. `CODEOWNERS`: `src/sgauto/core/` needs a core owner's approval.
5. Semantic versioning: patch = fix, minor = new export, major = breaking change.
6. Core unit tests (`tests/unit/core/`) must pass before merge.
7. After v1, `.claude/settings.json` denies Claude Code edits to `src/sgauto/core/**`.

## 4. How to request a core change

1. Is it product-agnostic and needed by more than one module? If not, it belongs in `domain` or the module.
2. Describe: problem, proposed API, why not outside core, impact.
3. A core owner approves the design **before** code.
4. The PR has code + unit tests + changelog + version bump + doc update here.
5. A breaking change migrates every module in the same PR.
