# Core changelog

Core is `0.x` until the end of Phase 5a, then v1 and locked (D-39). Newest first.

## 0.9.0 (review before real staging, D-61 to D-64, 2026-12-21)
Full review (3 independent reviewers + the login path re-read; every finding checked in the
code, the two biggest in a real browser). Each fix test-first and proven by undoing it.
- **A check never passes on a fallback alone** (D-63): `visible(dashboard title)` passed on the
  login page's `<h1>Sign in</h1>` through the css fallback. Now "not sure" (polled, then
  broken: "only the backup locator matched"). Actions keep using fallbacks.
- **Login waits for one clear sign** (D-64): `SessionManager.open(..., is_logged_out=)` (new,
  required). Seen on staging: `/` moves to `/auth/login` ~250 ms after the page loads, the form
  ~1 s later; the one-time "logged in?" look would have failed saved logins. Also waits after
  `login()` and after going back to the start page; neither sign = `WaitTimeoutError`.
- **Leaving staging on a test's last click** was never reported: `stays_on_staging()` (each UI
  test, `tests/ui/conftest.py`) = `SafetyViolationError` at the test's end, also when the actor
  was closed first or the test failed otherwise; an earlier test's actor is not blamed.
- `close_sessions()`: pytest closes the worker's browsers at session end, like the DB.
- Every event text redacted by the bus itself (`ActionUnverified.expected` leaked an `expect=`
  text). Customer emails never printed in a config error (cut like accounts). A secret setting
  (`.env` or the environment, e.g. Jenkins `BUILD_USER=admin`) equal to a framework name refused.
- DB schema from `root.yaml` `db_name` only (D-62): a different `DB_NAME` in `.env` is refused.
  `DB_PORT` must be 1-65535.
- Trouble limit = `agent.yaml` `budgets.troubles_per_test` (D-61); `MAX_TROUBLES_PER_TEST` removed.
- `timing_ms.noise_watch` (150): before a click, how long the page is watched for changing by
  itself (was a hard-coded 150 in JS). Dead `timeouts_ms.toast` removed (never read).
- `verified.press(page, fp, key, expect=)`; `widgets.press_escape` uses it (it skipped the
  staging guard, loaders and the help desk).
- Enums: `BrowserEventKind` (a typo in `Observer.count()` = ValueError, never 0); events
  `RunFinished.exit_code: ExitCode` (required), `TestFinished.status: ResultStatus`,
  `StepHealed.level / confidence: Level / Confidence`; `find_row` / pager verdicts.
- Help desk: a screenshot or observation that fails never hides the original error.
- Doctor: one "allowed hosts" line (the old per-panel host check could never fail); the DB line
  says "certificate not checked (D-60)".
- `probe()` no longer reads an error's text to know a scope is missing (a flag).
- `/code-review` of this change (7 findings, all real; 5 fixed test-first and proven, 2 for the
  owner): counts (`count_is`, `hidden`, `dialog_closed`) follow D-63 too (only the first
  strategy counts; the cache never puts a fallback first); the bus never redacts ids (`run_id`,
  `test_id`, `actor`) or enum values; the DB is closed at pytest end even when closing a browser
  fails; a login sign that says "not found" / "not unique" while the app moves = not yet; a key
  press is never sent twice (`acts_once`). Owner: all six test passwords are 6 digits (redaction
  would blank those digits in order ids, amounts, run ids); both admin accounts are on the company
  domain (must be test accounts).

## 0.8.1 (D-60 staging DB certificate, 2026-12-20)
- `environments.<env>.db_verify_certificate` in `root.yaml` (default true). `false`: the DB
  connection stays encrypted, but the certificate and host name are not checked.

