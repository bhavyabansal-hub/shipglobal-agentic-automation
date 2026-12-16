# Project history: what we discussed, decided and why

> Status: Current · Kept by Claude Code + owner · **Read this at the start of every session.**
> Curated record of the planning conversations (2026-12-11 … 2026-12-14), so nothing has to be
> explained twice. Decisions themselves are in `decisions.md`; this file keeps the *story and
> reasons*. Never paste secrets, tokens or passwords here. Add a dated section for every new session.

---

## 1. Who we are working with (owner preferences)

| Preference | What it means for Claude |
|---|---|
| Explain in **simple English**, short, with tables or examples | The owner asks "explain in simple terms" often; avoid jargon or explain it |
| **Architecture first, automation after** | Don't build ahead of the agreed phase (`roadmap.md`) |
| **Wait when told to wait** | "Don't do anything" means no edits, no commands that change things |
| **No artifacts / Claude Docs / published pages** | Output stays in the terminal or repo files |
| Professional, optimised, "not random" | Quality gates, clear structure, decisions written down |
| Owner pushes code **their own way** | Don't push, don't change git remotes or credentials unless asked |
| Uses several GitHub accounts | Prefers tokens for switching accounts; Claude explained the safer `https://<account>@github.com/...` + Git Credential Manager option, owner keeps their own way |
| No **global** git config | Set `user.name` / `user.email` per repo only |
| Jenkins not available yet; no Docker on the laptop | Build and run locally first; Jenkins/Docker files wait in the repo |
| Wants one clear work branch | Work on `feature/phase-1-core` (created 2026-12-14 from `main`) |

## 2. Timeline

### 2026-12-11: reading the old repo
- Owner asked Claude to read the old repo `Vendor-React-Automation` end to end (no artifacts).
- Findings (kept here because they shape the new design):
  - It is **Python + Selenium/SeleniumBase**, ~44k lines, 132 tests in 28 files, vendor panel only.
  - Three driver styles (BaseCase, `sb` fixture, custom `browser` wrapper) and **six different
    login implementations**.
  - **Checks that can never fail** (false passes): multibox negatives never assert, 17 consignee
    cases crash yet pytest passes, manifest "removed" check always returns True, a login test passes
    if the URL contains "login".
  - **Writes to the shared QA DB** (KYC approval, wallet credit, channel seeding, `mobile_verified`)
    because there is no admin actor.
  - ~235 fixed sleeps; positional locators (e.g. Print Label = "first row's button", which can pack
    the wrong order after a failed search).
  - No host guard (production not blocked), no CI, unregistered markers.
  - Worth keeping: **the knowledge**: SQL queries, order status flow (1001 Draft → 1002 Ready →
    1003 Packed → 1004 Manifested → 2001 Pickup Open), KYC approval flag rules, app quirks
    (merchant agreement popup, clone pickup bug, multibox "Add Boxes" condition). Its `CLAUDE.md`
    is the best source for these when vendor modules are rebuilt.
- Claude reinstalled Python 3.12 and the old repo's venv (they had vanished, likely OneDrive).

### 2026-12-11 … 12: tools question
- Owner pasted a list of Playwright "skills" (webapp-testing, playwright-cli, …). Verdict: they fit
  Playwright/TypeScript, not the old Selenium repo; the useful idea is "inspect the real page before
  writing a selector", which Claude in Chrome already gives.
- **SonarQube:** works for Python; first advised "later", then the owner asked for it → part of the
  PR pipeline (D-24).

### 2026-12-13: the owner's design docs (`newDocsAim/`)
- 31 docs describing an **AI-driven, self-healing UI automation agent**: admin + vendor panels
  combined, Services module first, locked core, API-repo layer pattern, suites by switch, Jenkins,
  k6, agent with healer/explorer/reviewer, safety (staging only, read-only DB).
- Problems Claude found in them: they called the old repo "Python + Playwright" (it is Selenium);
  TypeScript assumptions everywhere while the language (D-19) was still open; agent memory described
  two ways; Services undefined.

### 2026-12-13: key explanations given to the owner
| Question | Answer agreed |
|---|---|
| Can UI automation run on Playwright? | Yes; Playwright (Microsoft, official Python support) fits better than Selenium: isolated context per user, auto-waits, saved logins, page snapshots for the agent, traces |
| Are we doing API testing here? | Not now. The API is only a **fast way to prepare data** ("ingredients"); the thing under test is always done in the UI |
| What if I want to test the order flow? | Then the order flow is fully UI, every click; the API shortcut is only for *other* tests that need orders |
| Full journey login → pickup through UI only? | Yes: one cross-module journey test with `--setup ui`; plus module tests that point at the exact broken place |
| Won't UI-or-API per module get messy? | No: **cooks** (Strategy pattern). The test asks "give me 3 packed orders"; a UI cook or API cook makes them; choice in `config/setup.yaml` / `--setup` (D-22) |
| Is the agent the main aim? | **Yes.** The framework is the agent's hands; it is built agent-ready from day one (D-28) |
| Add full API automation to the same repo? | Yes, later, **written fresh**: the old API repo is **not** moved in (D-23). `api/` reserved, core API-ready |

