# ShipGlobal Agentic Automation: Architecture (v4, Python)

> Status: **Draft for approval** · 2026-12-14 · Replaces blueprint v3 (TypeScript).
> The skeleton in this repo matches this file. Every package's `__init__.py` says what belongs in it.
> Related: `03-agent/AGENT.md` (agent rules) · `03-agent/script-aware-agent.md` (agent runtime) ·
> `02-architecture/runner-and-tcms.md` · `02-architecture/data-setup.md` · `01-overview/roadmap.md`.

---

## 1. Goals

1. **Self-healing UI automation first.** Admin and vendor panels, combined in one test when needed.
   The AI agent that heals, recovers and explores is the main goal; the framework is its hands.
2. **Agent-ready from day one.** The hooks the agent needs (fingerprints, steps with
   needs/does/result, verified actions, events, flows as skills) are in the core from the start.
3. **Same layered pattern as our API work.** One-way dependencies, split by **panel → module**.
4. **Built to grow.** A new module adds folders in each layer and never edits another module or the core.
5. **Protected core.** `core` has no ShipGlobal knowledge, so it can be locked after v1.
6. **Runs the same everywhere.** Laptop (headed, live), TCMS live runner, Jenkins (headless Docker).
7. **API-ready.** A fresh API layer is added later without touching the core.
8. **Safe by design.** Staging only, read-only DB, no secrets in code: enforced by code and checks.

---

## 2. Tech stack

| Concern | Tool |
|---|---|
| Language | Python 3.12, typed (`mypy --strict`) |
| Browser automation | Playwright for Python (chromium, msedge, firefox, webkit) |
| Test runner | pytest + pytest-playwright, pytest-xdist (parallel, sharding) |
| Config | YAML + pydantic validation + python-dotenv |
| Database | PyMySQL, read-only pool |
| Load testing | Locust (HTTP users at volume) + a few real Playwright browsers measuring speed |
| Code quality | ruff (lint + format; bans sleeps and direct env reads), mypy, **import-linter** (layer rules), pre-commit |
| Static analysis | SonarQube (quality gate in Jenkins) |
| CI/CD | Jenkins, Docker (official Playwright Python image) |
| Test management | TCMS (our own): live runner + results per case id |
| Agent | Claude API via the official `anthropic` Python SDK (`claude-opus-5-5`) |
| Packaging | `pyproject.toml` + `requirements.lock` (pip-tools) |

---

## 3. Layers

```
  ENTRY        cli            python -m sgauto run | runner | agent | load | doctor
               runner         TCMS live runner (headed, on this machine)
               agent  🧠      heal · recover · ask the human · explore · review
               orchestrator   preflight → plan → auth → provision → execute → report
  SETUP        provisioners   "3 packed orders": UI cook / API cook, chosen by config
  UI           ui.actors      admin · approver · vendor (each its own browser context)
               ui.flows       business tasks = the agent's skills
               ui.pages       page objects + locators (fingerprints)
  SIBLINGS     api (later) · generators · integrations (tcms)
  KNOWLEDGE    domain         enums · routes · messages · SQL models · oracles (rules)
  ENGINE 🔒    core           config · guards · browser · locators · steps · actions ·
                              widgets · db · http · events · state · wait · reporting
  DATA         config/*.yaml · test_data/ · .env (secrets, never committed)
  TESTS        tests/smoke · tests/ui/{admin,vendor,workflows,visual} · tests/api (later) · tests/unit
```

### 3.1 Dependency rules (import-linter fails the build)

Arrows point **down** only. Contracts live in `pyproject.toml` under `[tool.importlinter]`.

| Layer (top → bottom) | May import |
|---|---|
| `sgauto.cli` | everything below |
| `sgauto.runner` | agent, orchestrator and below |
| `sgauto.agent` | orchestrator and below |
| `sgauto.orchestrator` | provisioners and below |
| `sgauto.provisioners` | ui.actors, ui.flows, api, generators, domain, core |
| `sgauto.ui.actors` | ui.flows and below |
| `sgauto.ui.flows` | ui.pages and below |
| `sgauto.ui.pages` · `sgauto.api` · `sgauto.generators` · `sgauto.integrations` | domain, core (these siblings never import each other) |
| `sgauto.domain` | core |
| `sgauto.core` | external packages only |