## 0.8.0 (D-58 no known bugs, D-59 bug register, 2026-12-18)
- Review round 22 (7 findings, all real, fixed test-first, 13/13 proven):
  - A call that `expect=`s 401 is never logged in again (negative tests saw 200: false bug).
  - `HttpResponse.redirected`; `json()` on a redirected non-JSON answer = `SessionExpiredError`
    (our session), not an app bug.
  - One Windows-safe file replace, `replace_file` / `while_busy` (`core/utils/file_lock.py`),
    for every atomic writer: the bug register had none (OneDrive / previewer = crash, bugs
    lost); run state and saved logins had two copies of it.
  - `sgauto bugs`: unknown `--module` / `--panel` refused (exit 2); a bug whose test is gone is
    named, the rest run, the result never green.
  - Passwords equal to a framework name (panel, API, actor, module, marker, `test(s)`,
    `sgauto`) refused; `TestOutcome.key` never redacted.
  - Suites: `retries` must be 0 (D-58); regression / full / nightly set to 0.
- Review round 21 (7 findings, all real, fixed test-first, 16/16 proven):
  - Bug register keyed on `TestOutcome.key` (a hash of the REAL node id, set by `RunReport.add`
    before redaction): redacted ids collide (`test_pay[[secret]]`), so a pass of account B
    marked account A's bug fixed. `TestOutcome.node` / `Bug.node` = what pytest can run (the id,
    or its function when the id held a secret); `sgauto bugs --rerun` runs those, once each,
    from the repo root.
  - `HttpResponse.json()` on a body that is not JSON = `UnexpectedBodyError` (SG302, app bug).
  - A staging gateway's 502 / 503 / 504 (not expected) = `HttpError` (infra): an outage never
    fills the bug register.
  - doctor fails only with no panel AND no API URL (an API-only setup was always red).
  - root.yaml: account passwords under 4 characters refused (never redactable); panel / API URLs
    with a user or password refused, and URL errors never print the URL.
- D-58: `ResultStatus.KNOWN_BUG`, the `known_bug` marker / parameter / field / report sections,
  `KNOWN_BUG_FIXED` and the `known_bugs` suite are gone. Only passed / healed count as a pass.
  `pytest.xfail()` is reported broken (`XFAIL_NOT_ALLOWED`, red), and the architecture tests refuse
  `xfail` / `known_bug` markers and `pytest.xfail` calls in UI / API / smoke tests.
- D-59: `BugRegister` (`core/reporting/bugs.py`): every failed test (app bug) kept across runs
  in `defaults.reporting.bugs_dir` (`BUGS.md` + `register.json`), open until its test passes,
  reopened when it fails again; read-change-write under an OS lock (`core/utils/file_lock.py`,
  shared with the account leases). Each run also writes `bugs.md`. `TestOutcome.layer` (ui / api,
  `TestLayer`), `BugStatus` enum. CLI: `python -m sgauto bugs [--module] [--panel] [--layer]
  [--rerun]`.
- Fixed while proving the register: outcomes given to `RunReport(...)`'s constructor were not
  redacted (only `add()` redacted); now every outcome goes through `add()`.
