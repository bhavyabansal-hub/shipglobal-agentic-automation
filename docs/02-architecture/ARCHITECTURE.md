# ShipGlobal Agentic Automation: Architecture (v5, final)

> Status: **Final** · 2026-12-15 · Replaces v4 (2026-12-14). Changes only through a new decision in
> `01-overview/decisions.md`, approved by the owner (D-44).
> The skeleton in this repo matches this file. Every package's `__init__.py` says what belongs in it.
> Agent design: `03-agent/README.md` (start there) · core hooks for the agent: `agent-hooks.md` ·
> runner: `runner-and-tcms.md` · data setup: `data-setup.md` · phases: `01-overview/roadmap.md`.

---

## 1. Goals

1. **Self-healing UI automation.** Admin and vendor panels, combined in one test when needed.
   The **AI agent is the main goal**; the framework is its hands and eyes.
2. **A real agent, not a helper script.** It heals broken locators, recovers when the page is in
   the wrong state, tells "test broke" from "real bug", asks a human when stuck and continues,
   learns from every run, explores new cases, checks visuals and reviews code.
3. **Accurate before clever.** Claude proposes; our code checks, verifies and grades. The agent
   can never turn a failing test green on its own word, and never hides a real bug.
4. **Script first, AI only when needed.** Scripts run without AI; AI is used only when a script
   gets stuck, or once for a module with no scripts: the agent tests it and writes its full script
   suite (D-45, D-46, `03-agent/module-builder.md`). Tests never need the agent.
5. **Same layered pattern as our API work.** One-way dependencies, split by **panel → module**.
6. **Built to grow.** A new module adds folders in each layer and never edits another module or the core.
7. **Protected core.** `core` has no ShipGlobal knowledge and is locked once v1 is proven (§10).
8. **Runs the same everywhere.** Laptop (headed, live), TCMS live runner, Jenkins (headless Docker).
9. **Safe by design.** Staging only, read-only DB, no secrets in code: enforced by code and checks.
10. **API-ready.** A fresh API layer is added later without touching the core.

---

## 2. Tech stack

| Concern | Tool |
|---|---|
| Language | Python 3.12, typed (`mypy --strict`) |
| Browser automation | Playwright for Python (chromium, msedge, firefox, webkit) |
| Test runner | pytest + pytest-playwright, pytest-xdist (parallel, sharding) |
| Config | YAML + pydantic validation + python-dotenv |
| Database (product, read-only) | PyMySQL, read-only pool, only inside `core.db` |
| Agent brain | Claude API, official `anthropic` Python SDK, `claude-opus-5-5` (`03-agent/brain-and-tools.md`) |
| Agent memory | SQLAlchemy Core, shared MySQL schema (separate from `qa_1`) or SQLite (`03-agent/memory-and-learning.md`) |
| Visual compare | Pillow pixel diff in `core.visual`, baselines made in Docker (Linux) only |
| Load testing | Locust + a few real Playwright browsers measuring speed |
| Code quality | ruff (lint + format; bans sleeps and direct env reads), mypy, **import-linter**, pre-commit |
| Static analysis | SonarQube (quality gate in Jenkins) |
| CI/CD | Jenkins, Docker (official Playwright Python image) |
| Test management | TCMS (our own): live runner + results per case id |
| Packaging | `pyproject.toml` + `requirements.lock` (pip-tools) |

---

## 3. Layers

```
  ENTRY        cli            python -m sgauto run | test | runner | agent | load | doctor | new-module
               runner         TCMS live runner (headed, on this machine)
  BRAIN  🧠    agent          coordinator · pilot · triage · fixer · explorer · visual · reader ·
                              reviewer · eval   (built on: brain · tools · guard · judge · healer ·
                              recovery · human · memory · report)
               orchestrator   preflight → plan → auth → provision → execute → report
  SETUP        provisioners   "3 packed orders": UI cook / API cook, chosen by config
  UI           ui.actors      admin · approver · vendor · franchise (each its own browser context)
               ui.flows       business tasks = the agent's SKILLS
               ui.pages       page objects + locators (fingerprints)
  SIBLINGS     api (Phase 8: endpoints catalog + clients per face) · generators · integrations
  KNOWLEDGE    domain         enums · routes + page signatures · messages · SQL models · oracles
  ENGINE 🔒    core           config · guards · browser · observe · locators · steps · skills ·
                              assist · actions · widgets · visual · db · http · events · state ·
                              wait · reporting
  DATA         config/*.yaml · test_data/ · knowledge/ (approved page maps) · .env (never committed)
  TESTS        tests/smoke · tests/ui/{admin,vendor,franchise,workflows,visual} · tests/unit ·
               tests/agent_eval · tests/api/{admin,vendor,franchise,workflows} (Phase 8)
```

