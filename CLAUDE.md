# ShipGlobal Agentic Automation: rules for Claude Code

Self-healing UI automation (admin + vendor panels, staging) with an AI agent on top. Python 3.12 +
Playwright + pytest. API automation comes later, written fresh in `src/sgauto/api` (D-23).

## Before any work
1. Read `docs/01-overview/project-history.md` (what was discussed, owner preferences, open items),
   then `docs/README.md` and the docs for the area you touch. **The docs are the decisions.**
2. Current phase: see `docs/01-overview/roadmap.md`. Don't build ahead of the agreed phase.
3. Owner preference: no artifacts, no Claude Docs or published pages from these chats. Output stays
   in the terminal or in files in this repo.

## Hard rules
- **Architecture:** layers in `docs/02-architecture/ARCHITECTURE.md` §3; dependencies point down
  only (import-linter contracts in `pyproject.toml`). Outside core: `from sgauto.core import ...`.
- **Architecture v5 is final** (D-44): `Final` docs change only through a new decision approved by the owner.
- **Core is locked after v1** (v1 = end of Phase 5a, D-39). Changes only through
  `docs/02-architecture/core-contract.md`. Agent hooks: `docs/02-architecture/agent-hooks.md`.
- **Staging only.** **DB read-only** (SELECT only, never write test data to the DB; use a
  provisioner through the UI/API). **No secrets** in code, docs, logs or chat; never read `.env`.
- **One DB model per table** (D-52): `domain/db/models/<table>_model.py` (flat, no subfolders), one `DbModel` class
  with `TABLE = "<table>"`, and its queries read FROM that table only. Checked by the architecture tests.
- Locators only in `*_locators.py`, as fingerprints; a match must be visible, enabled, unique.
- No `time.sleep` and no direct `os.getenv` / `os.environ` outside `core/config/env.py` (ruff bans).
- Every action verifies its effect; every assertion must be able to fail; known bugs are strict xfail.
- Every test: level + `ui` + panel + module markers (registered in `pyproject.toml`).

## How to build (owner's rule, 2026-12-17)
- **One small part at a time**, reviewed before the next (never a whole chunk, then review).
- **Before code:** write the part's failure list: how it can pass falsely, match the wrong thing,
  break on a slow page, on something already done, on CI vs laptop, leak a secret, or be
  bypassed. Tests for that list come first.
- **Prove every test:** undo the fix (or use a naive version) and see the test fail.
- **Don't guess the product:** widget behaviour for UI not seen yet stays minimal and is checked
  against real staging pages (Phase 2) before it grows.

## After any change
1. Run (through Python, see Windows note):
   `.\.venv\Scripts\python -m ruff check .` · `python -m ruff format --check .` ·
   `python -m pytest tests/unit` · `python -m mypy` · `.venv-lint\Scripts\python scripts\lint_imports_laptop.py`.
2. Update the matching doc in the same change, and `docs/01-overview/decisions.md` for any decision.
3. Add a line to the change log below, and a dated entry to the session log in
   `docs/01-overview/project-history.md` for anything discussed or decided.

## Machine notes (owner's laptop)
- Repo is in OneDrive (`Desktop\shipglobal-agentic-automation`). OneDrive may drop ignored folders
  (`.venv`, `.env`) as happened in the old repo; recreate `.venv` from `requirements.lock`.
