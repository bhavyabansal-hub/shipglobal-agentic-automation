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
| **Windows Smart App Control** | Blocks unsigned native add-ons and `.venv\Scripts\*.exe`. mypy runs (uncompiled, `python -m mypy`); import-linter 2.x is blocked, so `scripts/lint_imports_laptop.py` (pure-Python 1.x in `.venv-lint`) stands in. Call tools via `python -m ...` |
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
| ~~Which module first~~ → **Authentication** (D-55) | decided 2026-12-17 |
| Authentication's part of the product bible (`knowledge/bible/authentication.md`) | before Phase 6 |
| How Services work (screen recording is enough) | Phase 6 |
| Product bible export, one file per module, into `knowledge/bible/` (D-53) | Phase 6 (first module earlier if possible) |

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
- **2026-12-16 (later):** Owner said "go for part 2". **Phase 1 chunk 2 built (core 0.2.0): the
  read-only DB engine.** Every connection is made read-only and checked before use, queries are
  checked before they are sent (one SELECT, `%s` params only, LIMIT required), results come back
  as typed rows, params are never logged, one pool per worker. `DbModel` is the base for table
  models (renamed from `BaseModel` in the docs to avoid a clash with pydantic). 201 unit tests pass
  (all with a fake DB; the real staging DB is checked once the owner gives a read-only DB user).
  Next: chunk 3 (events, run state + checkpoints, waits).
- **2026-12-16 (later):** Owner asked how DB models are made and set a permanent rule: **each table
  has its own model with its own queries (D-52)**. Added as a hard rule in `CLAUDE.md`, in
  `db-access.md`, and as an architecture test (file `<table>_model.py`, one `DbModel` with
  `TABLE`, every query reads FROM that table). Proven with a good and a bad sample file.
- **2026-12-16 (later):** Owner: keep models simple, **one flat folder** `domain/db/models/` with
  `vendor_model.py`, `orders_model.py` ... (no module subfolders, no `common/`). D-52 updated; the
  architecture test now also refuses subfolders.
- **2026-12-16 (later):** Discussed Claude Code skills: not part of test runs, but used while
  building (owner agreed). Ran `/code-review` on Phase 1: 4 real bugs in the DB engine, all fixed
  with tests: literal `%%` wrongly refused; different escaping with/without params; `DB_SSL=true`
  did not require or verify TLS (now required + verified, optional `DB_SSL_CA`); connection leak
  when the read-only setup failed. Plan: `/code-review` after every part, aim check at end of
  Phase 1. 205 unit tests pass.
- **2026-12-16 (later):** Owner asked about singleton connections, closing them, and LLD /
  maintenance. Found a gap: `close_database()` existed but nothing called it yet (planned for the
  Phase 2 pytest teardown); added an automatic close at process exit as a safety net (core 0.2.2).
  Explained the connection limits and the design principles used. 206 unit tests pass.
- **2026-12-16 (later):** Owner asked whether the scripts run on a Mac. Checked: no OS-specific code
  (paths via pathlib, UTF-8 everywhere, Windows-only packages marked `win32` in the lock file, the
  agent's local socket is 127.0.0.1 via `multiprocessing.connection`). Added ruff `PTH` rule (paths
  only through pathlib) and macOS/Linux setup steps in `06-operations/setup.md`. Not yet run on a
  real Mac; Jenkins (Linux Docker) proves the Unix side on every build.
- **2026-12-16 (later):** Owner said "continue". **Phase 1 chunk 3 built (core 0.3.0):** event bus
  (live step updates; a broken listener never stops a run), run state (run id shared by all
  workers, unique names, "did this run create it?" guard, checkpoints for resume; one file per
  worker), waits (`poll_until`, `wait_for_cron`; the only place allowed to sleep). 236 unit tests
  pass. Code review run on chunk 3.
