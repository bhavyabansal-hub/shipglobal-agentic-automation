# Decision log

> Newest at the bottom. Status: ✅ decided · 🟡 proposed (waiting for confirmation) · ⏳ open · ❌ replaced.

| # | Date | Decision | Reason | Status |
|---|---|---|---|---|
| D-01 | 2026-12-11 | Stack: Playwright + TypeScript | Original plan | ❌ replaced by D-19 |
| D-02 | 2026-12-11 | Structure follows the API repo pattern: layers split by **panel → module** | Same mental model across teams | ✅ |
| D-03 | 2026-12-11 | Product knowledge (enums, routes, SQL models, rules) lives in `domain`, **not** `core` | New modules never touch core, so core can stay locked | ✅ |
| D-04 | 2026-12-11 | Core is locked after v1 (public API only, import contracts, code owners, versioning) | Owner requirement | ✅ |
| D-05 | 2026-12-11 | **First module: Services.** Marketing out of scope for now | Owner decision | ✅ |
| D-06 | 2026-12-11 | Repo lives in the `Agentic Automation` folder | Owner decision | ❌ replaced by D-20 |
| D-07 | 2026-12-11 | CI/CD: **Jenkins** | Already used for deployments | ✅ |
| D-08 | 2026-12-11 | Suites are YAML profiles selecting tests by marker | Switch suite without code changes | ✅ |
| D-09 | 2026-12-11 | Agent = our own loop on the Claude API (`claude-opus-5-5`) with our own tools built on `core` | Every agent action passes our guards | ✅ |
| D-10 | 2026-12-11 | Automated agent runs never use Claude in Chrome or raw Playwright MCP | Those would skip our safety checks | ✅ |
| D-11 | 2026-12-11 | Docs library in `docs/`, one topic per file | Owner requirement | ✅ |
| D-12 | 2026-12-11 | Load testing with k6 | Same language family as a TypeScript repo | ❌ replaced by D-25 |
| D-13 | 2026-12-11 | Mail checks (emtrap) optional; only if a module sends emails | Services may not send email | 🟡 |
| D-14 | — | How services work (pages, steps, tables, approval) | Owner will explain | ⏳ |
| D-15 | — | Team code standards | Owner will supply; `05-testing/coding-standards.md` applies until then | ⏳ |
| D-16 | 2026-12-14 | Git host: **GitHub** | Existing repos are on GitHub | ✅ |
| D-17 | 2026-12-14 | Build the **script-aware agent** on **this** framework (not on the old Selenium vendor repo): scripts are its skills, memory store for learning, autonomy ladder L0 → L1 → L2 → L3 | The old repo is Selenium/SeleniumBase, not Playwright; the agent needs Playwright features | ✅ |
| D-18 | 2026-12-11 | No trained ML model for healing; memory + similarity scoring + Claude | Works from run 1, explainable | ✅ |
| D-19 | 2026-12-14 | Language: **Python 3.12 + Playwright for Python + pytest** | Team and existing repos are Python; Playwright gives isolated contexts per actor, auto-waits, saved logins, accessibility snapshots for the agent | ✅ |
| D-20 | 2026-12-14 | New repo **`shipglobal-agentic-automation`** (local folder on the owner's Desktop, pushed to GitHub by the owner). The old `Vendor-React-Automation` repo keeps running unchanged until its modules are rebuilt here | A clean base; no half-migrated repo | ✅ |
| D-21 | 2026-12-14 | **TCMS live runner, Option 1 first:** `python -m sgauto runner` on the tester's machine polls TCMS for jobs and runs them **headed** (Chrome visible), sending live steps and results. Option 2 (server + streamed screen) later. Tests link to cases with `@pytest.mark.tcms(id)`; test cases are **not** pulled from TCMS to run | Owner wants to watch runs live; pulling cases from TCMS would make runs fragile | ✅ |
| D-22 | 2026-12-14 | **Data setup by cook:** each prerequisite has a UI cook and later an API cook with the same return type, chosen in `config/setup.yaml` or `--setup`. The thing under test is always done through the UI | Fast, precise failures without messy tests | ✅ |
| D-23 | 2026-12-14 | **API automation is written fresh, later, in this repo** (`src/sgauto/api`, `tests/api`). The old API repo is **not** moved in. Core stays API-ready (`core.http`) | Owner decision | ✅ |
| D-24 | 2026-12-14 | **SonarQube** quality gate in the Jenkins PR pipeline (`sonar-project.properties`) | Owner requirement | ✅ |
| D-25 | 2026-12-14 | Load testing with **Locust** (+ a few real Playwright browsers measuring speed) | Same language as the repo | ✅ |
| D-26 | 2026-12-14 | Agent memory: **working memory in a separate small DB** (`AGENT_MEMORY_DSN`; SQLite on a laptop, never `qa_1`) + **approved knowledge in git** (locator files, page maps) | Resolves the conflict between AGENT.md and script-aware-agent.md | ✅ |
| D-27 | 2026-12-14 | Jenkins-ready from day one: Docker (official Playwright Python image), `requirements.lock`, one command `python -m sgauto`, exit codes, `artifacts/<run-id>/`; secrets as one Jenkins secret file `sg-automation-env` | No CI rework later | ✅ |
| D-28 | 2026-12-14 | Main aim order: **self-healing UI first**, API later. The framework is built agent-ready (`ARCHITECTURE.md` §7) | Owner decision | ✅ |
