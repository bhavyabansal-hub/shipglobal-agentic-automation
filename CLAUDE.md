# ShipGlobal Agentic Automation: rules for Claude Code

Self-healing UI automation (admin, vendor and franchise panels, staging) with an AI agent on top. Python 3.12 +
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
  provisioner through the UI/API). **No real secrets** (DB credentials, API tokens) in code, docs,
  logs or chat; never read `.env`. Staging test accounts live in `config/root.yaml` (D-56).
- **One DB model per table** (D-52): `domain/db/models/<table>_model.py` (flat, no subfolders), one `DbModel` class
  with `TABLE = "<table>"`, and its queries read FROM that table only. Checked by the architecture tests.
- Locators only in `*_locators.py`, as fingerprints; a match must be visible, enabled, unique.
- No `time.sleep` and no direct `os.getenv` / `os.environ` outside `core/config/env.py` (ruff bans).
- Every action verifies its effect; every assertion must be able to fail. **No known bugs** (D-58):
  every bug fails the test with a clear message, never xfail / skip / a known-bug list.
- Every test: level + `ui` (or `api`) + panel + module markers (registered in `pyproject.toml`).

## Owner's checklist (2026-12-18): check ALL 12 before any work, and again before "done"
1. **Correct implementation first**: check the full implementation is correct (most important).
2. **One function = one API call**: every function calls exactly one API endpoint, and every
   endpoint has exactly one function (`api/endpoints/<face>.py` + `api/<face>/<module>.py`, D-57).
3. **Strict checks**: every API response is checked strictly (status, body, fields). DB checks are
   strict too: one connection set per process (singleton `database()`), always closed at exit.
4. **Fail on anything wrong**: a wrong status code or wrong validation fails the test, always.
5. **No known bugs**: every bug is a bug; the test fails with a proper message (D-58). Nothing is
   hidden as expected-to-fail.
6. **Same coding standards every time** (`docs/05-testing/coding-standards.md`); never change
   them per change. Every new piece follows them as they are.
7. **Business logic separate from API calls**: clients only call (and return the response);
   rules and expected results live in `domain` (oracles, constants) and tests.
8. **Minimal and clear code**, proper standards.
9. **Queries only in models** (`domain/db/models/<table>_model.py`, D-52).
10. **Enums** for every fixed set of values (statuses, roles, codes): never bare strings / numbers.
11. **No hard-coded values, ever**: values come from config (`config/*.yaml`) or named
    constants / enums, never a bare literal in logic.
12. **Never code directly**: plan, check the plan against 1-11, then code, then verify.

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
3. Update the area's row in `docs/01-overview/work-log.md` (state, last change, next, open).
4. Add a line to the change log below (keep the last 5; older ones go to the archive at the end
   of `docs/01-overview/project-history.md`), and a dated entry to the session log there for
   anything discussed or decided.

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
Newest first. Older entries: `docs/01-overview/project-history.md`, "Change log archive".

- 2026-12-21: Full review before real staging (3 independent reviewers + the login path; every
  finding checked, the 2 biggest in a real browser), fixed test-first, each proven (core 0.9.0):
  checks never pass on a fallback alone (D-63), login waits for one clear sign (D-64),
  leaving staging on the last click = exit 3, browsers closed at pytest end, events redacted by
  the bus, trouble limit from agent.yaml (D-61), DB schema only in root.yaml (D-62), enums and
  named values, `verified.press`. New `docs/01-overview/work-log.md` (one row per area). Old
  change-log entries moved to `project-history.md`. Seen on staging: admin login is OTP.
  `/code-review` after: 7 findings, 5 fixed and proven, 2 for the owner (6-digit passwords,
  admin accounts on the company domain).

- 2026-12-20: D-60 (owner): the staging DB's self-made certificate is not checked
  (`db_verify_certificate: false` in `root.yaml`, default true; core 0.8.1). Still encrypted and
  read-only.

- 2026-12-19: Actors (owner): primary + secondary per panel (`admin_primary` raises,
  `admin_secondary` approves; two vendors, two franchise owners); roles on admin only; access
  management later = one actor per role / user group, each its own login. Unit tests now use
  their own actors (renaming an actor in root.yaml broke 157 of them). Franchise customers (owner:
  orders need them; they never log in): `customers:` under each franchise owner, primary +
  secondary; one owner each, never a login, redacted. Tests that change a customer create
  their own. 7/7 checks proven.

- 2026-12-18: `/code-review` round 22: 7 findings, all real, fixed test-first (core 0.8.0):
  expected 401 never re-logs in, redirected non-JSON = session (not app bug), one Windows-safe
  `replace_file` for every atomic writer (bug register had none), `bugs` refuses unknown
  module / panel and names tests that are gone, passwords equal to a framework name refused,
  bug key never redacted, suites never retry (D-58). 13/13 fixes proven. mypy ran on the
  laptop again: 7 type errors from round 21 (one line in `RunReport.add`), fixed; 0 left.

- 2026-12-18: `/code-review` round 21 of the audit fixes: 7 findings, all real, fixed test-first
  (core 0.8.0): bug register keyed on the real node id (redacted ids collided) and re-runs use a
  runnable node from the repo root; non-JSON body = app bug; gateway 502/503/504 = infra;
  doctor passes an API-only setup; short root.yaml passwords and logins in URLs refused (URL
  never printed). 16/16 fixes proven (3 weak tests found by the proof, strengthened).