- **2026-12-16 (later):** Code review of chunk 3 found 6 issues, all fixed with tests (core 0.3.1):
  parallel workers each made their own run id (now made once in the main process, proven with 2
  real workers); names could repeat after `--resume`; a forked process could overwrite another's
  state file (now one file per process); Windows file-lock errors (now retried); `poll_until`
  treated 0 as "not yet" (now documented: ask for the condition); unchecked run id path. 241 unit
  tests pass.
- **2026-12-16 (later):** Owner asked for a second full code review: no important findings. Owner
  said "continue". **Phase 1 chunk 4 built (core 0.4.0):** browser per worker, one context per
  actor, saved logins (`.auth/`, expire after 8 h), fresh / persistent / attach modes, vendor
  account leases (lock files, shard slices), navigator with host guard before and after, observer
  (errors, failed requests, dialogs, tabs; redacts passwords, tokens and account names; stops the
  next step if a click left staging). Login screens are given by the ui layer (core stays
  ShipGlobal-free). 16 real-browser tests against a local fake app; 257 unit tests pass.
- **2026-12-16 (later):** Code review of chunk 4 found 7 issues, all fixed with tests (core 0.4.1):
  two workers could lease the same vendor (now OS file locks, freed even after a crash; proven
  with a real crashing process); Windows lock-file errors; a half-written saved login broke logins
  (now atomic + auto-recover); the ready check was skipped with a reused login and failed on
  redirects; persistent mode clashed on one profile folder; e-mails could slip through redaction
  when URL-encoded or upper-case. 263 unit tests pass (22 in a real browser).
- **2026-12-17:** Owner asked what happens in TCMS after cases and scripts exist (answer: sync
  marks cases automated, Run button -> local runner -> live steps -> result per case, tester
  answers agent questions), whether the agent works by itself (yes: L1 memory and L2 Claude fix
  most problems alone; L3 asks a person only as last resort, only where one is present, 10 min
  timeout, Jenkins never asks), and whether it can be "perfect" (no honest promise: live heals are
  automatic, real bugs are never hidden, permanent script changes need one approval click,
  everything is measured; auto-merge of locator-only fixes can be decided later on real data).
  Owner said "continue with part 5". **Phase 1 chunk 5 built (core 0.5.0):** smart locators
  (visible + enabled + unique, fallback grace period, drift log, cache, element descriptions for
  the healer), checks and `@step`, skills with strict typed inputs, the help desk with all safety
  rules, verified actions (each proves its effect), BasePage / BaseComponent / Route. New
  architecture checks: locators only in `*_locators.py`, every public page/flow method is a
  `@step`, flow steps have an effect. 292 unit tests pass.
- **2026-12-17 (later):** Code review of chunk 5 found 9 issues, all fixed with tests (core 0.5.1):
  a slow "Create" click could be clicked twice after a heal (now the effect is re-checked first);
  "not visible" checks could pass while the page was changing or matched twice; clicks on pages
  that change by themselves (clocks) counted as verified; a missing `{order_id}` was searched as
  text (now an error at once); an unbuildable agent candidate crashed the action; the observer's
  dialog count could be fooled; skills refused dates/enums; non-core errors left steps open;
  admin routes could match vendor pages on another host. 303 unit tests pass.
- **2026-12-17 (review 2):** Owner asked for a full code review of everything built so far and to
  fix any real problem now, before the code grows. Review found 5 issues, all real, all fixed
  with tests (core 0.5.2): a safety stop (browser left staging) raised during agent help was
  turned into a normal "element not found" error; a page step marked `skill=True` without
  `effect=` was listed as READ_ONLY (recovery could have used a data-changing step); `click(expect=)`
  passed when the expected toast was already on screen; `~has_text(...)` passed when the element
  was missing (error page); a click that raised after reaching the app could be clicked again.
  While fixing, one more gap showed up and was fixed: after the agent closed a popup, its own page
  change counted as the click's effect. Rule now: a click that happened with no `expect=` is
  never retried, so every data-changing click should give `expect=`. 310 unit tests pass.
