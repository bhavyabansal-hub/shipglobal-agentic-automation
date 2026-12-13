# Config reference

> Status: Draft · YAML (no code), validated with pydantic at startup. Secrets never in YAML.

| File | Holds |
|---|---|
| `.env` (git-ignored) | Secrets and per-machine values (keys in `.env.example`) |
| `config/root.yaml` | Environments, defaults (browser, headless, viewport, timeouts), server timezone |
| `config/actors.yaml` | Roles → panel, login route, env-var **names**, pool |
| `config/module-registry.yaml` | Modules: enabled, status, panels, owners, depends_on |
| `config/modules/<m>.yaml` | Values for one module |
| `config/setup.yaml` | UI or API cook per module (`default`, `modules`) |
| `config/suites/<suite>.yaml` | `name`, `include_markers`, `exclude_markers`, `browsers`, `workers`, `retries`, `timeout_minutes`, `agent` |
| `config/load/profiles.yaml` | Locust profiles + thresholds |
| `config/profiles/*.yaml` | Vendor starting states |
| `config/agent.yaml` | Agent: enabled, model, autonomy, budgets, healing thresholds, memory DSN env name |

## `.env` keys

| Key | Meaning |
|---|---|
| `SG_ENV` | Environment name from `root.yaml` (`staging`) |
| `ALLOWED_HOSTS` | Comma list of hosts the framework may open |
| `ADMIN_URL`, `VENDOR_URL` | Panel base URLs |
| `ADMIN_USER`, `ADMIN_PASSWORD` | Admin actor |
| `APPROVER_USER`, `APPROVER_PASSWORD` | Approver actor (different from admin) |
| `VENDOR_USERS`, `VENDOR_PASSWORD` | Vendor account pool |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` (SELECT-only), `DB_PASSWORD`, `DB_SSL` | Database |
| `BROWSER`, `HEADLESS` | Browser defaults |
| `TCMS_URL`, `TCMS_TOKEN`, `RUNNER_NAME` | TCMS live runner |
| `ANTHROPIC_API_KEY`, `AGENT_MEMORY_DSN` | Agent (Phase 5) |

Comments in `.env` go on their own line: python-dotenv reads text after a value as part of it.

## Load order

`root.yaml` → `actors.yaml` → `module-registry.yaml` → `modules/*.yaml` → `setup.yaml` → suite →
`.env` (or `--env-file`) → command-line options. Loaded once per worker and cached.