- `cli.py`: the `EXIT_STAGE_FAILURE = 2` copy is gone (uses `ExitCode.STAGE_FAILURE`).
- Strict API answers (owner's checklist 3-4): `HttpClient` `expect=` is required and takes
  `HTTPStatus` only (a bare number or an empty list = `ConfigError`, before any call). Any other
  status raises `UnexpectedStatusError` (SG301, an `AppBehaviourError`: failed, recorded as a bug)
  with method, endpoint, expected and actual status names and the start of the body. `HttpError`
  now means only "no answer". The 401 refresh uses `HTTPStatus.UNAUTHORIZED`.
- No bare numbers in logic (checklist 11): waits and looks moved to `root.yaml`
  `defaults.timing_ms` (poll, file_poll, file_busy, lease_poll, quick_look, capture, scroll,
  locator_grace, result_grace, settle; `settings().timing`), unit facts to
  `core/constants/units.py` (`MS_PER_S`, `S_PER_MIN`, `S_PER_H`, `JSON_INDENT`, `OWNER_ONLY`,
  `seconds()`, `ms()`), the rest named where used; `HTTPStatus` for 400 / 401 / the 2xx range.
  Architecture test `test_no_hard_coded_numbers_in_logic` (checker tested on its own).
  `AccountPool(..., poll_s=)` is required. All UI polls are now 100 ms (were 100-200 ms).
- One function per endpoint (checklist 2): architecture check on `api/<face>/` against
  `api/endpoints/<face>.py` (one `client.call`, one endpoint per public function; every
  endpoint used once; raw verbs refused), proven on planted code (the folders are empty until
  Phase 8).
- Host guard: exact hosts only. A wildcard in the allowed hosts is refused
  (`SafetyViolationError`), never read as "any subdomain" (dead since D-56, but a caller could
  still pass one); `HttpClient` narrowing compares exact hosts.
- DB: closed at the end of every pytest session (`pytest_sessionfinish` in tests/conftest.py,
  each xdist worker, pass or fail); `Database.extra_grants()` (SHOW GRANTS, privilege names only)
  and `doctor` warns when the DB user can do more than SELECT.

## 0.7.0 (D-56: one config file, .env only for DB credentials, 2026-12-18)
- `root.yaml` is the one config file of the product: environments with `staging_domain`,
  `panels` (name -> UI base URL; `franchise` added) and `apis` (name -> API base URL: admin,
  vendor, franchise), plus top-level `actors`. "" = not known yet. `config/actors.yaml` is gone
  (a leftover one is refused at start-up). Removed: `allowed_hosts_env`, the ADMIN_URL /
  VENDOR_URL / ALLOWED_HOSTS .env keys, and `allowed_hosts` lists (refused as unknown keys).
- Allowed hosts = exactly the hosts of the panel and API URLs, plus `extra_hosts` (exact staging
  hosts a panel redirects to: bare host, no wildcard; review round 19). No wildcards. Each must be under
  `staging_domain` (3 parts or more) or be localhost: otherwise `SafetyViolationError` (exit 3).
  `settings().apis` / `settings().api_url(name)` like panels.
- Actors: `accounts` (email + password, `SecretStr`), `role`, `permissions`, `lease`,
  `must_differ_from`. No `login_route` (the login page is in the module's routes:
  `SessionManager.open(..., login_path=)` is required) and no `user_env` / `pool_env` /
  `password_env` (both refused). One account, or several with `lease: true`; a pool never lists
  an account twice; maker / checker actors never share one. Account values are redacted
  (`env.add_secret_values`).
- Review round 20: `read_yaml` (exported from sgauto.core) is THE config YAML reader: a mistake
  gives file, line, column and a quoting hint, never PyYAML's text (an unquoted `*pw` / `!pw` was
  named in it); every other YAML load is refused by an architecture check. Errors below an
  account say "(a key of this account)", never the key (an email written as a key).
  `staging_domain` must also have a `stg` / `staging` label (`shipglobal.co.in` passed the part
  count). Unit tests get a blank copy of root.yaml (no real URL or account).
- Config errors never print a value (review round 19): pydantic errors as `place: problem`
  only, YAML errors as line / column + problem (no snippet), both `from None` (no chained error
  in a traceback). Before, a numeric password, a pool without `lease` or a YAML typo on an
  account line printed the account.
- `accounts_for`: an account not filled in -> ConfigError naming the actor, never the email.
- `doctor`: a panel without URL warns (none at all fails); actors show how many accounts are
  filled, never which.

## 0.6.18 (eighteenth and last code review of Phase 1, 2026-12-18)
- `find_row`: every "no more pages" answer (Next gone OR disabled) must hold still for the
  settle time (a Next enabled by a second, slower request is not the last page).
- `show_slide`: the carousel before a Next click is a real reading (never ""), like the rows
  before a page turn (0.6.16): no change-proof is built from an empty snapshot.
- `find_row` contract: `loaded` must be false while ANY page loads; a text that stays on screen
  during the fetch ("Showing 1-10 of 57") is no proof. To be checked on real staging tables.
- Reports: every text inside any field is redacted, in lists, tuples, sets and dicts too.

## 0.6.17 (seventeenth code review, 2026-12-18)
- `Route.matches`: a default port counts as no port whatever the scheme (narrows 0.6.10, which
  broke http in .env + a server that moves to https).