- **2026-12-17 (alignment review):** Owner asked whether everything built matches the aim. Answer:
  yes, all hard rules and hooks H1-H9 hold; gaps: `HttpClient` is in the Phase 1 scope and core
  contract but missing from the chunk plan (now added to chunk 6), mypy / import-linter never run,
  work not committed, panel names `admin` / `vendor` hard-coded in core (optional fix in chunk 6:
  panels from config). Owner committed the work and said "do the next step yourself".
  **mypy + import-linter now run on the laptop** (core 0.5.3): mypy strict found 34 type errors,
  all fixed (0 left, no behaviour change); import-linter 9 contracts kept, 0 broken, and proven to
  catch a planted violation. `types-PyMySQL` added to dev deps. 310 unit tests pass.
  Next: chunk 6 = widgets, visual compare, reporting, `doctor`, `new-module` + `HttpClient`.
- **2026-12-17 (product bible):** Owner asked whether to build a RAG or give an API for the
  company's product bible (detailed info on every module: what it does, why, who uses it, its full
  journey; no checks, no bugs). Advised neither for now. **D-53:** export it as one file per module
  to `knowledge/bible/<m>.md` (personal data and secrets removed); when a module starts, it is read
  to write `docs/04-modules/<m>.md` with proposed business rules that a person approves; the bible
  is never an oracle by itself. RAG reconsidered only if it can't be split by module, and never
  for expected values. Open item: owner to export the first module's part (format, size, sensitive data?).
- **2026-12-17 (chunk 6):** Owner committed and said: start chunk 6 with panels from config; the
  first module is **Authentication** (D-55, replaces Services as first; D-05 updated). **Phase 1
  chunk 6 built (core 0.6.0):** panels from `root.yaml` (D-54; a new panel = one config line + its
  URL, no code), HTTP client (staging-only incl. redirects, token refresh, redacted captures),
  widgets (dropdown, hidden select, date, tabs, dialog, table paging, carousel, toast), visual
  compare (baselines on Linux only), reporting (classifier, exit codes, JUnit / HTML / summary /
  JSON, bug reports), `doctor` (also stage 1 preflight) and `new-module`. Found and fixed while
  building: a dropdown pick could pass without picking (search text = option), the import
  contracts for pymysql/playwright would have failed as soon as any layer imported core.
  372 unit tests pass. Phase 1 is built; next: code review of chunk 6, then Phase 2 (needs test
  accounts, staging URLs, read-only DB user) and `new-module authentication` once its bible part
  is in.
- **2026-12-17 (chunk 6 review):** Owner asked for a proper code review before giving staging URLs
  and DB details. `/code-review` of chunk 6 found 11 real issues, all fixed with tests (core
  0.6.1): `find_row` could pick ORD-12 for ORD-1 and gave up on tables still loading; `open_tab`
  failed on the open tab; `show_slide` thought off-screen slides were shown; a run with zero tests
  was green; a known-bug test broken by anything (e.g. a missing locator) stayed green; JUnit could
  be invalid XML for Jenkins; a missing visual baseline was silently created on Linux (CI could
  never fail); HTTP captures could keep tokens (jwt, numeric otp, escaped quotes); `HttpClient`
  could be pointed at any host; doctor flagged memory DBs whose name only contained the product
  schema. 391 unit tests pass. Next: owner fills `.env` (URLs, hosts, read-only DB user) and runs
  `doctor`; then Phase 2.
- **2026-12-17 (chunk 6, second review):** Owner was unhappy that the first review found 11
  problems ("you are not coding by thinking properly") and asked for another review. Cause agreed:
  code was written for the happy path, tests only checked what was expected to work. New way of
  working: before each piece, list how it can lie or break (false pass, wrong match, slow page,
  already done, CI vs laptop, secrets, guard bypass), write those tests first, and prove each test
  by undoing the fix. Second review found 12 more real issues, all fixed (core 0.6.2), each proven
  (15/15 tests fail when their fix is undone; 2 weak tests found that way and strengthened).
  Panel markers now come from `root.yaml` only. 411 unit tests pass.
