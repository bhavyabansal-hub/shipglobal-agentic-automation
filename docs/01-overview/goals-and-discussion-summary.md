# Goals and discussion summary

> Status: Current · Updated 2026-12-14 · One page. If a linked doc disagrees, the linked doc wins.

## 1. What we are building

An **AI-driven, self-healing UI automation system for ShipGlobal staging**:

1. **UI first:** admin panel + vendor panel, combined in one test when needed (admin, approver,
   vendor each in their own browser session). Services is the first module.
2. **The agent is the main goal.** It runs on top of our scripts, heals broken locators, recovers
   when the page is not where it expects, asks the tester when stuck and continues, finds new test
   conditions, and never hides a real bug. Tests still run without it.
3. **A strict, long-lasting architecture** with a locked core (`02-architecture/ARCHITECTURE.md`).
4. **Live runs from TCMS:** click Run in TCMS → Chrome opens on the tester's screen
   (`02-architecture/runner-and-tcms.md`).
5. **Jenkins-ready from day one:** Docker, lock file, one command, post-deploy and nightly jobs.
6. **Quality tooling:** SonarQube, ruff, mypy, import-linter; suites (smoke, sanity, regression,
   nightly …); load testing with Locust.
7. **Later: fresh API automation** in the same repo; the core is API-ready.

Target: 95–99 % of runs finish correctly without manual fixes; zero false passes.

## 2. Key decisions (full log: `decisions.md`)

| Topic | Decision |
|---|---|
| Language | Python 3.12 + Playwright for Python + pytest (D-19) |
| Repo | New `shipglobal-agentic-automation`, GitHub (D-16, D-20). The old Selenium vendor repo keeps running |
| Order of work | Architecture first, then self-healing UI, then API (D-28, `roadmap.md`) |
| Data setup | UI cook or API cook per module; the thing under test is always UI (D-22) |
| TCMS | Live runner Option 1 (tester's machine, headed); tests linked by case id; cases not pulled from TCMS (D-21) |
| API | Written fresh later in this repo; old API repo not moved (D-23) |
| CI / quality | Jenkins + Docker (D-27), SonarQube gate (D-24) |
| Load | Locust (D-25) |
| Agent memory | Separate small DB + approved knowledge in git (D-26) |
| Safety | Staging only, read-only DB, secrets only in `.env` / Jenkins |

## 3. Where we are

- **Phase 0a done:** repo skeleton with all layers, import contracts, Docker, Jenkinsfiles,
  SonarQube config, CLI command surface, architecture self-tests, this docs library.
- **Next:** owner reviews and approves the architecture → Phase 0b (doctor, first Jenkins build)
  → Phase 1 core (`roadmap.md`).

## 4. Needed from the owner

| Item | For phase |
|---|---|
| Approval of this architecture | 0b |
| Jenkins agent with Docker; who creates jobs and credentials | 0b |
| SonarQube (or SonarCloud) URL + token | 0b |
| Admin, approver and 2–3 vendor test accounts; staging URLs | 2 |
| SELECT-only DB user for `qa_1` | 2 |
| TCMS API (or its owner) for the runner contract | 3 |
| Anthropic API key (in `.env` / Jenkins only) | 5 |
| How services work (a screen recording is enough) | 6 |
| Team code standards (optional) | any |