- `toast_shown` memory is a stack, one entry per action under way: a click with expect=SAVED
  inside a step with result=SAVED ends only its own. `verified.click` ends every look it started
  (an agent retry acts twice).
- Architecture test: framework markers checked against the root.yaml panels only (`combined`
  can no longer drop out of RESERVED_MARKERS unnoticed).

## 0.6.16 (sixteenth code review, 2026-12-18)
- New `Check.after_action(page)` hook (no-op by default; `&`, `|`, `~` pass it on): called by
  the step runner and `verified.click` once the action was judged, also when it failed.
  `toast_shown` forgets its "before" memory there, so a check shared by many steps
  (`SAVED = toast_shown(...)`) starts clean.
- `find_row`: the rows a page turn must change are real rows (never a placeholder, a page in
  flux or no rows); otherwise WaitTimeoutError, never a Next click proven by page 1's own rows.

## 0.6.15 (fifteenth code review, 2026-12-18)
- `toast_shown`: when the toasts before the action can never be read, the action is not done
  (WaitTimeoutError before the click / step), never a click whose effect cannot be proven.
- `verified.click`: once the click was sent and its effect cannot be told (unknown), an agent's
  retry is refused like for "page reacted" probes: never a second submit.
- Steps: a result that could not be checked is not sent to the help desk (its answers are only
  "app bug" / "give up"): ActionNotVerifiedError (broken), never an app bug.
- `doctor` in persistent mode never falls back to Playwright's Chromium (the run cannot).
- HTTP redirects to another origin keep only plain headers (Accept, Accept-Language,
  User-Agent): no login header of any name (narrows 0.6.14).

## 0.6.14 (fourteenth code review, 2026-12-18)
- Secret field names: `pass`, `pw`, `pword` as a word (`userPass`, `user_pass`); `passport`,
  `bypass`, `passenger_count` stay readable.
- HTTP redirects carry `Authorization` / `Cookie` only to the same scheme + host + port.
- `set_date`: a `datetime` is refused (pass `.date()`); only date and text inputs
  (datetime-local / month / week / time: ConfigError until seen on staging).

## 0.6.13 (thirteenth code review, 2026-12-18)
- Locator cache file: a strategy filled with a secret (a test account) is kept in memory only,
  never written to `locator_cache.jsonl`.
- Reporting: only the test layers (ui, domain, api, tests, pytest) judge the app; every other
  `sgauto.*` package (generators included, and any added later) counts as framework (broken).
- `find_row`: a missing Next button must stay away for the settle time before it means "last
  page" (a pager drawn by a second, slower request).

## 0.6.12 (twelfth code review, 2026-12-18)
- `find_row(..., next_page=)` is now required: the next button, or `None` for a one-page table,
  said on purpose. Left out, only page 1 was read and a row on page 2 was "not there" (an app
  verdict since 0.6.10).
- `on_page`: the right URL but not ready is as sure as the ready check itself (narrows 0.6.11,
  which made every not-ready unknown): an error heading is a sure "no" (app wrong); a text check
  on a missing element cannot tell (broken).

## 0.6.11 (eleventh code review, 2026-12-18)
- `on_page`: the right URL but not ready (ready element missing, page changing) cannot be
  judged (unknown -> broken); only another URL is a sure "no".