### 2026-12-13 … 14: Jenkins, TCMS, live runs
- **Jenkins-ready from day one** (D-27): Docker, lock file, one command, exit codes, artifacts.
  *Why Docker:* a sealed box with exact versions so Jenkins behaves like the laptop; not needed on the
  laptop.
- **TCMS** is the owner's own test case management system.
  - Owner wants: click Run in TCMS → automation runs **live on screen** (not hidden in Jenkins).
  - Agreed: **Option 1 first**: a runner on the tester's machine polls TCMS for jobs and runs
    headed; Option 2 (server + streamed screen) later (D-21).
  - Tests link to TCMS cases with `@pytest.mark.tcms("<id>")`; **cases are not pulled from TCMS to
    run** (fragile, no review); `tcms-sync` tells TCMS which cases are automated.
- Load testing: **Locust** (Python) instead of k6 (D-25).

### 2026-12-14: new repo created (Phase 0a)
- Name **`shipglobal-agentic-automation`**, local folder on the owner's Desktop (OneDrive), GitHub
  `bhavyabansal-hub/shipglobal-agentic-automation`, pushed by the owner (2 commits on `main`).
- Built: 64 packages with purpose docstrings, config YAMLs, import-linter contracts, ruff/mypy/pytest
  config, Dockerfile, Jenkinsfiles, SonarQube config, pre-commit, CLI command surface, architecture
  self-tests, docs moved and updated (D-16 … D-28).
- Bug found after the first push: `.gitignore` `state/` also ignored `src/sgauto/core/state/`; fixed
  by anchoring runtime folders to the repo root; owner pushed the fix.
- Owner noticed "core files missing" (enums, models, constants, HTTP): explained that Phase 0a holds
  folders with purpose notes only; the real files are Phase 1.
- Owner asked to work only in the new repo, on a new branch → `feature/phase-1-core`.
- Owner asked that the discussion history live in the repo → this file.

## 3. Environment facts (no secrets)

| Item | Value |
|---|---|
| Staging (from the docs) | admin `https://avinash2.a.stg.shipgl.in`, vendor `https://avinash2.v.stg.shipgl.in`, DB `qa_1` (the owner switches environments; confirm before trusting) |
| Python | 3.12.10, per-user install; repo venv `.venv` from `requirements.lock` |
| Browser | System Chrome 158 works with Playwright (`channel="chrome"`) |
| **Windows Smart App Control** | Blocks unsigned native add-ons and `.venv\Scripts\*.exe`: mypy and import-linter can't run on this laptop (run in Jenkins/Docker later). Call tools via `python -m ...` |
| OneDrive | Can remove ignored folders (`.venv`, `.env`); keep a copy of `.env` elsewhere |
| Git | Git Credential Manager installed; `gh` not installed; owner manages remotes/tokens |
| Old repo token | The old repo's remote URL contained a GitHub token; Claude advised revoking it. Never copy it anywhere |

## 4. Open items (owner)

| Item | For |
|---|---|
| Jenkins agent with Docker, SonarQube URL/token | Phase 4 (or earlier) |
| Admin, approver, 2–3 vendor test accounts; staging URLs | Phase 2 |
| SELECT-only DB user for `qa_1` | Phase 2 |
| TCMS API / owner for the runner contract | Phase 3 |
| Anthropic API key (in `.env` / Jenkins only) | Phase 5a |
| Test accounts (owner will give later) + read-only DB user | Phase 2 |
| Small shared MySQL schema for agent memory (not `qa_1`); SQLite until then | Phase 5a |
| Which module first while Services info is pending (suggested: vendor orders, knowledge exists) | Phase 6 planning |
| How Services work (screen recording is enough) | Phase 6 |

## 5. Next step

Owner says **"start Phase 1"** → build core v0 on `feature/phase-1-core`, including every agent hook
(`02-architecture/agent-hooks.md`). Suggested order, one PR each: (1) constants, errors, config +
env, guards; (2) read-only DB engine + SQL guard; (3) events, state + checkpoints, waits;
(4) browser sessions, actors, observer; (5) locators + fingerprint capture, `@step` + checks,
skills, help desk, verified actions; (6) widgets, visual, reporting, `doctor`, `new-module`.

---

## Session log (add a section per session: date, what was discussed, what was decided, what changed)