- **Windows Smart App Control** blocks unsigned native add-ons and `.venv\Scripts\*.exe` launchers.
  Ruff, pytest, Playwright (installed Chrome, `channel="chrome"`) and **mypy** (`python -m mypy`,
  runs uncompiled) work. import-linter 2.x (`grimp`'s Rust module) is blocked: use the laptop
  stand-in `.venv-lint\Scripts\python scripts\lint_imports_laptop.py` (setup in its docstring);
  Jenkins/Docker run the real `lint-imports`.
- `requirements.lock` was compiled on Windows: keep `; sys_platform == "win32"` on `pywin32` and
  `colorama` after every `pip-compile`, or Docker installs fail.

## Commands
`python -m sgauto --help` · `python -m sgauto run --suite <s>` · `python -m sgauto runner` (later phases).

## Change log
Newest first.

- 2026-12-18: Eighteenth and last `/code-review` of Phase 1 (owner: stop after round 18): 4
  findings, fixed as classes, not instances (core 0.6.18): every "end of paging" answer holds
  still, no change-proof from an empty snapshot (carousel), `loaded=` must cover every page
  (contract + docs), every text in any report field redacted. 4/4 fixes proven. 567 unit tests
  pass; ruff, import contracts clean; mypy still blocked by Smart App Control. Next: staging.

- 2026-12-18: Seventeenth `/code-review`: 3 findings; 2 real (both in round-10 / 16 fixes),
  fixed test-first (core 0.6.17): http -> https panel redirects match again, toast memory is a
  stack (nested use). The third (`combined` not reserved) was wrong, but its test gap was real
  and is closed. 4/4 fixes proven. 565 unit tests pass; ruff, import contracts clean; mypy
  still blocked by Smart App Control.

- 2026-12-18: Sixteenth `/code-review`: 2 findings, both real, fixed test-first (core 0.6.16):
  `Check.after_action` hook (shared toast checks start clean after each action), page turns
  proven only against real rows. 5/5 fixes proven. 563 unit tests pass; ruff, import contracts
  clean; mypy still blocked by Smart App Control.

- 2026-12-18: Fifteenth `/code-review`: 4 findings, all real, fixed test-first (core 0.6.15):
  no click when old toasts cannot be read, no second click when the effect cannot be told,
  unchecked results never sent to the help desk (no app bug), doctor matches persistent mode,
  redirects keep no login header of any name. 5/5 fixes proven. 560 unit tests pass; ruff,
  import contracts clean; mypy still blocked by Smart App Control.

- 2026-12-18: Fourteenth `/code-review`: 3 findings, all real, fixed test-first (core 0.6.14):
  `pass` / `pw` password fields redacted, redirects drop the login for another host or scheme,
  `set_date` refuses datetimes and unseen date/time input types. 5/5 fixes proven. 556 unit
  tests pass; ruff, import contracts clean; mypy still blocked by Smart App Control.

- 2026-12-18: Thirteenth `/code-review`: 3 findings, all real, fixed test-first (core 0.6.13):
  locator cache file never holds a secret, every non-test `sgauto.*` layer is framework when an
  assert fails there, a late pager is never "last page". 3/3 fixes proven. 546 unit tests pass;
  ruff, import contracts clean; mypy still blocked by Smart App Control.

- 2026-12-18: Twelfth `/code-review`: 2 findings, both real, fixed test-first (core 0.6.12):
  `find_row` `next_page=` required (None = one page, on purpose), `on_page` keeps the ready
  check's own certainty (round-11 fix narrowed). 3/3 fixes proven. 543 unit tests pass; ruff,
  import contracts clean; mypy still blocked by Smart App Control.

- 2026-12-18: Eleventh `/code-review`: 6 findings, all real, fixed test-first (core 0.6.11):
  on_page not-ready = unknown, unsure last look re-checked (round-10 fix narrowed: no stale
  answer), replaced toasts = unknown, visual compare in Docker only, `only()` keeps literal,
  no-break spaces. 7/7 fixes proven. 541 unit tests pass; ruff, import contracts clean; mypy
  still blocked by Smart App Control.

- 2026-12-18: Tenth `/code-review`: 8 findings, all real, fixed test-first (core 0.6.10):
  RowNotFoundError judges the app (SG201), unreadable div grids vs "No orders match X"
  messages, far `disabled` classes, toast look-before retried, unsure last look, default ports,
  redacted HTTP paths, half-written `new-module` files. 10/10 fixes proven. 537 unit tests pass;
  ruff, import contracts clean; mypy still blocked by Smart App Control.

- 2026-12-18: Ninth `/code-review`: 8 findings, all real, fixed test-first (core 0.6.9). 4 were
  in `find_row`'s timing / empty-state guesses (rounds 7-8): instead of patching them again,
  `find_row` now REQUIRES `loaded=` (the module's proof) and the guessing rules are removed.
  Also: pytest.raises mismatch = failed, pytest.skip = skipped, BasePage.open checks the panel
  and where it landed, visual baselines only via `SG_UPDATE_BASELINES` (no `update=` in code).
  11/11 fixes proven (2 weak tests found by the proof, fixed). 529 unit tests pass; ruff,
  import contracts clean; mypy still blocked by Smart App Control.

- 2026-12-17: Eighth `/code-review`: 6 findings, all real, fixed test-first (core 0.6.8): paged
  ARIA grids were refused (round-7 fix too broad: rows now counted over all pages), "No records"
  under a <td> header, missing visual baseline = broken (raises), asserts in framework / library
  code = broken, captured fingerprints redacted, modules named like markers refused at load,
  `literal` texts with braces. 14/14 fixes proven. 526 unit tests pass; ruff, import contracts
  clean; mypy still blocked by Smart App Control.

- 2026-12-17: Seventh `/code-review`: 8 findings, 7 real, fixed test-first (core 0.6.7):
  "No records" row drawn before the data, virtual grids, old toast re-drawn as a new node,
  1-letter dropdown options, JSON-escaped secrets, unknown DSN schemes, `pytest.xfail` = skipped.
  1 kept as designed (a missing result element = broken, not app bug). 12/12 fixes proven; the
  full suite caught an over-broad first fix (1-column tables), narrowed. 515 unit tests pass;
  ruff, import contracts clean; mypy still blocked by Smart App Control.

- 2026-12-17: Sixth `/code-review`: 4 findings, all real, fixed test-first (core 0.6.6): toast
  containers / countdowns never prove a new toast (gap in the round-5 fix), and `find_row` says
  "row not there" only when proven (two Next buttons, pager unreadable, pages left after
  `max_pages`, no readable rows without `loaded=`, cells with a badge). 8/8 fixes proven (one
  weak test found by the proof and added). 503 unit tests pass; ruff, import contracts clean;
  mypy still blocked by Smart App Control.

- 2026-12-17: Fifth `/code-review` (owner: review again and again until clean): 11 findings, all
  real, fixed test-first (core 0.6.5): an old toast never proves a new step / click
  (`Check.before_action`, `wait_for_toast` removed), a result that cannot be judged = broken,
  Playwright `expect()` failing = broken (and banned), `~toast_shown` never on a guess, blank
  check texts refused, `max_pages < 1` refused, route typo never breaks `observe()`, keys named
  in actors/agent yaml are secret, no token piece left in a cut body, every report field
  redacted, DSN without / with encoded database name = unsafe. 21/21 fixes proven by undoing
  them. 493 unit tests pass; ruff, import contracts clean; mypy blocked on this laptop today by
  Smart App Control (librt DLL), not run.

- 2026-12-17: Fourth `/code-review` of chunk 6: 11 findings, all real, fixed test-first (core
  0.6.4): `RowNotFoundError` (a missing / unloaded table never passes as "row gone"), paging proof,
  uncertain looks, blank texts refused, login token + JWT redaction (`add_secret`), more secret
  names, `pytest.fail` = failed, all report fields redacted, panel vs module names, route panels,
  unreadable DSNs unsafe. 18/18 fixes proven by undoing them. 471 unit tests pass; ruff, mypy,
  import contracts clean.

- 2026-12-17: Third `/code-review` of chunk 6: 9 findings, all real, fixed test-first (core 0.6.3):
  product DB check uses DB_NAME too, panel markers accepted by the architecture checks (broken by
  the round-2 change), carousel below the fold / faded / stacked / page scroll, custom menu item
  is no pick, a table still loading is never called empty, marker names reserved for panels and
  modules, attach mode never closes Chrome, otp/pin field words. Building them found 2 more
  (fade and z-index carousels never proven moved). 15/15 fixes proven by undoing them.
  445 unit tests pass; ruff, mypy, import contracts clean.

- 2026-12-17: Second `/code-review` of chunk 6 found 12 more issues, all fixed (core 0.6.2):
  carousel scoped to itself, table placeholders / class-disabled pagers, dropdown picks shown
  beside the input, host narrowing with wildcards, `keep=0`, product DB in any DSN spelling,
  no bug report for a fixed known bug, `new-module` refuses keywords and cleans up a failed write,
  panel markers registered from `root.yaml` (removed from pyproject). Each fix proven: undoing it
  makes its test fail (15/15). 411 unit tests pass; ruff, mypy, import contracts clean.

- 2026-12-17: `/code-review` of chunk 6 found 11 issues, all fixed with tests (core 0.6.1): table
  rows matched exactly and read only once loaded, tab already open, carousel really on screen,
  empty run never green, known-bug tests that break elsewhere are broken, valid JUnit XML, missing
  visual baseline fails (also in Docker), stronger HTTP redaction, HTTP hosts can only be narrowed,
  exact agent-memory DB check. 391 unit tests pass; ruff, mypy, import contracts clean.

- 2026-12-17: Phase 1 chunk 6 (core 0.6.0), Phase 1 built: panels from config (D-54), HTTP client,
  widgets, visual compare (Pillow), reporting (classifier, exit code, JUnit/HTML/MD/JSON),
  `doctor` (= preflight stage) and `new-module`. D-55 first module: Authentication. Forbidden
  import contracts now ignore only core's own pymysql/playwright imports (they broke as soon as a
  layer imported core; proven to still catch direct imports). Shared unit fixtures moved to
  `tests/unit/conftest.py`. 372 unit tests pass; ruff, mypy, import contracts clean.

- 2026-12-17: D-53 product bible: one file per module in `knowledge/bible/<m>.md` (background:
  what the module does, its journey); rules proposed from it count only once approved in
  `docs/04-modules/<m>.md`. No RAG / live API for now.

- 2026-12-17: mypy and import-linter run for the first time (core 0.5.3). mypy strict found 34 type
  errors, all fixed (0 left, 104 files; no behaviour change, 310 tests pass); `types-PyMySQL` added
  to dev deps + lock. import-linter: 9 contracts kept, 0 broken (proven to catch a planted
  violation), via `scripts/lint_imports_laptop.py` on this laptop.

- 2026-12-17: Second `/code-review` (all of Phase 1) found 5 issues, all fixed with tests (core
  0.5.2): safety stops never hidden during agent help, every skill needs `effect=`, an old toast
  cannot prove a new click, `~has_text` fails on a missing element, no double submit after a click
  error; plus a related gap found while fixing (agent changes no longer count as a click's effect).

- 2026-12-17: `/code-review` of chunk 5 found 9 issues, all fixed with tests (core 0.5.1): no double
  submit on slow clicks, checks never pass on a guess, stricter click proof, placeholders, routes
  per host, skill inputs as JSON, step failure events.

- 2026-12-17: Phase 1 chunk 5 (core 0.5.0): smart locators + fingerprint capture, checks + `@step`,
  skills, help desk (H3), verified actions, BasePage / BaseComponent / Route; architecture checks
  for locator files and steps; 29 new real-browser unit tests.

- 2026-12-16: `/code-review` of chunk 4 found 7 issues, all fixed with tests (core 0.4.1): OS-lock
  leases, atomic saved logins, ready check, persistent profiles, stronger redaction.

- 2026-12-16: Phase 1 chunk 4 (core 0.4.0): browser sessions, saved logins, vendor account leases,
  navigator + host guard, observer (H4) with redaction, `BaseActor`; 16 real-browser unit tests
  against a local fake app.

- 2026-12-16: `/code-review` of chunk 3 found 6 issues, all fixed with tests (core 0.3.1); verified
  with 2 real xdist workers that they share one run id.

- 2026-12-16: Phase 1 chunk 3 (core 0.3.0): event bus (H6), run state + ownership + checkpoints
  (H8), `poll_until` / `wait_for_cron`; 30 new unit tests.

- 2026-12-16: macOS/Linux setup steps in `docs/06-operations/setup.md`; ruff `PTH` rule (pathlib only).

- 2026-12-16: DB connections now also close automatically at process exit (core 0.2.2).

- 2026-12-16: `/code-review` of Phase 1 found 4 DB bugs, all fixed with tests (core 0.2.1): `%%`
  handling, same param escaping, TLS required + verified (`DB_SSL_CA`), no connection leak.

- 2026-12-16: D-52 one DB model per table (file name, `TABLE`, queries FROM own table), enforced by
  an architecture test; hard rule added above. Models folder is flat: `domain/db/models/<table>_model.py`.

- 2026-12-16: Phase 1 chunk 2 (core 0.2.0): read-only DB engine in `core/db` (pool proven read-only,
  query checks, typed rows, `DbModel`), `DbError`, `defaults.db` limits; architecture check for
  static SQL; 30 new unit tests (`tests/unit/core/test_db.py`).

- 2026-12-16: D-51 test function = test case (like the API repo); YAML cases removed; business rules
  in `docs/04-modules/<m>.md`; architecture checks for test docstring, tcms id, markers, rules section.

- 2026-12-16: D-50 one file per module: `config/modules/<module>.yaml` holds on/off, scripts state,
  setup, settings and test cases. Removed `module-registry.yaml`, `setup.yaml`, `testcases/`,
  `domain/testcases`; loader validates module files and cases (`TestCase`, `ModuleConfig`).

- 2026-12-16: D-47 `test <module>` command, D-48 test cases written in `testcases/<module>.yaml` (one file per module) and sent to
  TCMS (doc `docs/05-testing/test-cases.md`, template, `domain/testcases` package), D-49 mobile in
  a separate repo later. CLI command `test` added (Phase 6).

- 2026-12-15: Phase 1 chunk 1 (core 0.1.0): constants, error hierarchy, config loader + `env.py`
  (pydantic models for every config file), host / link / SQL guards; 71 new unit tests
  (`tests/unit/core/`). See `src/sgauto/core/CHANGELOG.md`.

- 2026-12-15: D-45/D-46 script first, AI only when needed; bootstrap + module builder for modules
  with no scripts (`docs/03-agent/module-builder.md`); `scripts` state in `module-registry.yaml`;
  CLI agent modes `bootstrap`, `build`.

- 2026-12-15: **Architecture v5 final** (D-29 … D-44). Full agent design in `docs/03-agent/`
  (8 files, start with `README.md`; `script-aware-agent.md` merged and removed), core agent hooks in
  `docs/02-architecture/agent-hooks.md`, roadmap 0b = final architecture and 5a/5b split, core v1
  lock moved to end of Phase 5a. Skeleton: new packages `core/{assist,skills,observe,visual}`,
  `agent/{coordinator,pilot,brain,prompts,guard,judge,report}` (`agent/loop` → `agent/brain`),
  `integrations/mail` (reserved), `knowledge/`, `tests/agent_eval/`; `config/agent.yaml` filled in;
  `doctor` moved to Phase 1.

- 2026-12-14: Added `docs/01-overview/project-history.md` (curated history of all planning
  discussions, owner preferences, environment facts, open items); `CLAUDE.md` and the docs index
  point to it. Fixed `.gitignore` (runtime folders anchored to the repo root). Branch
  `feature/phase-1-core` created.

- 2026-12-14: Phase 0a: architecture skeleton created (64 packages with purpose docstrings, config
  YAMLs, import-linter contracts, ruff/mypy/pytest config, Dockerfile, Jenkinsfiles, SonarQube
  config, pre-commit, CLI command surface, architecture self-tests). Docs moved from the old repo's
  `newDocsAim/` and updated for Python + Playwright (D-16 … D-28). Checked on this laptop: ruff
  clean, 83 unit tests pass, Playwright launches Chrome 158; mypy and import-linter not runnable here
  (Smart App Control), not yet run anywhere.