- Steps: when the last look at the deadline cannot tell, look up to 2 s more for a sure answer;
  an earlier sure answer is never used (it may predate the app's answer). Replaces 0.6.10.
- `toast_shown`: an old "Saved" gone and a "Saved" box drawn (re-mount, or a one-at-a-time toast
  library replacing it) cannot be told apart: unknown (broken), never a pass, never an app bug.
- Visual: compared in Docker (Linux) only, like making baselines (`can_write_baselines` renamed
  `on_baseline_platform`): a laptop compare is a ConfigError, never "app wrong" from fonts.
- `Fingerprint.only()` keeps `literal` (healed fingerprints with brace texts).
- Row cells: a no-break space matches a space in the own-text (badge) match.

## 0.6.10 (tenth code review, 2026-12-18)
- `RowNotFoundError` is now a `ResultNotMetError` (code SG201, was SG110): since `loaded=` is
  required it is a verdict on the app (failed / known bug), never "broken".
- `find_row`: a table with no row elements at all (div grid) -> InfraError; replaces the 0.6.9
  "text outside a row" check, which also fired on "No orders match ORD-1" messages. A next button
  is disabled when it really is, aria-disabled on it or any ancestor (ARIA), or a `disabled`
  mark on it or its own wrapper; a `disabled` class further up is styling.
- `toast_shown`: when the look before the action fails, it is tried again for a moment; never
  recorded -> the check cannot tell (unknown), never "every toast is new".
- Steps: a sure "no" earlier in the wait is not turned into "unknown" (broken) by an unsure last
  look at the deadline.
- `Route.matches`: https://h:443 and https://h are the same place (default ports).
- HTTP: paths are redacted in kept calls and errors (and again by `forget_secret`).
- `new-module`: a file whose write fails half way is removed too.

## 0.6.9 (ninth code review, 2026-12-18)
- `find_row(..., loaded=)` is now REQUIRED: the module's own proof that the table finished
  loading. "Not on this page" (page on, or RowNotFoundError) is decided only once it holds; a
  row on screen is still found at once. The guessing rules of 0.6.7 / 0.6.8 are removed (the
  single-cell empty-state rule and the "No records" word list): each round found a new edge in
  them. Text shown in the table outside any readable row -> InfraError. Several matches are
  never "absent". Rows drawn twice (pinned columns) count once by aria-rowindex; a row count
  that is not a number is ignored; a table gone while counting -> WaitTimeoutError.
- Reporting: a test's own `pytest.raises(match=)` mismatch (an assert inside pytest) judges the
  app; `pytest.skip()` is skipped.
- `BasePage.open()`: refuses a page of another panel than the actor's, and always proves it
  landed on the route (URL on the route's panel + ready check), also without `ready=`.
- Visual baselines are rewritten only in a run with `SG_UPDATE_BASELINES=true` (Docker), never
  by test code: the `update=` argument is removed (left in a test it would pass forever in CI).

## 0.6.8 (eighth code review, 2026-12-17)
- `find_row`: a grid's `aria-rowcount` is checked against the rows read on ALL pages (it is the
  whole table's count: paged grids are paged, not refused); fewer rows read than it declares
  -> InfraError ("only draws the rows on screen"). An empty-state message row ("No records
  found", "No data available", "Nothing found") also under a header drawn with <td> needs
  `loaded=` proof.
- New `Scope.literal` / `Fingerprint.literal`: texts found at run time are product text, never
  `{placeholder}` templates; the widgets use it (a row "Your order {order_id} is shipped").
- Captured fingerprints and drift records redact the key, strategy, section and classes.
- A module may not be named after a reserved marker (config load, not only `new-module`).
- `compare_screenshot`: a missing baseline raises ConfigError (broken), no longer ok=False
  (`assert result.ok` made it "app wrong" / a green known bug). `VisualResult.missing` removed.
- Reporting: an AssertionError judges the app only when raised by a test or the ui / domain /
  api layer; raised inside our framework layers or any installed library = broken.

## 0.6.7 (seventh code review, 2026-12-17)
- `find_row`: a single message cell across several columns ("No records found", often drawn
  before the data arrives) is an empty state and needs `loaded=` proof like a table with no
  rows; a grid that draws only the rows on screen (aria-rowcount above the rows drawn) raises
  InfraError instead of "row not there".
- `toast_shown`: the same old toast drawn again as a new node (a re-mounted layout) stays old.
- `searchable_dropdown`: a 1-letter option is picked with nothing typed (typing it would show
  it before any pick); `search=` equal to the option needs `shows=`.
- Redaction also hides a secret as JSON writes it (a quote or backslash escaped).
- doctor: an unknown or misspelled DSN scheme (jdbc:mysql, mysqlx, msql) is unsafe; only
  sqlite / postgres(ql) are known different engines.
- Reporting: `pytest.xfail()` (a Failed underneath) is skipped (not judged), never failed or a
  known bug.

## 0.6.6 (sixth code review, 2026-12-17)
- `toast_shown`: a box already on screen counts only if its earlier text did not hold the wanted
  text (a toast container gaining another toast, or a countdown ticking, is no new "Saved").
- `find_row` says "row not there" only when it is proven:
  - paging ends only at a next button that is surely gone or disabled; two matches (top +
    bottom pager) -> NotUniqueError; a pager that stays unreadable -> WaitTimeoutError;
  - more pages left after `max_pages` -> InfraError (not RowNotFoundError);
  - a table with no data row at all is empty only with `loaded=` proof (e.g. the "No records"
    message); otherwise WaitTimeoutError (also a div grid without row roles);
  - a cell matches by its own text beside a badge ("ORD-1" + "New"), never "ORD-12".

## 0.6.5 (fifth code review, 2026-12-17)
- Toasts: an old toast on screen never proves a new step or click. New optional `Check.before_action(page)`
  (called by the step runner and `verified.click` just before acting); `toast_shown` remembers
  the toasts already shown and counts only new ones (or a box whose text changed).
  `wait_for_toast` removed (it waits AFTER the action, so it cannot tell old from new): use
  `verified.click(..., expect=toast_shown(text))` or a step's `result=`.
- A step whose result check cannot be judged (element missing, not unique, page changing)
  raises `ActionNotVerifiedError` (broken), never `ResultNotMetError` (app wrong / green known bug).
- Playwright's own `expect()` failing (a plain AssertionError raised inside playwright) is
  classified broken, never failed / known bug; `playwright.*.expect` is banned by ruff (TID251).
- `~toast_shown` never passes while the toasts cannot be read (page navigating): unknown.
- Blank texts refused in `has_text` (contains), `toast_shown`, `url_matches`; `has_text(x, "",
  exact=True)` and `has_value(x, "")` stay valid checks.
- `find_row(max_pages < 1)` and `show_slide(max_steps < 0)` refused (they would skip the look).
- `observe()` never raises on a route typo (reported where routes are used instead).
- Secrets: every key named in actors.yaml (`user_env`, `pool_env`, `password_env`) and agent.yaml
  (`dsn_env`) is secret whatever its name (`env.mark_secret`); a token cut at the end of a kept
  HTTP body leaves no piece; `RunReport.add` redacts every text field.
- doctor: a MySQL DSN without a database, or with a URL-encoded / quoted name, is checked as
  the product DB (unsafe unless proven different).

## 0.6.4 (fourth code review of chunk 6, 2026-12-17)
- New `RowNotFoundError` (SG110): `find_row` found the table but no row. Deliberately not a
  `LocatorNotFoundError`: a missing table (LocatorNotFoundError) or a table still loading /
  changing (WaitTimeoutError) can never pass as "this row is gone".
- `find_row`: a "Loading..." row, a missing table or a page in flux is no proof that paging
  worked; "several rows" only when more than one row is proven (an uncertain look waits).
- Blank texts are refused (ConfigError) in find_row, show_slide, searchable_dropdown,
  hidden_select, open_tab: an empty text matches everything.
- New `add_secret(value)`: redact a value learned at run time. `BearerAuth` registers the login
  token and `HttpClient.forget_secret` scrubs the calls already kept; JWT-shaped values are
  hidden anywhere; more secret names (OTPCode, otpcode, passcode, accessKey, PINValue).
- Reporting: `pytest.fail(...)` is a failed check (like assert); every report field is redacted.
- Config: a panel may not have a module's name; a route on a panel not in root.yaml raises
  ConfigError on first use (never a route that silently matches nothing).
- doctor: a DSN that cannot be read for sure counts as the product DB (key=value without a
  database, no scheme, a '/' or '@' in the password).

## 0.6.3 (third code review of chunk 6, 2026-12-17)
- `RESERVED_MARKERS` (new export): framework + pytest marker names; no panel (config check) or
  module (`new-module`) may take one (`skip` would silently skip a module's tests).
- `show_slide`: scrolls the carousel into view; a slide hidden by opacity / visibility / display
  or covered by another slide is not shown; the move proof is measured inside the carousel (a page
  scroll or layout shift is no move) and also sees fade and stacked (z-index) carousels.
- `searchable_dropdown`: the clicked menu item itself never counts as the pick (custom menus).
- `find_row`: a table still loading when time is up raises WaitTimeoutError, never "absent"
  (rows never seen are never paged past); only a loaded table with no data row is empty.
- `HttpClient`: otp / mpin / pin / cvv / cvc / pwd hidden as words of a name (`otp_code`,
  `loginPin`); `pin_code` / `pincode` (postal code) stay readable.
- `check_browser` never closes an attached (CDP) Chrome.

## 0.6.2 (second code review of chunk 6, 2026-12-17)
- `show_slide(..., carousel=Scope)` (new, required): only text inside the carousel counts; `exact=`;
  the slide is checked after the last click too.
- `find_row`: a page is loaded only with a data row that is not a placeholder ("Loading...");
  `loaded=` for a module's own check; paging stops at a next button disabled by attribute,
  aria-disabled or a `disabled` class on it or a parent; no click after the last page.
- `searchable_dropdown`: the default proof also finds the pick shown next to the input
  (react-select / select2 / antd), only inside the field's own container, never in the open menu.
- `HttpClient`: `allowed_hosts=` narrowing understands wildcards and case; `keep=0` works.
- `bug_report` refuses a known bug that no longer reproduces (`error_code` KNOWN_BUG_FIXED).

## 0.6.1 (code review of chunk 6, 2026-12-17)
- `find_row` matches a whole cell (`Scope(exact_text=True)`: "ORD-1" never takes "ORD-12") and
  reads a page only once it loaded and held still (loader gone, no "Loading..." row, late rows).
- `open_tab` on the tab already open is fine (no click). `show_slide` checks the slide is really
  on screen (viewport, not hidden, not clipped) and proves every Next click moved the carousel
  (also by `transform`).
- `RunReport`: a run where nothing ran exits 2, never green. A known-bug test counts as
  `known_bug` only when the app's result was wrong; any other error is `broken`. JUnit removes
  colour codes and control characters (Jenkins rejected them).
- `compare_screenshot`: a missing baseline is a failure (`missing=True`, screenshot saved), also
  on Linux; baselines are made only with `update=True`.
- `HttpClient`: secret fields redacted by parsing the JSON (any depth, any type; jwt, session,
  cookie, api key, otp, pin...), field by field for other bodies; `allowed_hosts=` may only narrow
  ALLOWED_HOSTS (SafetyViolationError).
- doctor: the agent memory is unsafe only when its MySQL database IS the product schema (exact
  name), not when its name merely contains it.

## 0.6.0 (Phase 1, chunk 6, 2026-12-17)
- `config` (D-54): panels come from `root.yaml` (`environments.<env>.panels`: name → URL env var);
  `Settings.panels`, `Settings.panel_url(name)` (ConfigError naming the .env key),
  `Settings.is_set(name)`, `Settings.env_value(name)`; actors and modules may only name known
  panels; `admin_url` / `vendor_url` removed. Routes and sessions use `panel_url`.
- `http`: `HttpClient` (stdlib, no new dependency): host guard on every request and redirect,
  `expect=` statuses, `Auth` / `BearerAuth` (refresh once on 401), redacted `HttpExchange`
  captures (no headers, no query strings, password/token fields hidden); `HttpError` (SG109).
- `widgets`: searchable dropdown, hidden select, date field, tabs, dialog close / Escape (refused
  for known-bug dialogs), table row with paging (never guesses between rows), carousel, toast.
  `verified.select(visible=False)`; new check `has_attribute`.
- `visual`: `compare_screenshot` → `VisualResult` (CSS masks, threshold, pixel tolerance, diff
  image); baselines written on Linux only (D-40). Pillow 13 added.
- `reporting`: `classify` (failure classifier), `outcome`, `TestOutcome`, `RunReport` (counts,
  exit code, junit.xml / report.html / summary.md / results.json, all redacted), `bug_report`.
- `browser`: `SessionManager.check_browser()` for preflight / doctor.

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