- **2026-12-14:** this file created on `feature/phase-1-core`.
- **2026-12-15:** Claude read all docs again and checked the architecture against every goal in
  `vision.md`. Verdict: the layers, safety, suites, runner and CI design were sound, but the agent
  part had 5 gaps that all sit in the core (which locks): (1) no way for the core to *ask* the
  agent and wait (events are one-way); (2) unclear where the agent runs (inside pytest workers vs
  after the run); (3) `@step` needs/result were only text, and there was no skill list; (4) asking
  a human doesn't work from parallel workers (no keyboard); (5) memory per laptop means Jenkins and
  laptops don't learn together. Also: doc contradictions (auto-fix vs PR, memory, paths, TypeScript
  leftovers), no email slot, no visual-compare tool, account pool across shards, when to lock core.
  Owner: "make the architecture first, properly, full-fledged and understandable, then do anything,
  and don't change it in future." Claude then wrote **architecture v5 (final)**: new
  `02-architecture/agent-hooks.md`; `03-agent/` rewritten as 8 files (README, AGENT rules,
  agent-architecture, healing-and-recovery, brain-and-tools, human-channel, memory-and-learning,
  modes-and-reports; `script-aware-agent.md` merged and removed); ARCHITECTURE, core-contract,
  orchestrator, actors, config reference, roadmap (Phase 0b = final architecture, 5 split into
  5a/5b), testing docs and glossary updated; decisions **D-29 … D-44**; skeleton packages for the
  new core hooks and agent parts; `config/agent.yaml` filled in. Brain API settings were checked
  against the current Claude API reference (Opus 5.5: thinking always on, effort default medium,
  forced tool choice not supported).
- **2026-12-15 (later):** Owner clarified the main idea: the agent should test using our scripts
  and heal itself, and for a module with **no scripts** it should test the module itself and then
  write full, deep scripts for it, **so AI use goes down as testing grows**. Claude explained the
  one limit: the agent can learn how the app behaves, not what is correct; business rules must
  come from a human (TCMS cases, doc, recording or answering its questions), plus one code
  approval per module. Decided **D-45** (script first; AI only when a script is stuck or a module
  has no scripts; `scripts: none/draft/ready` in the module registry) and **D-46** (bootstrap +
  module builder). New doc `03-agent/module-builder.md`; roadmap Phase 6 now builds Services with
  the builder.
- **2026-12-15 (later):** Owner approved the plan ("go ahead"). **Phase 1 started**, chunk 1 of 6
  built: core constants, error hierarchy (with exit codes), config loader (`env.py` is the only
  environment reader; pydantic validates every config file and rejects unknown keys; secrets are
  `SecretStr`), host / link / SQL guards. 165 unit tests pass, ruff clean; mypy and import-linter
  still can't run on this laptop (Smart App Control). Nothing committed: the owner commits and
  pushes their own way. Next: chunk 2 (read-only DB engine).
- **2026-12-16:** Owner asked to understand the whole structure before part 2; Claude explained it
  in simple terms (company picture: boss cli, manager orchestrator, agent, workers tests, skills
  flows, hands pages, knowledge domain, engine core) and answered 8 questions (agent testing on its
  own, is the design complete, can the project be handled, ways to run manifest tests, suites and
  load, browser/login, E2E value, API + UI together). Owner decided: **D-47** one command
  `python -m sgauto test <module>` (scripts → agent explores edge cases → new cases + scripts);
  **D-48** test cases are written in this repo (`testcases/<module>.yaml`, one file per module, owner's choice) and inherited by TCMS, and their
  expected results are the agent's business rules; **D-49** mobile automation later in a separate
  repo. Test accounts: owner will give them later. New doc `05-testing/test-cases.md`, folder
  `testcases/` with template, package `domain/testcases` (model + loader in Phase 1).
- **2026-12-16 (later):** Owner found the config layout confusing (registry, setup, module settings
  and test cases in different places). Claude explained `config/` (settings = HOW to run) vs test
  cases (WHAT to test). Owner decided **D-50**: one file per module holds everything about it,
  `config/modules/<module>.yaml` (on/off, scripts state, setup ui/api, settings, test cases).
  Removed `config/module-registry.yaml`, `config/setup.yaml`, the `testcases/` folder and
  `domain/testcases`; default setup moved to `root.yaml`; the config loader now validates module
  files and test cases at start-up (case id format, unique ids across modules, file name =
  module). 171 unit tests pass.
- **2026-12-16 (later):** Owner: config must be only config, and test cases should be written like
  the API repo (`tests/vendor/kyc/test_file_upload.py`: test function = case). Discussed against
  the aims: one truth, no drift; gap = the agent needs "what is correct" before scripts exist.
  Decided **D-51**: test function IS the test case (docstring + asserts + `tcms(id)`); business
  rules in section 2 of `docs/04-modules/<m>.md`; manual cases in TCMS; `tcms-sync` collects tests
  via pytest. Removed YAML test cases (`TestCase`, `cases:`); added architecture checks (every test
  has docstring, tcms id, markers; every module doc has Business rules). 171 unit tests pass.