### 3.1 Dependency rules (import-linter fails the build)

Arrows point **down** only. Contracts live in `pyproject.toml` under `[tool.importlinter]`.

| Layer (top → bottom) | May import |
|---|---|
| `sgauto.cli` | everything below |
| `sgauto.runner` | agent, orchestrator and below |
| `sgauto.agent` | orchestrator and below (it uses flows as skills, core hooks, domain knowledge) |
| `sgauto.orchestrator` | provisioners and below |
| `sgauto.provisioners` | ui.actors, ui.flows, api, generators, domain, core |
| `sgauto.ui.actors` | ui.flows and below |
| `sgauto.ui.flows` | ui.pages and below |
| `sgauto.ui.pages` · `sgauto.api` · `sgauto.generators` · `sgauto.integrations` | domain, core (these siblings never import each other) |
| `sgauto.domain` | core |
| `sgauto.core` | external packages only |

How the agent reaches into a run **without breaking the arrows**: the core defines small
interfaces (the **hooks**, §7); the agent implements them and plugs in at start-up. The
orchestrator loads the agent's pytest plugin **by name** (`-p sgauto.agent.pilot`), not by import.

Extra contracts:
- The three faces are independent (D-57): admin, vendor and franchise page objects never import
  each other (shared parts go to each panel's `common/`); the same for flows, API clients and the
  endpoint files. `api/<face>` may use only `api/endpoints/<face>.py`; endpoint files import no
  client. Checked by import-linter, and `test_architecture.py` checks that the contracts and the
  folders cover exactly the faces of `root.yaml` and that no `/api/vN/` path is written outside
  `api/endpoints/`.
- Only `core` (its DB engine) imports `pymysql` (the agent memory uses SQLAlchemy, which loads its
  own driver).
- `domain`, `generators` and `api` never import `playwright`.
- Only `agent` (and runner/cli above it) imports `anthropic`.
- Outside `core`, code imports `from sgauto.core import ...` only, never deep paths
  (checked by `tests/unit/test_architecture.py`).
- Nothing in `src/` imports tests.

### 3.2 Role of each layer

| Layer | Job | Must NOT |
|---|---|---|
| `cli` | The one command used by laptops, Jenkins and the runner; starts the agent coordinator when `--agent` | Contain test logic |
| `runner` | TCMS live runner: poll jobs, run headed, publish steps, results and agent questions | Decide test results |
| `agent` | Heal, recover, judge, ask the human, learn, explore, check visuals, review, report | Be required for tests to run; edit assertions, expected values, domain or core |
| `orchestrator` | One run: stages, exit codes, artifacts | Contain test logic |
| `provisioners` | Prepare prerequisite data through a UI or API cook | Assert; be collected as tests |
| `ui.actors` | One class per role, own isolated browser context, exposes module flows | Know about tests |
| `ui.flows` | A business task over pages, every step a verified `@step` (agent skills) | Assert test expectations |
| `ui.pages` | How to use one page; locators only in `*_locators.py` | Make business decisions, call the DB |
| `api` | Phase 8 (D-57): `endpoints/{admin,vendor,franchise}.py` = the only place API paths live; `{admin,vendor,franchise}/<module>.py` = one client function per endpoint, returns the raw response | Assert; build a URL outside `endpoints/` |
| `generators` | Builders (unique valid data), matrices (edge cases) | Open a browser or the DB |
| `integrations` | Optional outside systems (TCMS; mail later) | Break a run when unavailable |
| `domain` | Product knowledge: enums = DB values, routes + page signatures, messages, SQL models, oracles, known popups, dangerous interactions | Touch the browser |
| `core` | Engine + agent hooks (§4, §7) | Know any ShipGlobal page, table or rule |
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
│   ├── root.yaml           # environments (UI + API URLs), defaults, actors + test accounts (D-56)
│   ├── agent.yaml          # agent: levels per place, effort per mode, budgets, thresholds, fix mode
│   ├── modules/            # ONE YAML PER MODULE = its settings: on/off, scripts state,
│   │                       # setup ui/api, own values (D-50); test cases are the tests (D-51)
│   ├── suites/             # smoke, sanity, regression, full, cross_browser, visual,
│   │                       # nightly, explore (no known_bugs suite: D-58)
│   ├── load/profiles.yaml  # light, normal, peak + thresholds
│   └── profiles/           # vendor starting states
│
├── knowledge/              # APPROVED agent knowledge (reviewed via PR): page maps per panel/module
│
├── src/sgauto/
│   ├── cli.py · __main__.py
│   ├── core/               # 🔒 ENGINE
│   │   ├── config/         # loader (once, validated); env.py = only reader of the environment
│   │   ├── constants/      # timeouts, browsers, tags, suites, confidence, levels, strategy kinds, error codes
│   │   ├── errors/         # Safety, Config, infra ("test broke"), AppBehaviour ("real bug")
│   │   ├── guards/         # host, SQL, link guards
│   │   ├── browser/        # browser per worker, context per actor, auth cache, account pool,
│   │   │                   # navigator, browser modes (fresh / persistent / attach)
│   │   ├── observe/        # HOOK: console, network, dialogs, tabs, accessibility snapshot (redacted)
│   │   ├── actors/         # BaseActor
│   │   ├── locators/       # fingerprint, smart locator, strategy registry, cache, drift log,
│   │   │   └── strategies/ # HOOK: fingerprint capture  · label, role, placeholder, near_text, css
│   │   ├── steps/          # HOOK: @step(does, needs, result) + executable checks
│   │   ├── skills/         # HOOK: registry of flow methods the agent may call
│   │   ├── assist/         # HOOK: the "help desk": Trouble → Resolution (agent plugs in here)
│   │   ├── actions/        # verified click/fill/select/check/upload, UI signals
│   │   ├── widgets/        # date picker, searchable dropdown, dialog, table, toast ...
│   │   ├── visual/         # screenshot compare with masks (Pillow)
│   │   ├── base/           # BasePage, BaseComponent
│   │   ├── db/             # read-only pool, query runner, BaseModel
│   │   ├── http/           # API-ready client (login, token refresh, host guard, capture)
│   │   ├── cache/ · state/ · wait/ · utils/
│   │   ├── events/         # HOOK: typed event bus
│   │   ├── logging/        # logger + secret redaction
│   │   └── reporting/      # summary, failure classifier, bug report, JUnit/HTML, bug register
│   ├── domain/             # constants/ (incl. known popups), routes/ (+ page
│   │                       # signatures), messages/, db/models/ (one <table>_model.py per table, flat), oracles/ (per module)
│   ├── ui/
│   │   ├── pages/{admin,vendor,franchise}/{common,<module>}/   # <name>_page.py + <name>_locators.py
│   │   ├── flows/{admin,vendor,franchise}/{common,<module>}/
│   │   └── actors/
│   ├── api/                # Phase 8 (D-57), like the API repo
│   │   ├── endpoints/      # admin.py · vendor.py · franchise.py: Endpoint(method, path), the ONLY API paths
│   │   └── {admin,vendor,franchise}/<module>.py   # one function per endpoint
│   ├── generators/{builders,matrices}/
│   ├── provisioners/       # per need: ui cook + api cook, same return type
│   ├── integrations/tcms/  # job client, live publisher, case sync   · mail/ RESERVED
│   ├── orchestrator/stages/
│   ├── agent/              # 🧠 see 03-agent/agent-architecture.md §3
│   │   ├── coordinator/ · pilot/ · brain/ · prompts/ · tools/ · guard/ · judge/
│   │   ├── healer/ · recovery/ · human/ · memory/ · report/ · modes/
│   └── runner/             # TCMS live runner
│
├── tests/
│   ├── conftest.py
│   ├── unit/               # framework tests (no browser): architecture guards, core + agent units
│   ├── agent_eval/         # golden set: recorded failures + expected verdicts (agent accuracy)
│   ├── smoke/
│   ├── ui/{admin,vendor,franchise,workflows,visual}/<module>/
│   └── api/{admin,vendor,franchise,workflows}/<module>/   # Phase 8: one file per endpoint
├── loadtests/              # Locust, Phase 9: users per face (admin, vendor, franchise) + mixed
├── scripts/ · templates/module/ · test_data/files/ · test_data/baselines/
├── docs/                   # this library
└── (git-ignored) .venv/ · artifacts/<run-id>/ · .auth/ · state/ · logs/
```

---

## 5. Combined testing (admin with vendor or franchise)

Admin is ShipGlobal's own panel; vendor and franchise are customer panels, both managed from the
one admin panel (D-57). The franchise owner places orders for his customers (data, not actors).

- A test asks for actors: `def test_x(admin, approver, vendor): ...` or `(admin, franchise)`. Each is its own isolated
  Playwright `BrowserContext` with a cached login (storage state). No logging out to switch users.
- Actors group flows by module: `admin.services.make_live(...)`, `vendor.services.open(...)`.
- Vendor accounts are leased from a pool, so parallel tests never share a vendor; Jenkins shards
  get separate slices of the pool (`actors-and-sessions.md`).
- Folders: `tests/ui/admin/<m>` admin only · `tests/ui/vendor/<m>` vendor only ·
  `tests/ui/franchise/<m>` franchise only · `tests/ui/workflows/<m>` combined · `tests/ui/workflows/cross_module` several modules.

## 6. Suites, markers, parallel runs

- Every test has one level marker (`smoke` / `sanity` / `regression`), its type (`ui`), panel
  (`admin` / `vendor` / `combined`) and module (`services`). Optional: `slow`, `visual`,
  `destructive_staging`, `tcms(case_id)`. Never `xfail` / `known_bug` (D-58). Markers are registered in
  `pyproject.toml`; `--strict-markers` rejects unknown ones.
- A suite is a YAML file in `config/suites/`. Details: `05-testing/test-suites.md`.
- Parallel: pytest-xdist workers per suite, Jenkins shards, unique data per run, leased accounts.

## 7. Agent hooks in the core (summary)

The agent can only be as good as what the core tells it. These hooks are part of core v1.
Full contracts: `agent-hooks.md`.

| # | Hook | Package | What the agent gets |
|---|---|---|---|
| H1 | **Step contract**: `@step(does, needs, result)` where `needs` and `result` are **executable checks** | `core.steps` | Where the test is, and a machine check of what "correct" means. This is how a heal is told apart from a bug |
| H2 | **Skill registry**: every flow step marked `skill=True`, with typed inputs and its effect (read-only / changes data / irreversible) | `core.skills` | Whole business tasks it can call as tools, at script speed |
| H3 | **Help desk** (`Assist`): core asks "I am stuck, what now?" and waits for an answer | `core.assist` | The moment to heal or recover **inside** a running test. The core re-verifies every answer itself |
| H4 | **Observer**: accessibility snapshot, visible text, console errors, failed requests, dialogs, tabs (all redacted) | `core.observe` | Eyes: what is on the page and why something failed |
| H5 | **Fingerprint capture** on every successful locate | `core.locators` | The memory of each element, used to score candidates when it breaks |
| H6 | **Typed events** | `core.events` | Live steps (TCMS), metrics, reports, learning |
| H7 | **Page signatures** per route (URL pattern + key elements + ready check) | `domain.routes` (types in `core.base`) | "Which page and state am I on?" for recovery |
| H8 | **Run state + checkpoints**: what this run created, which step each test reached | `core.state` | Owned-data checks and resume after a human stop |
| H9 | **Errors split by meaning** | `core.errors` | Infra trouble ("test broke") vs `AppBehaviourError` ("real bug") |

## 8. Design principles

| Pattern | Where |
|---|---|
| Singleton | config loader, DB pool, logger, event bus (one per worker process) |
| Pooling | DB connections, test accounts, browser per worker + context per actor |
| Caching | config, login storage state, last working locator, agent memory snapshot. **Never** data a test asserts on |
| Facade | actors, the `sgauto.core` public API, agent tools |
| Factory | actor factory from `config/root.yaml` `actors` |
| Builder | `generators/builders` |
| Strategy | locator strategies, UI/API cooks, suite profiles, agent modes |
| Template Method | BasePage, BaseComponent, BaseModel |
| Repository / Model | `domain/db/models`, `agent/memory` |
| Observer | event bus (reporters, TCMS bridge, agent) |
| Chain of responsibility | agent ladder L1 → L2 → L3 |
| Dependency inversion | core defines hook interfaces (`Assist`, sinks); the agent implements them |
| Pipeline | orchestrator stages |
| Guard / Proxy | query runner, navigator, HTTP client, link guard, agent tool guard |

SOLID: one job per package; modules, strategies and modes are added, not edited; small protocols
(`LocatorStrategy`, `Cook`, `Stage`, `Assist`, `Check`); core defines interfaces, domain and agent
implement them.

Naming: `snake_case` modules with a role suffix (`_page.py`, `_locators.py`, `_flow.py`,
`_actor.py`, `_model.py`, `_builder.py`, `_matrix.py`, `_oracle.py`, `_stage.py`, `_cook.py`,
`_mode.py`, `_tool.py`); test files `test_<behaviour>.py`. Enum values equal DB/UI values. No fixed
sleeps (ruff bans `time.sleep`).

## 9. Safety

- **Staging only.** Navigator, HTTP client, agent tools and load tests check the allowed hosts (`root.yaml`, under `staging_domain`, D-56);
  anything else raises `SafetyViolationError` and the run stops (exit 3).
- **Read-only DB, 7 layers:** `db-access.md`. Data is created through the UI (or, later, the API),
  never by writing to the DB. The agent memory DB is a different database and preflight refuses a
  memory DSN that points at `qa_1`.
- **Secrets** only in `.env` / Jenkins credentials; only `core/config/env.py` reads the
  environment (ruff rule); logs, snapshots and agent context are redacted.
- **Ownership:** approve / delete type actions only on data the run created (`core.state`).
- **The agent cannot change a result by itself:** every answer from the help desk is re-verified by
  the core; any agent error re-raises the test's original error (`agent-hooks.md` §3).

## 10. How the core is protected

1. No product knowledge in core → new modules never need core changes.
2. Only `sgauto.core` (its `__init__`) may be imported from outside.
3. import-linter contracts fail the build.
4. `CODEOWNERS`: `src/sgauto/core/` needs a core owner.
5. Core version + changelog; change process in `core-contract.md`.
6. Core unit tests must pass before merge.
7. **When it locks (D-39):** core is `0.x` during Phases 1–4 (changes reviewed but allowed). It
   becomes **v1 and locked at the end of Phase 5a**, when the first heal has worked end to end
   through the hooks. From then on `.claude/settings.json` denies Claude Code edits to
   `src/sgauto/core/**`.

## 11. How one combined test travels (illustrative)

```
python -m sgauto run --suite sanity --module services --agent
  cli: start agent coordinator (budgets, memory writer, human channel)
  preflight (env, hosts, DB read-only, memory DSN safe, browsers) → plan (markers, shards)
  → auth (cached logins) → provision (module file `setup:`: ui or api cook)
  → pytest -p sgauto.agent.pilot (each worker plugs the pilot into the core help desk)
  → report → agent triage (failures) → fixer (locator fix branches)

test_vendor_sees_service_after_admin_makes_it_live(admin, vendor, build, db)
  Arrange  spec = build.service(name=unique_name("svc"))
  Act      sid = admin.services.create(spec); admin.services.make_live(sid)
  Assert   vendor.services.is_available(spec.name)              # UI
           db.service.by_id(sid).status == ServiceStatus.LIVE    # DB, read-only
           service_oracle.expected_state(...) == actual          # business rule
```

## 12. Processes at run time

```
 python -m sgauto run --agent            (main process)
 ├── agent coordinator   one per run: budgets, memory writer, human channel (terminal / TCMS)
 ├── orchestrator        stages; starts pytest
 │    └── pytest-xdist workers (1..N)    each: browser + actor contexts + PILOT (agent plug-in)
 │          core help desk ⇄ pilot (L1 memory, L2 Claude) ⇄ coordinator (budget, L3 human)
 └── after pytest        triage · fixer · report   (same process as the coordinator)
```

Without `--agent` there is no coordinator and no pilot: the help desk answers "give up" and tests
fail exactly as plain scripts.

## 13. Rules for adding things

- **Module:** `python -m sgauto new-module <name>` → folders in every layer + config + registry +
  marker + doc. No core changes.
- **Page:** route + page signature in `domain/routes` → `ui/pages/<panel>/<module>/<name>_locators.py`
  → `<name>_page.py` (every public method a `@step` with a `result` check) → used from a flow.
- **Flow (skill):** `@step(..., skill=True, effect=...)` with typed inputs and a `result` check.
- **DB check:** a static SQL method on the table's model, `domain/db/models/<table>_model.py`.
- **Test:** right folder + required markers (+ `tcms(case_id)` when the case exists in TCMS).
- **Suite:** a new YAML in `config/suites/`.
- **Bug found:** nothing to add: the test fails, the run records it in the bug register
  (`05-testing/bug-register.md`, D-58 / D-59); `python -m sgauto bugs --module <m>` lists and
  re-runs them.
- **Agent mode or tool:** a new file in `agent/modes/` or `agent/tools/`, listed in the mode's tool
  allow-list, with golden-set cases in `tests/agent_eval/` (`03-agent/modes-and-reports.md`).
