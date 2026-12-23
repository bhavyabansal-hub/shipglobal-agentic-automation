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
| Config | `settings()` (typed, loaded once); `read_yaml(path)` (the only config YAML reader: errors never quote the file); `RESERVED_MARKERS`; `settings().panels`, `settings().panel_url(name)` and `settings().apis`, `settings().api_url(name)` (panels, APIs and their URLs from `root.yaml`, D-54 / D-56; hosts off `staging_domain` = `SafetyViolationError`); actors with their test accounts from `root.yaml` (D-56); `SessionManager.open(..., login_path=)` takes the login page from the module's routes |
| Guards | `assert_allowed_host()`, `assert_safe_link()` |
| Browser | `SessionManager` (`open(actor, login=, is_logged_in=, is_logged_out=, login_path=)`: waits for one clear sign, D-64), `sessions()`, `close_sessions()` (pytest session end), `AccountPool`, `Navigator`, `BrowserMode` |
| Observer (H4) | `observe()`, `Observation`; `stays_on_staging()` (wraps each UI test: leaving staging during it = `SafetyViolationError` at its end) |
| Actors | `BaseActor` |
| Locators (H5) | `Fingerprint`, `Scope` (`literal=True`: run-time product text, never a `{placeholder}` template), `LocatorSpec`, `name_fingerprints()`, `smart_locator()`, `register_strategy()`, `ElementFingerprint`, `set_fingerprint_sink()` |
| Steps (H1) | `step` decorator (does / needs / result / effect / skill), `Effect`, `Check`, `CheckResult`, check builders (`on_page`, `visible`, `hidden`, `enabled`, `has_text`, `has_value`, `has_attribute`, `count_is`, `url_matches`, `toast_shown` (only a toast new since the action counts), `dialog_open`, `dialog_closed`); `Check.before_action(page)` hook, called just before the action a check proves. `Check.after_action(page)` once that action was judged (also on failure): event checks forget their memory. A result that cannot be judged = `ActionNotVerifiedError` (broken), a sure no = `ResultNotMetError` |
| Skills (H2) | `skills` registry, `SkillSpec` |
| Help desk (H3) | `Assist`, `NoAssist`, `set_assist()`, `Trouble`, `TroubleKind`, `Resolution`, `ResolutionKind`, `AssistContext`, `StepInfo`, `EvidenceRefs`, `Level`, `track_test()` |
| Actions | `verified` (click, press (a key on an element, `expect=` required, never sent twice), fill, select (`visible=False` for hidden selects), check, upload; each proves its effect, values never in errors), `ui_signals` (`set_loaders`, `wait_until_idle`, `toasts`); a toast is proven by `click(expect=toast_shown(...))` |
| Widgets | `widgets` module: `searchable_dropdown`, `hidden_select`, `set_date`, `open_tab`, `close_dialog`, `press_escape` (refused where Escape loses data), `find_row` (table with paging; `next_page=` required (`None` = one page, on purpose); `loaded=` required: the module's proof the table finished loading, "not on this page" is never decided from timing; `RowNotFoundError` only when the row is proven not there: never on two Next buttons, unread pages after `max_pages`, or rows it cannot read), `show_slide` (carousel, `carousel=` scope) |
| Visual | `compare_screenshot()` → `VisualResult` (CSS masks, threshold, pixel tolerance; baselines `test_data/baselines/<browser>/`, made and compared on Linux (Docker) only, D-40, rewritten only in a `SG_UPDATE_BASELINES=true` run; a missing baseline raises ConfigError) |
| Redaction | `redact()`, `add_secret()` (a value learned at run time, e.g. a login token) |
| Reporting | `RunReport` (counts, exit code (nothing ran = 2), junit.xml / report.html / summary.md / results.json / bugs.md; constructor outcomes redacted like `add()`), `TestOutcome` (+ `layer`), `outcome()`, `classify()` (failure classifier; an AssertionError is "app wrong" only when a test or the ui / domain / api layer raised it: Playwright's `expect()` (banned), our framework's or a library's own asserts = broken), `bug_report()`, `BugRegister` (D-59: every app bug across runs, `BUGS.md` + `register.json`, under an OS lock). No known bugs (D-58): only passed / healed count, `pytest.xfail` = broken |
| Base classes | `BasePage`, `BaseComponent`, `DbModel` + `Row` (table models, typed rows), `Route`, `PageSignature`, `register_route()`, `match_route()` (H7) |
| DB | `database()`, `close_database()`, `Database` (`fetch_one`, `fetch_all`, `fetch_value`, `check_read_only`), `DbError` |
| HTTP | `HttpClient` (get/post/put/patch/delete; `expect=` REQUIRED, `HTTPStatus` only: any other status = `UnexpectedStatusError`, an app bug; host guard on requests and redirects, redacted `exchanges`), `BearerAuth` (login given by the caller, refresh once on 401), `HttpResponse`, `HttpExchange` |
| State (H8) | `run_id()`, `worker_id()`, `unique_name()`, `run_state()`, `is_owned_by_run()`, `checkpoint()`, `load_run()` |
| Waits | `poll_until(check, timeout_s=, message=, retry_on=)` (waits for a TRUTHY answer; raises `WaitTimeoutError`), `wait_for_cron()`, `next_cron_slot()`; the only place allowed to sleep |
| Events (H6) | `events` bus + event types |
| Config | `settings().timing` = `defaults.timing_ms` (how the framework waits and looks); `sgauto.core` `seconds()` / `ms()` and the unit constants (`MS_PER_S`, `S_PER_H`, `JSON_INDENT` ...) |
| Errors (H9) | `SafetyViolationError`, `ConfigError`, infra errors (incl. `HttpError` SG109: no answer), `ResultNotMetError` + `RowNotFoundError` SG201 (a proven missing row judges the app), `AppBehaviourError` + `UnexpectedStatusError` SG301 (an API's wrong status) + `UnexpectedBodyError` SG302 (an API body that is not JSON; when the call was redirected to another page, e.g. a login page, it is `SessionExpiredError`: our session); a call that `expect=`s 401 is never logged in again; a staging gateway's 502 / 503 / 504 is `HttpError` (infra), `StepSkippedByHuman` |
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
