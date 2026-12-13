# Orchestrator

> Status: Draft · Code: `src/sgauto/orchestrator/`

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
| 1 | preflight | Validates config + `.env`, hosts allowed, DB is read-only, browser available | Anything missing or unsafe |
| 2 | plan | Suite profile / case ids + modules → markers, workers, shards | Unknown suite, module or case id |
| 3 | auth | Logs in each needed actor once, saves storage state | Login fails |
| 4 | provision | Runs the provisioners the plan needs (UI or API cook) | Prerequisite data can't be created |
| 5 | execute | Runs pytest with the plan's arguments (Locust for `load`) | — (test failures are results) |
| 6 | report | Summary per suite/module/panel; healed / real bugs / known bugs; drift; JUnit + HTML | Report can't be written |
| 7 | agent | Optional (`--agent`): hands failures to the agent (invoked by the CLI, not imported) | — |

## 3. Exit codes (Jenkins and the runner use them)

| Code | Meaning |
|---|---|
| 0 | All selected tests passed (known bugs failing as expected) |
| 1 | Test failures |
| 2 | Stage failure (config, login, provisioning) or command not built yet |
| 3 | Safety violation |

## 4. Output

Everything for a run goes to `artifacts/<run-id>/`: `junit.xml`, HTML report, `summary.md`,
screenshots, Playwright traces of failed tests, drift log, agent report.
