# Preferences and working rules

> Status: Approved (owner preferences) · last updated 2026-12-11

These are the project owner's preferences. Everyone (people, Claude Code, the agent) follows them.

## How we work

| # | Preference | Meaning in practice |
|---|---|---|
| 1 | **Structure first, then build** | Architecture and docs are agreed before development or testing starts |
| 2 | **Long-lasting, strictly organised** | Follow `02-architecture/ARCHITECTURE.md` exactly; no shortcuts that break the structure |
| 3 | **Core is not to be touched** | `core/` is locked after v1; changes only through `02-architecture/core-contract.md` |
| 4 | **Follow the API repo pattern** | Layers split by panel → module, like `reference/api-repo-architecture.md` |
| 5 | **Built for many modules** | Services first; more modules later; a new module never edits another |
| 6 | **Combined testing** | Admin panel + vendor panel (+ approver) in the same test |
| 7 | **Proper design principles** | HLD/LLD, SOLID, singleton, pooling, caching, enums, constants, orchestrator, actors |
| 8 | **DB must never run a wrong query** | Read-only, SELECT-only, 7 safety layers (`02-architecture/db-access.md`) |
| 9 | **Suites by switch** | `--suite sanity` runs the pre-written sanity set of every module, same for others |
| 10 | **Agent must be accurate** | Clear may / never lists, evidence and confidence for every claim (`03-agent/AGENT.md`) |
| 11 | **Docs always maintained** | Separate file per topic in `docs/`; updated with every change |
| 13 | **Jenkins-ready from day one** | Docker, lock file, one command, exit codes; nothing laptop-only |
| 14 | **Professional and optimised** | Quality gates (ruff, mypy, import-linter, SonarQube) on every PR |
| 12 | **Don't waste time** | Decide, write it down, move on; ask only when the answer changes the work |

## Claude Code specific

- Never create artifacts, Claude Docs or browser pages from these chats. Output stays in the
  terminal or in local files in this repo.
- Read `docs/README.md` and the relevant docs before any work.
- Record every new decision in `01-overview/decisions.md`.

## Environment

- Repo: `shipglobal-agentic-automation` on GitHub (D-20).
- Jenkins runs our pipelines and deployments; TCMS starts live runs (D-21).
- Language: Python + Playwright (D-19). Self-healing UI first, API later (D-28).
- Staging only. No real payments or real personal data.
