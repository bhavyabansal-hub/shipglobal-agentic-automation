# Core changelog

Core is `0.x` until the end of Phase 5a, then v1 and locked (D-39). Newest first.

## 0.5.3 (2026-12-17, mypy strict clean)
- First mypy `--strict` run: 34 errors fixed, no behaviour change. `poll_until` is typed so a
  check answering `None` for "not yet" returns the real type; `RouteLike.name` is read-only;
  `AllOf` / `AnyOf` parts typed; event fields passed as typed dicts; a skill's effect is read
  through `_effect_of` (never assumed READ_ONLY); pymysql connection protocol matches the stubs.
- import-linter: all contracts kept.

## 0.5.2 (2026-12-17, second code review fixes)
- Safety stops are never hidden: a `SafetyViolationError` raised while the agent helps goes up
  unchanged (`assist.ask`), the page is checked for staging after every answer, and the retry of
  a verified action only catches healable `InfraError`s.
- Every skill step needs `effect=` (also page steps with `skill=True`); nothing is assumed
  `READ_ONLY`. The architecture check covers `skill=True` steps too.
- `click(expect=...)`: if `expect` already holds before the click, the page must also react.
- `~has_text` / `~has_value` / `~enabled` no longer pass when the element is missing (unknown).
- No double submit after an error raised after the click was sent: actions build their probe
  before acting (`Act` returns `(probe, do)`). A "page reacted" probe is not trusted after the
  agent touched the page, and a click that happened without `expect=` is never retried.

## 0.5.1 (2026-12-17, code review fixes)
- Checks never pass on a guess: `CheckResult.unknown` (several matches, region not unique, page
  changing); `~check`, `hidden()`, `count_is()` treat unknown as not ok; `locators.probe()`,
  `UNKNOWN`.
- A `{placeholder}` without a value fails at once (`ConfigError`), never searched as text.
- Clicks: before acting again after "effect not seen", the effect is checked once more (no double
  submit); "the page reacted" ignores changes made before the click, style/class changes, and on
  a page that changes by itself only URL / tab / dialog count (error hint: pass `expect=`).
- An agent candidate that cannot be built is rejected (original error + `HealRejected`).
- Observer `count()` only goes up (not fooled by the bounded buffer).
- Skill inputs validated as JSON (dates, enums as the agent sends them).
- Any error inside a step sends `StepFailed`.
- Routes match host and port of the panel URL too (never the other panel).

## 0.5.0 (Phase 1, chunk 5, 2026-12-17)
- `locators` (H5): `Fingerprint`, `Scope`, `LocatorSpec`, `name_fingerprints`, strategies (label,
  role, placeholder, near text, css, custom via `register_strategy`), `locate` / `find` / `count`
  / `smart_locator` (visible + enabled + unique, fallback grace period, drift log + event,
  strategy cache), `ElementFingerprint` capture with redaction + `set_fingerprint_sink`.
- `steps` (H1): checks (`on_page`, `visible`, `hidden`, `enabled`, `has_text`, `has_value`,
  `count_is`, `url_matches`, `toast_shown`, `dialog_open`, `dialog_closed`; `&`, `|`, `~`) and
  `@step` (needs / result polling, events, checkpoints, flows need an effect).
- `skills` (H2): registry with typed, strict inputs (JSON schema).
- `assist` (H3): `Assist`, `NoAssist`, `set_assist`, `Trouble`, `Resolution`, allowed answers per
  trouble, human-only skip, 3 troubles per test, evidence, `track_test`.
- `actions`: `verified` click / fill / select / check / upload (each proves its effect; help desk
  answers re-run and re-verified), `ui_signals` (loaders, toasts).
- `base` (H7): `BasePage`, `BaseComponent`, `Route`, `PageSignature`, route registry; observer
  reports the route; `observer_for(page)`; `state.artifacts_dir()` / `append_jsonl()`;
  `StepHealed.element`.

## 0.4.1 (2026-12-16, code review fixes)
- `browser`: account leases are OS file locks (released by the OS when a process ends; no stale
  locks, no Windows delete races); `lease_stale_min` removed; saved logins written atomically and a
  damaged one is replaced by a fresh login; the ready check runs with a reused login too and treats
  page errors during redirects as "not yet"; persistent mode uses a profile per account, worker and
  open session.
- `observe`: `redact()` also catches URL-encoded and any-case forms of secrets and more URL
  parameters (user, email, login, phone ...).