- **2026-12-17 (why issues keep coming):** Owner asked why issues keep appearing. Root causes
  agreed: parts built too big before review; failure cases not listed before coding; round-1
  fixes were themselves rushed (5 of the 12 round-2 issues were in those fixes); widgets built
  for UI libraries never seen on ShipGlobal staging. Rule added to `CLAUDE.md` ("How to build").
- **2026-12-17 (chunk 6, third review):** Owner asked for another review. 9 findings, all real;
  built the new way (tests first and seen failing, then the fix, then each fix undone to prove its
  test: 15/15). One finding was caused by the round-2 change (panel markers moved out of
  pyproject broke the architecture marker checks). Working this way found 2 more gaps the
  reviewer missed (fade and z-index carousels) and 4 weak tests, all strengthened. Judgement
  calls: `pincode` / `pin_code` kept readable (Indian postal code); overlays on a slide that are
  not its own wrapper are not accepted (would let a covered slide pass). Core 0.6.3, 445 tests.
- **2026-12-17 (chunk 6, fourth review):** Owner: "fix all the real issues it finds". 11 findings,
  all real, fixed test-first and proven (18/18 tests fail when their fix is undone). Thinking
  about how each fix could fail changed 3 of the reviewer's suggestions: a missing table now
  raises a different error than a missing row (the suggested fix would still let
  `pytest.raises(LocatorNotFoundError)` pass on an error page); the login token is also scrubbed
  from calls already kept; route panels are checked on first use (routes are built before
  settings load). Core 0.6.4, 471 tests.
- **2026-12-17 (fifth review, loop until clean):** Owner: the approach was wrong (built too much
  before reviewing, coded without first thinking what to build); review again and again until
  all issues are fixed, without drifting from the aim. Round 5: 11 findings, all real (several in
  chunk 5 code: steps / checks). Fixed test-first, 21/21 proven. Judgement calls: the stale-toast
  fix needed a small design addition (`Check.before_action`: event checks remember what was on
  screen before the action) and `wait_for_toast` was removed (it waits after the action, so it
  can never tell an old toast from a new one); the hook was first named `before` and clashed with
  widget attributes, caught by the full suite. Core 0.6.5, 493 tests. mypy could not run (Smart
  App Control blocked its librt DLL today).
- **2026-12-17 (sixth review):** 4 findings (down from 11), all real; one was a gap in the
  round-5 toast fix (a container / countdown changing its text made an old "Saved" look new).
  The other 3 were all "row not there" said without proof in `find_row`. Judgement call: a table
  with no data row at all now needs the module's `loaded=` proof to count as empty (a slow fetch
  without a loader and a div grid without row roles look the same); a false fail at worst.
  The proof run found one weak test (unreadable pager), added. Core 0.6.6, 503 tests.
- **2026-12-17 (seventh review):** Owner: keep going until a round finds nothing. 8 findings,
  7 real and fixed (core 0.6.7, 515 tests, 12/12 proven). Not changed (judgement, owner to
  confirm): "a step result whose element is surely absent (error page) should be failed / app
  bug". Kept as broken (round 5): a missing element is either the app being wrong or our
  locator being stale; broken is never green (a known bug never passes on it) and still fails
  the run, so the human decides with the evidence. The first empty-state fix was too broad
  (a 1-column table's single row looked like a message row); the full suite caught it.
- **2026-12-17 (eighth review):** 6 findings, all real; 2 were in round-7 fixes (aria-rowcount
  is the whole table's count, so every paged ARIA grid was refused; the empty-state rule missed
  tables with a <td> header). Judgement calls: empty-state words ("No records", "No data",
  "Nothing found") are matched like the loading words, only to ask for `loaded=` proof (a
  false fail at worst); a missing visual baseline now raises instead of returning ok=False.
  Core 0.6.8, 526 tests, 14/14 proven.
- **2026-12-18 (ninth review):** 8 findings, all real. Pattern seen: 4 were again in
  `find_row`'s guesses of "table finished loading" (each round patched a guess, the next found a
  new edge). Decision (owner to confirm): stop guessing. `find_row` requires `loaded=`, the
  module's own proof (false while loading); the empty-state rules are removed. That is less code
  and follows the owner's rule "don't guess the product". Also fixed: pytest.raises mismatch /
  pytest.skip classification, BasePage.open panel + landing check, visual baselines only via the
  run switch `SG_UPDATE_BASELINES`. Core 0.6.9, 529 tests, 11/11 proven.
