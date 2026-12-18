# Test suites, markers and parallel runs

> Status: Draft

## 1. How a suite works

Every test carries **pytest markers**. A suite is a YAML profile in `config/suites/` that picks tests
by marker and sets how they run. Switching suite = switching file.

```
python -m sgauto run --suite sanity                      # sanity set of ALL enabled modules
python -m sgauto run --suite sanity --module services    # one module
python -m sgauto run --suite regression --browser msedge
python -m sgauto run --cases TC-101,TC-102 --headed      # TCMS case ids
python -m sgauto load --profile peak                     # Locust
```

```yaml
# config/suites/sanity.yaml
name: sanity
include_markers: [smoke, sanity]
exclude_markers: [slow]
browsers: [chromium]
workers: 4
retries: 0
timeout_minutes: 20
agent: false
```

## 2. Suites

| Suite | What runs | When (Jenkins) | Browsers |
|---|---|---|---|
| `smoke` | every actor logs in, each module opens, DB reachable | after every deployment, first | chromium |
| `sanity` | main happy path of every module, admin + vendor + franchise | after every deployment, after smoke | chromium |
| `regression` | smoke + sanity + regression tests | before release | chromium + msedge |
| `full` | all incl. `slow` | weekly / pre-release | all 4 |
| `cross_browser` | `sanity` on all browsers | before release | all 4 |
| `visual` | screenshot comparisons | nightly | chromium + webkit |
| `nightly` | regression + visual + agent report | every night | all 4 |
| `explore` | agent explorer (suggestions, no assertions) | on request | chromium |
| load | `python -m sgauto load --profile <p>` | on request | — |

## 3. Marker rules

- Every test: **one level** (`smoke` / `sanity` / `regression`) + `ui` + **panel** (`admin`,
  `vendor`, `combined`) + **module** (`services` …).
- Optional: `slow`, `visual`, `destructive_staging`, `tcms(case_id)`. Never `xfail` / `known_bug`
  (D-58). After a bug-fix deployment: `python -m sgauto bugs --module <m> --rerun`
  (`05-testing/bug-register.md`).
- Markers are registered in `pyproject.toml`; `--strict-markers` fails on unknown ones, and the
  architecture test checks every suite only uses registered markers.

## 4. Parallel

- pytest-xdist workers per suite; Jenkins shards (`--shard 1/4`).
- Each worker: own DB pool and memory cache; logins shared via the file cache.
- No collisions: unique data per run, leased vendor accounts, DB checks scoped to the test's own ids.

## 5. Visual baselines

Screenshot baselines live in `test_data/baselines/<browser>/` and are created and updated **only in
Docker (Linux)**, because fonts render differently on Windows. Dynamic areas (dates, counters) are
masked. Comparison: `core.visual` (Pillow pixel diff with a threshold).
`compare_screenshot(page, name, mask=[css...], threshold=0.001, pixel_tolerance=24)`.
Visual checks run (compare and make baselines) in Docker (Linux) only: on a laptop they are a
ConfigError (broken), never "app wrong" from font rendering. A missing baseline is a ConfigError
everywhere, never made by itself; baselines are made only in a Docker run with
`SG_UPDATE_BASELINES=true`, reviewed and committed.
Differences save `<name>-actual.png` and `<name>-diff.png` (changes in red) in `artifacts/<run>/visual/`.

## 6. Retries

`retries: 0` in every suite, always (D-58): a bug that shows only sometimes would pass on a retry
and mark its open bug fixed. The config loader refuses any other value. A test that fails only
sometimes fails; whether it is our timing or the app is for the agent's judge (`broken` vs
`failed`), never a retry.