## 0.4.0 (Phase 1, chunk 4, 2026-12-16)
- `browser`: `SessionManager` / `sessions()` (one browser per worker, context per actor, saved
  logins with expiry, fresh / persistent / attach modes, Chrome channel with fallback, closes at
  exit), `AccountPool` (lock-file leases, bounded wait, stale-lock takeover), `accounts_for()`
  (shard slices), `Navigator` (host guard before + after goto, ready check).
- `observe` (H4): `Observer` (console/page errors, failed requests, dialogs, tabs, navigations;
  second host guard), `Observation`, `redact()`.
- `actors`: `BaseActor`.
- `config`: `session` limits; `BROWSER_MODE`, `CDP_URL` (local only), `SG_SHARD`;
  `env.secret_values()`.

## 0.3.1 (2026-12-16, code review fixes)
- `state`: run id created in the main process before workers (`tests/conftest.py`), workers without
  it are refused; one state file per process (no overwrite by forks/restarts); unique names carry a
  process token (no repeats after `--resume`); Windows file-lock retry; run ids checked in
  `load_run`/`RunState`.
- `wait`: `poll_until` documented and typed as "waits for a truthy answer".

## 0.3.0 (Phase 1, chunk 3, 2026-12-16)
- `events` (H6): typed frozen events RunStarted ... RunFinished, `EventBus` (`bus()`), ordered
  delivery, type filters, unsubscribe; subscriber errors are contained and counted.
- `state` (H8): `run_id()` shared by workers via `SG_RUN_ID`, `worker_id()`, `unique_name()`,
  `RunState` (created items, ownership guard, checkpoints), `load_run()` for resume; one atomic JSON
  file per worker in `state/run-<id>/`.
- `wait`: `poll_until()` (`WaitTimeoutError`, SG108), `wait_for_cron()`, `next_cron_slot()`; the only
  module allowed to sleep.
- `config.env.export()` for non-secret values passed to worker processes.

## 0.2.2 (2026-12-16)
- `db`: `database()` registers `close_database()` at process exit (connections always closed).

## 0.2.1 (2026-12-16, code review fixes)
- `db`: a literal `%%` is accepted and params are always passed as a tuple (same escaping in every
  query); `DB_SSL=true` now REQUIRES TLS and verifies the certificate and host name (`DB_SSL_CA`
  for a private CA); a connection is closed if making it read-only fails (no leak).

## 0.2.0 (Phase 1, chunk 2, 2026-12-16)
- `db`: read-only engine. `Pool` per worker (connections made read-only, time-limited and CHECKED
  read-only before use; no multi-statements; fork-safe; idle ping; broken ones replaced),
  query check (SQL guard, tuple `%s` params only, `LIMIT <= max_rows` required), `Database`
  (`fetch_one` / `fetch_all` / `fetch_value`, typed rows, `check_read_only` preflight),
  `Row`, `DbModel` (base of table models), `database()` / `close_database()`.
- `errors`: `DbError` (SG107, infra).
- `config`: `defaults.db` limits in root.yaml (`DbLimits`).

## 0.1.2 (2026-12-16, D-51)
- `config`: removed `TestCase` and `cases:`; `ModuleConfig` holds settings only.

## 0.1.1 (2026-12-16, D-50)
- `config`: `ModuleConfig` (one file per module: on/off, scripts state, setup, settings, cases) and
  `TestCase`; removed `ModuleRegistry` and `SetupConfig`; `defaults.setup` in root.yaml;
  `Settings.setup_for(module)`. Case ids `TC-<MODULE>-001`, unique across modules.

## 0.1.0 (Phase 1, chunk 1, 2026-12-15)
- `constants`: `Browser`, `BrowserMode`, `Level`, `Confidence`, `ResultStatus`, `Effect`,
  `StrategyKind`, `ErrorCategory`, `ExitCode`.
- `errors`: `SgautoError` hierarchy with category, exit code and unique code per error
  (safety, config, infra "test broke", result not met, app bug, skipped by human).
- `config`: `env.py` (only reader of the environment; real env wins over the env file),
  pydantic models for every config file (unknown keys rejected), `init_settings()` /
  `settings()` loaded once, `load_suite()`, secrets as `SecretStr`.
- `guards`: `assert_allowed_host()` (exact or `*.` wildcard hosts), `assert_safe_link()` (https
  staging links only), `assert_safe_select()` (one SELECT / WITH ... SELECT only).