- **2026-12-18 (tenth review):** 8 findings, all real; 1 was in the round-9 "text outside a
  row" check (it also fired on "No orders match ORD-1"), replaced by a structural check (no row
  elements at all). Judgement calls: RowNotFoundError now judges the app (loaded= proves it);
  aria-disabled on an ancestor does disable a button (ARIA, and Playwright will not click it),
  only a far `disabled` class is ignored. Core 0.6.10, 537 tests, 10/10 proven.
- **2026-12-18 (eleventh review):** 6 findings, all real (fewer, and smaller). 1 corrected a
  round-10 fix (an early sure answer could judge a page that kept changing: now the step looks
  again briefly, else broken). Rule applied throughout: when the framework cannot tell, the
  result is "broken", never "app wrong" (on_page not ready, replaced toasts, laptop visual
  compare). Core 0.6.11, 541 tests, 7/7 proven.
- **2026-12-18 (twelfth review):** 2 findings, both real. `find_row` `next_page=` required (like
  `loaded=`: a choice said on purpose, never a default that judges the app). `on_page` round-11
  fix narrowed: a sure mismatch on the right URL is an app bug, only an unjudgeable ready check
  is broken. Core 0.6.12, 543 tests, 3/3 proven.
- **2026-12-18 (thirteenth review):** 3 findings, all real: locator cache file leaked filled
  values (now: secrets stay in memory), `sgauto.generators` missing from the framework list
  (now a rule: only test layers judge, any other sgauto package is framework), a late pager
  read as the last page (now held to the same settle time as rows). Core 0.6.13, 546 tests,
  3/3 proven.
- **2026-12-18 (fourteenth review):** 3 findings, all real (2 security): `pass` / `pw` field
  names, login headers on cross-host redirects, `set_date` with datetimes / unseen input types.
  Per "don't guess the product", unseen date/time inputs are refused, not built. Core 0.6.14,
  556 tests, 5/5 proven.
- **2026-12-18 (fifteenth review):** 4 findings, all real: a possible double submit (toast
  proof that cannot be judged + agent retry), unchecked results offered "app bug" at the help
  desk, doctor vs persistent mode, other login headers on redirects (round-14 fix widened to an
  allowlist). Core 0.6.15, 560 tests, 5/5 proven.
- **2026-12-18 (sixteenth review):** 2 findings, both real: a shared `toast_shown` check kept
  one action's memory (new `after_action` hook pairs with `before_action`), and a page turn
  could be proven against a "Loading..." snapshot. Core 0.6.16, 563 tests, 5/5 proven.
- **2026-12-18 (seventeenth review):** 3 findings; 2 real and both in my own recent fixes
  (round-10 default ports broke http -> https; round-16 single memory slot broke nested use).
  1 wrong (`combined` IS reserved) but it showed a test gap, closed. Lesson: a fix's own failure
  list must include how it changes cases that worked before. Core 0.6.17, 565 tests, 4/4 proven.
