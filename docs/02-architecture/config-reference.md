# Config reference

> Status: Final (v5) · YAML (no code), validated with pydantic at startup. Secrets never in YAML.

| File | Holds |
|---|---|
| `.env` (git-ignored) | Secrets and per-machine values (keys in `.env.example`) |
| `config/root.yaml` | Environments (each with its `panels`: panel name → env var of its base URL, D-54; `allowed_hosts_env`, `db_name`), defaults (browser, headless, setup ui/api, viewport, timeouts, `db` limits: pool size, timeouts, max rows; `session`: browser channel, login reuse, lease wait), server timezone |
| `config/actors.yaml` | Roles → panel, login route, env-var **names**, pool |
| `config/modules/<m>.yaml` | **Settings of one module** (D-50, D-51): `module` (= file name), `enabled`, `status`, `scripts` (`none` / `draft` / `ready`), `panels`, `owners`, `depends_on`, `setup` (`ui` / `api` / `null` = default), `settings` (the module's own values). No test cases (they are the test functions). Copy `_template.yaml` |
| `config/suites/<suite>.yaml` | `name`, `include_markers`, `exclude_markers`, `browsers`, `workers`, `retries`, `timeout_minutes`, `agent` |
| `config/load/profiles.yaml` | Locust profiles + thresholds |
| `config/profiles/*.yaml` | Vendor starting states |
| `config/agent.yaml` | Agent: enabled, model, prompt set, max level + human channel per place (laptop / runner / jenkins), effort per mode, budgets, healing scores and weights, fix mode (`branch` / `pr` / `off`), memory DSN env name and retention |
| `knowledge/` | Approved page maps (YAML), changed only through reviewed PRs |

## `.env` keys

| Key | Meaning |
|---|---|
| `SG_ENV` | Environment name from `root.yaml` (`staging`) |
| `SG_ROOT` | Optional: repo root, when commands run from another folder |
| `ALLOWED_HOSTS` | Comma list of hosts the framework may open |
| `ADMIN_URL`, `VENDOR_URL` | Panel base URLs (the names come from `panels` in `root.yaml`; a new panel adds its own key) |
| `ADMIN_USER`, `ADMIN_PASSWORD` | Admin actor |
| `APPROVER_USER`, `APPROVER_PASSWORD` | Approver actor (different from admin) |
| `VENDOR_USERS`, `VENDOR_PASSWORD` | Vendor account pool |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` (SELECT-only), `DB_PASSWORD`, `DB_SSL` | Database |
| `DB_SSL_CA` | Optional CA file when the staging DB uses a private certificate authority |
| `BROWSER`, `HEADLESS` | Browser defaults |
| `BROWSER_MODE` | `fresh` (default) / `persistent` / `attach` |
| `CDP_URL` | Attach mode: a local Chrome, e.g. `http://127.0.0.1:9222` |
| `SG_UPDATE_BASELINES` | `true` for one Docker run to rewrite visual baselines (then review and commit); default `false`, never in CI |
| `SG_SHARD` | Jenkins shard `i/n`: this shard's slice of the vendor pool (D-42) |
| `TCMS_URL`, `TCMS_TOKEN`, `RUNNER_NAME` | TCMS live runner |
| `ANTHROPIC_API_KEY`, `AGENT_MEMORY_DSN` | Agent (Phase 5a). Memory DSN: shared MySQL schema or `sqlite:///state/agent_memory.db`; never `qa_1` |
| `GITHUB_TOKEN` | Optional: only when `fixes.mode: pr` (fine-grained, pull-request rights only) |

Comments in `.env` go on their own line: python-dotenv reads text after a value as part of it.

## Load order

`root.yaml` → `actors.yaml` → `modules/*.yaml` → `agent.yaml` → suite →
`.env` (or `--env-file`) → command-line options. Loaded once per worker and cached.
