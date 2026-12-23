# Config reference

> Status: Final (v5) · YAML (no code), validated with pydantic at startup. Real secrets (DB
> credentials, API tokens) never in YAML; staging test accounts are in `root.yaml` (D-56).

| File | Holds |
|---|---|
| `.env` (git-ignored) | DB and Redis credentials only (D-56); later phases: real API tokens. Optional run switches (keys in `.env.example`) |
| `config/root.yaml` | The one config file (D-56). Environments (each with `staging_domain`; `panels`: panel name → base URL of its UI, D-54; `apis`: API name → base URL; `db_name`), `actors` (panel, role, permissions, staging test `accounts` (email, password), `lease` (a pool), `must_differ_from` (maker / checker)), defaults (browser, headless, setup ui/api, viewport, timeouts, `db` limits: pool size, timeouts, max rows; `session`: browser channel, login reuse, lease wait; `timing_ms`: poll, file poll / busy, lease poll, quick look, capture, scroll, locator and result grace, settle, `noise_watch` (before a click, how long the page is watched for changing by itself: a clock that ticks slower than this can make a click that did nothing look done, so a step's required `result=` stays the proof); `reporting`: bug register folder `bugs_dir` and `bugs_lock_wait_s`, D-59), server timezone |
| `config/modules/<m>.yaml` | **Settings of one module** (D-50, D-51): `module` (= file name), `enabled`, `status`, `scripts` (`none` / `draft` / `ready`), `panels`, `owners`, `depends_on`, `setup` (`ui` / `api` / `null` = default), `settings` (the module's own values). No test cases (they are the test functions). Copy `_template.yaml` |
| `config/suites/<suite>.yaml` | `name`, `include_markers`, `exclude_markers`, `browsers`, `workers`, `retries` (always 0, D-58), `timeout_minutes`, `agent` |
| `config/load/profiles.yaml` | Locust profiles + thresholds |
| `config/profiles/*.yaml` | Vendor starting states |
| `config/agent.yaml` | Agent: enabled, model, prompt set, max level + human channel per place (laptop / runner / jenkins), effort per mode, budgets, healing scores and weights, fix mode (`branch` / `pr` / `off`), memory DSN env name and retention |
| `knowledge/` | Approved page maps (YAML), changed only through reviewed PRs |

## `.env` keys

| Key | Meaning |
|---|---|
| `DB_HOST`, `DB_PORT`, `DB_USER` (SELECT-only), `DB_PASSWORD`, `DB_SSL` | Database (the schema name is root.yaml `db_name` only; a different `DB_NAME` in `.env` is refused) |
| `DB_SSL_CA` | Optional CA file when the staging DB uses a private certificate authority |
| `REDIS_HOST`, `REDIS_PORT`, `REDIS_PASSWORD`, `REDIS_DB`, `REDIS_SSL` | Staging Redis, to clear the product's cache between modules. Keys only for now: nothing reads them until its use is decided. `REDIS_PASSWORD` is redacted like every `*PASSWORD*` key |
| `SG_ENV` | Optional: environment name from `root.yaml` (default `defaults.environment`) |
| `SG_ROOT` | Optional: repo root, when commands run from another folder. A real environment variable only: `.env` is found through the root, so `SG_ROOT` inside `.env` is never read |
| `BROWSER`, `HEADLESS` | Optional: override the browser defaults of `root.yaml` for one run |
| `BROWSER_MODE` | `fresh` (default) / `persistent` / `attach` |
| `CDP_URL` | Attach mode: a local Chrome, e.g. `http://127.0.0.1:9222` |
| `SG_UPDATE_BASELINES` | `true` for one Docker run to rewrite visual baselines (then review and commit); default `false`, never in CI |
| `SG_SHARD` | Jenkins shard `i/n`: this shard's slice of the vendor pool (D-42) |
| `TCMS_URL`, `TCMS_TOKEN`, `RUNNER_NAME` | TCMS live runner |
| `ANTHROPIC_API_KEY`, `AGENT_MEMORY_DSN` | Agent (Phase 5a). Memory DSN: shared MySQL schema or `sqlite:///state/agent_memory.db`; never `qa_1` |
| `GITHUB_TOKEN` | Optional: only when `fixes.mode: pr` (fine-grained, pull-request rights only) |

`environments.<env>.db_verify_certificate` in `root.yaml` (default `true`): `false` on staging, whose
MySQL made its own certificate. The connection stays encrypted; the server is not checked (D-60).

Comments in `.env` go on their own line: python-dotenv reads text after a value as part of it.

## Staging guard (D-56)

Panel and API URLs live in `root.yaml`, so the guard checks them at start-up. A URL never holds
a user or password (`https://user:pw@...` is refused), and URL errors name the panel / API, never
the URL. Actors may list `customers:` (records they work on, never logins: a franchise owner's customers), each `{email}`; a customer is under one owner only and never a login account. An account password shorter than 4 characters is refused (it could not be redacted), and so is
one equal to a name the framework uses (a panel, API, actor, module or marker name, `test`,
`tests`, `sgauto`): redacting it would blank that name in every test id, path and report.
Every host must
be under `staging_domain` (e.g. `stg.shipgl.in`) or be `localhost` / `127.0.0.1`.
`staging_domain` needs 3 parts or more and a `stg` or `staging` label (never a whole site such as
`shipgl.in` or `shipglobal.co.in`). Anything else is
a `SafetyViolationError` (exit 3): a typo or a production URL never loads. The hosts tests may
open are exactly the hosts of those URLs, plus `extra_hosts` (other staging hosts a panel sends
the browser to, e.g. a login or file host: exact hosts under `staging_domain`, no wildcards).
Nothing comes from `.env`. A panel or API with `""` is not known yet: `doctor` warns, and its
tests fail clearly when they use it.

Config errors name the file, the place and the problem, never a value (no snippet, no chained
pydantic / YAML error in a traceback, nothing below an account): `root.yaml` holds test accounts.
All config YAML is read through `read_yaml` (an architecture check refuses any other YAML load).
Unit tests get a blank copy of `root.yaml` (`repo_copy`): filling in URLs or accounts never
changes them.

No routes in config (root.yaml holds only base URLs): UI page routes, the login page included,
live in the module's `src/sgauto/domain/routes/<module>.py`; API endpoints in
`src/sgauto/api/endpoints/{admin,vendor,franchise}.py` (D-57).

## Load order

`root.yaml` → `modules/*.yaml` → `agent.yaml` → suite →
`.env` (or `--env-file`) → command-line options. Loaded once per worker and cached.