- **2026-12-18 (owner decision):** stop the review loop after round 18; freeze core and go to
  real staging (`doctor`, then check widgets against the Authentication pages). Why findings
  kept coming: (1) `find_row`, toasts and step certainty guessed UI not seen yet, so every rule
  had a counterexample; (2) fixes patched the reported case, not the class (redirect headers,
  ports, toast memory), and some broke cases that worked; (3) each fix added code to review.
  From now on: fix the class, list what the fix could break, verify on real pages, build one
  small part at a time.
- **2026-12-18 (eighteenth and last review):** 4 findings, fixed as classes: every "no more
  pages" answer holds still (gone or disabled), every change-proof snapshot must be real
  (carousel, like table rows), every text in any report field redacted. `loaded=` must be false
  while any page loads: contract only, to verify on real tables. Core 0.6.18, 567 tests, 4/4
  proven. Review loop closed: rounds 5-18 fixed ~70 real issues.
- **2026-12-18 (owner, D-56):** the owner shared the API repo's config: URLs and actors in
  `root.yaml`, `.env` only for DB (and Redis). There is also a **franchise panel**, to be
  automated like admin and vendor (UI and API). API URLs differ from the UI URLs. A first version
  kept accounts in `actors.yaml`, URLs of the UI only and a `login_route` per actor; the owner
  asked why not one file, where the API URLs are, and how one login route scales to many routes.
  Decided: one `root.yaml` (staging_domain, UI `panels`, `apis`, `actors` with test accounts),
  `.env` only DB credentials (real API tokens later), no routes in config (each module's
  `domain/routes`, login page included). The owner said the API passwords are staging test
  passwords (not real). Guards kept: off-staging host = safety stop, account values redacted,
  maker / checker must differ. Core 0.7.0, 596 tests. Waiting for: the three UI URLs, the
  franchise API URL, the test accounts per actor (separate ones per admin role?), how the
  franchise panel logs in, what Redis is used for in the API repo.
- **2026-12-18 (owner): the three panels.** **Admin** = ShipGlobal's own company panel (orders,
  shipments, bagging, everything internal), with its **own admin API**. **Vendor** and
  **franchise** panels are for customers. A **franchise** is a vendor who took a ShipGlobal
  franchise: in the franchise panel he has his own customers, whose orders are placed there. The
  vendor and franchise panels differ; both are managed from the one admin panel. All three get
  UI, API and load testing; API endpoints in their own folder like the API repo. Owner answers:
  a franchise is a separate account ShipGlobal creates for a vendor (own KYC); the owner onboards
  his customers, does their KYC and places orders for them (customers never log in: data, not
  actors); the API repo's Partner endpoints are unrelated; phase order left to Claude: chose
  UI -> API -> load (load needs the API clients). Recorded as **D-57**. Step 1 (decision + docs)
  done. Owner: endpoints of admin, vendor and franchise in different files, likewise everything
  per face; then a proper code review. Step 2 done: skeleton + 7 contracts + 3 checks, 12/12
  planted mistakes caught.
  Then `/code-review high` of D-56 + D-57: 2 findings, both real, fixed test-first. (1) A typo in
  a root.yaml account (numeric password, pool without lease, YAML error) printed the password in
  the ConfigError: now errors give place + problem only, no chained error. (2) No way to allow a
  staging host a panel redirects to (login / file host): `extra_hosts` (exact, under
  staging_domain). No finding in the D-57 per-face structure.
- **2026-12-18 (owner): Redis.** The owner has a staging Redis and wants it to clear the
  product's cache when many modules run. Added `REDIS_HOST / PORT / PASSWORD / DB / SSL` to
  `.env.example` (keys only; password redacted like every `*PASSWORD*` key, tested). Open: this
  is a WRITE to staging Redis (the MySQL rule is read-only), so before any code a decision is
  needed: which keys (exact prefixes / patterns, never FLUSHALL / FLUSHDB), when (before a
  module, between modules), staging only, and whether it is shared by other people's runs.
