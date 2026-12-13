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
| Approve `roadmap.md` + `ARCHITECTURE.md` | Phase 1 start |
| Jenkins agent with Docker, SonarQube URL/token | Phase 0b / CI |
| Admin, approver, 2–3 vendor test accounts; staging URLs | Phase 2 |
| SELECT-only DB user for `qa_1` | Phase 2 |
| TCMS API / owner for the runner contract | Phase 3 |
| Anthropic API key (in `.env` / Jenkins only) | Phase 5 |
| How Services work (screen recording is enough) | Phase 6 |

## 5. Next step

Owner says **"start Phase 1"** → build the real core on `feature/phase-1-core`: constants, enums,
errors, config loader + env, guards, read-only DB engine, HTTP client, events, state, waits, locators
+ fingerprints, `@step`, verified actions, with unit tests. One PR per sensible chunk.

---

## Session log (add a section per session: date, what was discussed, what was decided, what changed)

- **2026-12-14:** this file created on `feature/phase-1-core`.
