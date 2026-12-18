# Orchestrator

> Status: Final (v5) · Code: `src/sgauto/orchestrator/`

One command runs everything, the same way on a laptop, in the TCMS runner and in Jenkins.

## 1. Command

```
python -m sgauto run (--suite <name> | --cases TC-1,TC-2) [--module <m>[,<m2>]]
                     [--panel admin|vendor|all] [--browser chromium|msedge|firefox|webkit]
                     [--headed] [--setup ui|api] [--shard 1/4] [--agent] [--env-file <path>]
```

## 2. Stages (pipeline, stops at the first failure)

| # | Stage | Does | Fails when |
|---|---|---|---|
| 1 | preflight | Validates config + `.env`, hosts allowed, DB is read-only, browser available; with `--agent`: memory DSN is not `qa_1`, API key present (name only) | Anything missing or unsafe |
| 2 | plan | Suite profile / case ids + modules → markers, workers, shards. Modules with `scripts: none` go to the agent bootstrap (with `--agent`) or are listed as "not covered" (D-45) | Unknown suite, module or case id |
| 3 | auth | Logs in each needed actor once, saves storage state | Login fails |
| 4 | provision | Runs the provisioners the plan needs (UI or API cook) | Prerequisite data can't be created |
| 5 | execute | Runs pytest with the plan's arguments (Locust for `load`); with `--agent` adds `-p sgauto.agent.pilot` (loaded by name, not imported) | — (test failures are results) |
| 6 | report | Summary per suite/module/panel; healed / real bugs; drift; JUnit + HTML + bugs.md; records the run in the bug register (`05-testing/bug-register.md`) | Report can't be written |
| 7 | agent | Optional (`--agent`): triage, fixer and agent report (run by the CLI after the orchestrator, `03-agent/modes-and-reports.md`) | — |

Built (Phase 1): stage 1 `orchestrator/stages/preflight.py` (`preflight()` → findings ok / warn /
fail, `exit_code()`), also behind `python -m sgauto doctor` (shows every finding; key names only,
never values; `--no-browser`, `--no-db`, `--agent`). A missing panel URL only warns; no panel AND no API URL fails (an API-only run goes on). Missing actor keys only warn (an actor nobody
uses yet must not block the others). Exit 3 when a panel URL is not on an allowed host or the
agent memory's MySQL / MariaDB database is the product schema itself (root.yaml `db_name` or
`DB_NAME` from .env, any case). In attach mode doctor never closes the person's Chrome. The database check also reads the DB
user's grants and warns on any right beyond SELECT (or a role it cannot tell), naming the
privileges only.

## 3. Exit codes (Jenkins and the runner use them)

| Code | Meaning |
|---|---|
| 0 | All selected tests `passed` or `healed` (🟢/🟡, verified by the core, D-41); no known bugs (D-58) |
| 1 | Test failures |
| 2 | Stage failure (config, login, provisioning) or command not built yet |
| 3 | Safety violation |

With `--agent` the CLI also starts the agent **coordinator** before stage 1 and stops it after
stage 7 (`03-agent/agent-architecture.md` §2).

## 4. Output

Everything for a run goes to `artifacts/<run-id>/`: `junit.xml`, HTML report, `summary.md`,
screenshots, Playwright traces of failed tests, drift log, `fingerprints.jsonl`, `agent/` (report,
bugs, heals, fixes, audit).