- **2026-12-18: `/code-review` round 20** (owner: review, then move forward): 5 findings, all
  real; 3 were one class (root.yaml values printed by error paths: PyYAML's text with an unquoted
  `*pw`, raw `yaml.safe_load` in tests/conftest and test files, a key below an account), fixed by
  one safe reader + a check banning other YAML loads. Also: unit tests used the live root.yaml
  (would break once filled), and `shipglobal.co.in` passed the staging-domain part count.
- **2026-12-18 (owner): 12-point checklist** put in CLAUDE.md, to check before any work:
  correct implementation, one function per API endpoint, strict response and DB checks (singleton
  connection, closed at exit), fail on wrong status / validation, **no known bugs (D-58)**, same
  coding standards always, business logic apart from API calls, minimal code, queries only in
  models, enums, no hard-coded values, plan before code. Audit of the current code done; fixes
  planned (not coded yet).
- **2026-12-18 (owner): fix the audit gaps + a bug list for developers.** Owner: "once a bug
  fails make a doc for all the bugs found in UI or API, so developers can get them, and scripts to
  run those bugs only, module-wise". Done one part at a time, each test-first and proven by
  undoing it (core 0.8.0):
  - D-58 built: no known bugs anywhere (status, marker, suite, report sections gone);
    `pytest.xfail` is reported broken and refused by the architecture tests.
  - D-59 bug register: every failed test (app bug) kept across runs in `artifacts/bugs/`
    (`BUGS.md` for developers per module, `register.json`); each run also writes `bugs.md`; open
    until its test passes, reopened if it fails again; OS lock for writers AND readers (Windows).
    `python -m sgauto bugs --module <m> [--panel] [--layer ui|api] [--rerun]`. Recording a run
    is wired by the orchestrator's report stage in Phase 2 (tests do not run through it yet).
  - Strict API answers: `expect=` required, `HTTPStatus` only; a wrong status =
    `UnexpectedStatusError` (an app bug, recorded), naming method, endpoint, expected, got.
  - DB closed at the end of every pytest session (each worker); doctor warns when the DB user
    has more than SELECT (privilege names only: MariaDB puts the password hash in SHOW GRANTS).
  - No bare numbers in logic: waits moved to `root.yaml` `defaults.timing_ms`, facts named;
    architecture check. One function per endpoint: architecture check (empty until Phase 8,
    proven on planted code). Host guard: exact hosts only, a wildcard is refused.
  - Found while proving: outcomes given to `RunReport(...)` were not redacted (only `add()`).
- **2026-12-18: `/code-review` round 22** (owner: review again, fix all): 7 findings, all real.
  Three were edges of the new bug register (no Windows retry on write, stale tests blocking
  `--rerun`, typos reading as "no open bugs"); fixed as classes: one shared Windows-safe replace
  for every writer, filters checked against config. Also: an expected 401 re-logged in, an
  expired session counted as an app bug, a password like `admin` would blank names, and
  `retries: 1` in regression / full / nightly broke D-58 (retries now always 0).
- **2026-12-18: `/code-review` round 21** (owner: fix all it finds): 7 findings, all real. Two
  were in the new bug register (redacted test ids used as the key collided, and as rerun targets
  pytest cannot find them): fixed as a class, the register keys on a hash of the real id and
  keeps a runnable node. Also: a non-JSON API body was "broken" (now an app bug), a gateway
  outage would have filled the register (502/503/504 now infra), doctor was red with only API
  URLs, short passwords / logins in URLs could not be redacted (now refused).
- **Open items for Phase 2 (real staging):** check `find_row` (loaded= per page, paging), toast
  check (one-at-a-time libraries, re-mounts), `show_slide`, `set_date`, the "visible() missing =
  app bug" judgement on ready checks, and the round-7 question (a surely-absent result element =
  broken) against the real Authentication pages. mypy: blocked by Smart App Control on this
  laptop; run it in Docker / Jenkins or allow it.
