# Bug register

> Status: Final (D-58, D-59) · Replaces the old known-bugs list. Code: `src/sgauto/core/reporting/bugs.py`,
> `python -m sgauto bugs`.

## 1. No known bugs (D-58)
Every bug is a bug. A test that finds one **fails**, with a clear message (what was expected, what
the app did), and the run is red. There is no `known_bug` marker, no strict xfail, no
`known_bugs` suite and no "known bug" result:
- `@pytest.mark.xfail` and `pytest.xfail(...)` are refused by the architecture tests; a
  `pytest.xfail` that still runs is reported **broken** (`XFAIL_NOT_ALLOWED`), never green.
- A suite naming an unregistered marker (such as the old `known_bug`) is refused.
- Only `passed` and `healed` count as a pass (exit code 0).

## 2. What is recorded
A **bug** = a test that ended `failed` (the app was wrong: a wrong result, status code, message,
DB row, an API body that is not JSON). A `broken` test (our locator, timing, config, or staging
not reachable: no answer, or a gateway's 502 / 503 / 504) is OUR problem and never a bug, so an
outage never fills the list; a `skipped` one says nothing.

Each run writes `artifacts/<run-id>/bugs.md`: that run's bugs per module (panel · ui/api · TCMS id,
the test, what was wrong).

All runs together build the **register** in `artifacts/bugs/` (`defaults.reporting.bugs_dir` of
`config/root.yaml`):

| File | For | Holds |
|---|---|---|
| `BUGS.md` | developers ("which bugs did you find?") | open bugs per module, then fixed ones |
| `register.json` | tools (`sgauto bugs`) | every bug with its fields |

Per bug: key (a hash of the test's REAL node id: two cases that differ only by an account show
alike once redacted, `test_pay[[secret]]`, but stay separate bugs), test id as shown (redacted),
node (what pytest runs again: the full id, or its test function when the id held a secret), name, module, panel, `ui` / `api`, TCMS id, error code, what is
wrong (last time seen), first seen (run, time), last seen (run, time), runs seen, status.

## 3. Life of a bug
| The bug's test in a later run | The bug |
|---|---|
| fails again | stays **open**; last seen and runs seen updated |
| passes (or heals) | **fixed** (with the run that showed it) |
| fails after being fixed | **open** again |
| broken or skipped | unchanged (we could not tell) |

Two runs finishing together on one machine never lose a bug: the register is read, changed and
written under an OS lock (waits up to `defaults.reporting.bugs_lock_wait_s`), and each file is
written atomically. Nothing secret: the register is built only from the run report, whose every
field is redacted.

## 4. Commands
```
python -m sgauto bugs                          # all open bugs, and where BUGS.md is
python -m sgauto bugs --module orders          # one module (also --panel vendor, --layer api)
python -m sgauto bugs --module orders --rerun  # run those tests again (pytest's exit code)
```
The re-run runs from the repo root (node ids are repo-relative), each test node once. A
`--module` / `--panel` the config does not know is refused (exit 2), never "no open bugs". A bug
whose test was moved, renamed or deleted is named ("cannot run ...", the bug stays open for a
person to check), the other tests still run, and the result is never green (exit 2). It is an
ordinary run: when the orchestrator records its report (Phase 2), the passes mark their bugs
fixed.

## 5. Where it plugs in
`BugRegister(folder).record(run_report)` is called by the orchestrator's report stage (stage 6)
after `RunReport.write()`; Phase 2 wires it. A bug report for a ticket (steps, expected, actual)
still comes from `bug_report()` for one failed outcome.
