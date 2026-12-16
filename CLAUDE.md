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
- Locators only in `*_locators.py`, as fingerprints; a match must be visible, enabled, unique.
- No `time.sleep` and no direct `os.getenv` / `os.environ` outside `core/config/env.py` (ruff bans).
- Every action verifies its effect; every assertion must be able to fail; known bugs are strict xfail.
- Every test: level + `ui` + panel + module markers (registered in `pyproject.toml`).

## After any change
1. Run (through Python, see Windows note):
   `.\.venv\Scripts\python -m ruff check .` · `python -m ruff format --check .` ·
   `python -m pytest tests/unit` · and where possible `python -m mypy` + `lint-imports`.
2. Update the matching doc in the same change, and `docs/01-overview/decisions.md` for any decision.
3. Add a line to the change log below, and a dated entry to the session log in
   `docs/01-overview/project-history.md` for anything discussed or decided.

## Machine notes (owner's laptop)
- Repo is in OneDrive (`Desktop\shipglobal-agentic-automation`). OneDrive may drop ignored folders
  (`.venv`, `.env`) as happened in the old repo; recreate `.venv` from `requirements.lock`.
- **Windows Smart App Control** blocks unsigned native add-ons and `.venv\Scripts\*.exe` launchers:
  mypy (needs `librt`) and import-linter (needs `grimp`'s Rust module) cannot run here; they run in
  Jenkins/Docker. Ruff, pytest and Playwright (with installed Chrome, `channel="chrome"`) work.
- `requirements.lock` was compiled on Windows: keep `; sys_platform == "win32"` on `pywin32` and
  `colorama` after every `pip-compile`, or Docker installs fail.

## Commands
`python -m sgauto --help` · `python -m sgauto run --suite <s>` · `python -m sgauto runner` (later phases).

## Change log
Newest first.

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