Extra contracts:
- Admin and vendor page objects are independent (shared parts go to each panel's `common/`).
- Only `core` (its DB engine) imports `pymysql`.
- `domain`, `generators` and `api` never import `playwright`.
- Only `agent` (and runner/cli above it) imports `anthropic`.
- Outside `core`, code imports `from sgauto.core import ...` only, never deep paths
  (checked by `tests/unit/test_architecture.py`).
- Nothing in `src/` imports tests.

### 3.2 Role of each layer

| Layer | Job | Must NOT |
|---|---|---|
| `cli` | The one command used by laptops, Jenkins and the runner | Contain test logic |
| `runner` | TCMS live runner: poll jobs, run headed, publish steps and results | Decide test results |
| `agent` | Heal, recover, ask the human, explore, review, report | Be required for tests to run; edit assertions |
| `orchestrator` | One run: stages, exit codes, artifacts | Contain test logic |
| `provisioners` | Prepare prerequisite data through a UI or API cook | Assert; be collected as tests |
| `ui.actors` | One class per role, own isolated browser context, exposes module flows | Know about tests |
| `ui.flows` | A business task over pages, every step verified (agent skills) | Assert test expectations |
| `ui.pages` | How to use one page; locators only in `*_locators.py` | Make business decisions, call the DB |
| `api` | Later: endpoint catalog + one client function per endpoint | Assert |
| `generators` | Builders (unique valid data), matrices (edge cases) | Open a browser or the DB |
| `integrations` | Optional outside systems (TCMS) | Break a run when unavailable |
| `domain` | Product knowledge: enums = DB values, routes, messages, SQL models, oracles | Touch the browser |
| `core` | Engine (section 4) | Know any ShipGlobal page, table or rule |
| `tests` | What to verify: Arrange → Act → Assert (UI + DB) | Hold locators, SQL, URLs, credentials, sleeps |

---

## 4. File structure

```
shipglobal-agentic-automation/
├── pyproject.toml          # deps, pytest markers, ruff, mypy, import-linter contracts, coverage
├── requirements.lock       # exact versions (pip-compile); Docker and Jenkins install from it
├── Dockerfile              # official Playwright Python image, same on laptop and Jenkins
├── Jenkinsfile             # PR pipeline: lint → types → architecture → unit → (suite) → SonarQube gate
├── jenkins/                # post_deploy, nightly, load pipelines
├── sonar-project.properties
├── .pre-commit-config.yaml # ruff + import-linter before every commit
├── .env.example            # keys only; the real .env is git-ignored
├── .github/                # CODEOWNERS, PR template
├── .claude/settings.json   # Claude Code permissions (deny .env; core lock after v1)
├── CLAUDE.md               # rules for Claude Code sessions
├── README.md
│
├── config/                 # YAML only
│   ├── root.yaml           # environments, defaults, timeouts, viewport, timezone
│   ├── actors.yaml         # roles → panel, login route, env-var NAMES, pool
│   ├── module-registry.yaml
│   ├── setup.yaml          # ui | api cook per module
│   ├── agent.yaml          # agent budgets, autonomy level, confidence thresholds
│   ├── modules/            # one YAML per module
│   ├── suites/             # smoke, sanity, regression, full, cross_browser, known_bugs,
│   │                       # visual, nightly, explore
│   ├── load/profiles.yaml  # light, normal, peak + thresholds
│   └── profiles/           # vendor starting states
│
├── src/sgauto/
│   ├── cli.py · __main__.py
│   ├── core/               # 🔒 ENGINE
│   │   ├── config/         # loader (once, validated); env.py = only reader of the environment
│   │   ├── constants/      # timeouts, browsers, tags, suites, confidence, strategy kinds, error codes
│   │   ├── errors/         # Safety, Config, infra ("test broke"), AppBehaviour ("real bug")
│   │   ├── guards/         # host, SQL, link guards
│   │   ├── browser/        # browser per worker, context per actor, auth cache, account pool,
│   │   │                   # navigator, browser modes (fresh / persistent / attach)
│   │   ├── actors/         # BaseActor
│   │   ├── locators/       # fingerprint, smart locator, strategy registry, cache, drift log
│   │   │   └── strategies/ # label, role, placeholder, near_text, css (agent adds vision)
│   │   ├── steps/          # @step(needs, does, result): agent hook
│   │   ├── actions/        # verified click/fill/select/check/upload, UI signals
│   │   ├── widgets/        # date picker, searchable dropdown, dialog, table, toast ...
│   │   ├── base/           # BasePage, BaseComponent
│   │   ├── db/             # read-only pool, query runner, BaseModel
│   │   ├── http/           # API-ready client (login, token refresh, host guard, capture)
│   │   ├── cache/ · state/ · wait/ · utils/
│   │   ├── events/         # typed event bus: agent hook
│   │   ├── logging/        # logger + secret redaction
│   │   └── reporting/      # summary, failure classifier, bug report, JUnit/HTML
│   ├── domain/             # constants/, routes/, messages/, db/models/, oracles/ (per module)
│   ├── ui/
│   │   ├── pages/{admin,vendor}/{common,<module>}/   # <name>_page.py + <name>_locators.py
│   │   ├── flows/{admin,vendor}/{common,<module>}/
│   │   └── actors/
│   ├── api/{admin,vendor}/  # RESERVED (later)
│   ├── generators/{builders,matrices}/
│   ├── provisioners/       # per need: ui cook + api cook, same return type
│   ├── integrations/tcms/  # job client, live publisher, case sync
│   ├── orchestrator/stages/
│   ├── agent/              # loop, tools, healer, recovery, human, memory, modes
│   └── runner/             # TCMS live runner
│
├── tests/
│   ├── conftest.py
│   ├── unit/               # framework tests (no browser): architecture guards, core unit tests
│   ├── smoke/
│   ├── ui/{admin,vendor,workflows,visual}/
│   └── api/                # RESERVED (later)
├── loadtests/              # Locust
├── scripts/ · templates/module/ · test_data/files/
├── docs/                   # this library
└── (git-ignored) .venv/ · artifacts/<run-id>/ · .auth/ · state/ · logs/
```

---

## 5. Combined (admin + vendor) testing

- A test asks for actors: `def test_x(admin, approver, vendor): ...`. Each is its own isolated
  Playwright `BrowserContext` with a cached login (storage state). No logging out to switch users.
- Actors group flows by module: `admin.services.make_live(...)`, `vendor.services.open(...)`.
- Vendor accounts are leased from a pool, so parallel tests never share a vendor.
- Folders: `tests/ui/admin/<m>` admin only · `tests/ui/vendor/<m>` vendor only ·
  `tests/ui/workflows/<m>` combined · `tests/ui/workflows/cross_module` several modules.

## 6. Suites, markers, parallel runs

- Every test has one level marker (`smoke` / `sanity` / `regression`), its type (`ui`), panel
  (`admin` / `vendor` / `combined`) and module (`services`). Optional: `slow`, `visual`,
  `known_bug(id)`, `destructive_staging`, `tcms(case_id)`. Markers are registered in
  `pyproject.toml`; `--strict-markers` rejects unknown ones.
- A suite is a YAML file in `config/suites/`. `python -m sgauto run --suite sanity` runs the sanity
  set of every enabled module. Details: `05-testing/test-suites.md`.
- Parallel: pytest-xdist workers per suite, Jenkins shards, unique data per run, leased accounts.

## 7. Agent-ready core (the hooks)

| Hook | Where | What the agent gets |
|---|---|---|
| Fingerprint per element, captured on passing runs | `core.locators` | Candidates to heal a broken locator |
| `@step(needs, does, result)` on page/flow methods | `core.steps` | Where the test is and what "correct" means |
| Verified actions | `core.actions` | "Test broke" vs "real bug" |
| Typed events | `core.events` | Wakes only on trouble; green runs cost nothing |
| Flows as callable skills | `ui.flows` | Recovers at script speed |
| UI / API cooks | `provisioners` | Can rebuild test data on its own |
| Errors split by meaning | `core.errors` | Failure classification |
| Memory store (separate DB) | `agent.memory` | Learns; a heal verified 3 times becomes permanent |

## 8. Design principles

| Pattern | Where |
|---|---|
| Singleton | config loader, DB pool, logger, event bus (one per worker process) |
| Pooling | DB connections, test accounts, browser per worker + context per actor |
| Caching | config, login storage state, last working locator. **Never** data a test asserts on |
| Facade | actors, the `sgauto.core` public API |
| Factory | actor factory from `config/actors.yaml` |
| Builder | `generators/builders` |
| Strategy | locator strategies, UI/API cooks, suite profiles |
| Template Method | BasePage, BaseComponent, BaseModel |
| Repository / Model | `domain/db/models` |
| Observer | event bus (reporters, TCMS bridge, agent) |
| Pipeline | orchestrator stages |
| Guard / Proxy | query runner, navigator, HTTP client, link guard |

SOLID: one job per package; modules and strategies are added, not edited; small protocols
(`LocatorStrategy`, `Cook`, `Stage`); core defines interfaces, domain and agent implement them.

Naming: `snake_case` modules with a role suffix (`_page.py`, `_locators.py`, `_flow.py`,
`_actor.py`, `_model.py`, `_builder.py`, `_matrix.py`, `_oracle.py`, `_stage.py`, `_cook.py`);
test files `test_<behaviour>.py`. Enum values equal DB/UI values. No fixed sleeps (ruff bans
`time.sleep`).

## 9. Safety

- **Staging only.** Navigator, HTTP client, agent tools and load tests check `ALLOWED_HOSTS`;
  anything else raises `SafetyViolationError` and the run stops (exit 3).
- **Read-only DB, 7 layers:** `02-architecture/db-access.md`. Data is created through the UI (or,
  later, the API), never by writing to the DB.
- **Secrets** only in `.env` / Jenkins credentials; only `core/config/env.py` reads the
  environment (ruff rule); logs are redacted.
- **Ownership:** approve / delete type actions only on data the run created (`core.state`).

## 10. How the core is protected

1. No product knowledge in core → new modules never need core changes.
2. Only `sgauto.core` (its `__init__`) may be imported from outside.
3. import-linter contracts fail the build.
4. `CODEOWNERS`: `src/sgauto/core/` needs a core owner.
5. Core version + changelog; change process in `core-contract.md`.
6. Core unit tests must pass before merge.
7. After v1, `.claude/settings.json` denies Claude Code edits to `src/sgauto/core/**`.

## 11. How one combined test travels (illustrative)

```
python -m sgauto run --suite sanity --module services
  preflight (env, hosts, DB read-only, browsers) → plan (markers, shards) → auth (cached logins)
  → provision (setup.yaml: ui or api cook) → pytest → report → agent (if --agent)

test_vendor_sees_service_after_admin_makes_it_live(admin, vendor, build, db)
  Arrange  spec = build.service(name=unique_name("svc"))
  Act      sid = admin.services.create(spec); admin.services.make_live(sid)
  Assert   vendor.services.is_available(spec.name)              # UI
           db.service.by_id(sid).status == ServiceStatus.LIVE    # DB, read-only
           service_oracle.expected_state(...) == actual          # business rule
```

## 12. Rules for adding things

- **Module:** `python -m sgauto new-module <name>` (Phase 1) → folders in every layer + config +
  registry + marker + doc. No core changes.
- **Page:** `ui/pages/<panel>/<module>/<name>_locators.py` → `<name>_page.py` → route in
  `domain/routes` → used from a flow.
- **DB check:** a static SQL method on the table's model in `domain/db/models/<module>/`.
- **Test:** right folder + required markers (+ `tcms(case_id)` when the case exists in TCMS).
- **Suite:** a new YAML in `config/suites/`.
- **Known bug:** id in `domain/constants/<module>/known_bugs.py` + `05-testing/known-bugs.md`;
  mark the test `known_bug(id)` (strict xfail).
