# Agent modes and reports

> Status: **Final** (architecture v5) · 2026-12-15 · Code: `agent/pilot`, `agent/modes`, `agent/report`

---

## 1. Modes

| Mode | Command | When | Max level | Writes |
|---|---|---|---|---|
| **pilot** | `python -m sgauto run ... --agent` | During a run | per place (L2/L3) | memory, report, audit |
| **test** | `python -m sgauto test <module>` (D-47) | Any time | per place | runs scripts, then explore; draft cases + draft scripts |
| **bootstrap** | `run` routes modules with `scripts: none`; `python -m sgauto agent bootstrap --module <m>` | Module has no scripts | L3 on laptop | report, page map, suspected bugs |
| **build** | after bootstrap; `python -m sgauto agent build --module <m>` | Module has no scripts | L2 | full module on `agent/build/<m>` |
| **triage** | after every `--agent` run; `python -m sgauto agent triage --run <id>` | After a run | L2 | report, bug reports |
| **fix** | after every `--agent` run; `python -m sgauto agent fix` | After a run / on request | L2 | locator patches on `agent/fix/...` |
| **explore** | `python -m sgauto agent explore --module <m> [--page <p>] [--conditions "..."]` | On request, `explore` suite | L3 on laptop | findings, draft tests |
| **visual** | `python -m sgauto agent visual --module <m>` | Nightly, on request | L2 | visual findings |
| **read** | `python -m sgauto agent read --panel <p> --module <m>` | When pages change | L2 | page maps → `knowledge/` via branch |
| **review** | `python -m sgauto agent review --changed` | On request / PR | L2 | review comments in the report |
| **eval** | `python -m sgauto agent eval [--mode <m>]` | Before prompt/model changes, nightly | — | accuracy report |

## 2. Protocols

**Bootstrap and build:** `module-builder.md`.

**Triage** (every failed or broken test):
1. Read the result, trace, observation, help-desk history, DB checks of the test.
2. Run the judge's table; ask Claude only when the table ends in "needs human" and evidence can
   still be gathered (e.g. a DB check not yet done).
3. Output per test: `failed` (real bug, with bug report) · `broken` (test broke, with suggestion) ·
   `flaky` (it failed in this run and passed in another run: a flag on the result, never a pass;
   no suite retries, D-58) · `needs you`.

**Fix:** candidates with 3 green runs on 2 browsers → patch + evidence (before/after locator,
screenshots, drift history, confidence) → `fixes.mode` (`branch` / `pr` / `off`).

**Explore** (finding more conditions):
1. **Map** the page / flow (or use the page map).
2. **Compare** with existing tests (markers, step coverage) → what is not covered.
3. **Generate** conditions from a fixed checklist: empty / required fields, max length, special
   characters, unicode, spaces; past / today / future / boundary dates, timezone edges; duplicates,
   double submit; back, refresh mid-flow, close dialog, leave with unsaved changes; slow network,
   failed request; wrong role, two actors at once; cross-panel consistency (admin = vendor = DB);
   unknown `{{variables}}`, non-staging links.
4. **Try safely**: skills with varied data, only on data it created, within budget; never
   irreversible actions on shared data.
5. **Judge** each result with the business rules and expected messages.
6. **Output**: findings (condition, steps, observed, expected per rule, evidence, confidence) +
   draft tests for useful ones. A human promotes drafts into `tests/`.

**Visual:**
- Screenshots per page at desktop, laptop, tablet, mobile sizes; compared with approved baselines
  (`core.visual`; baselines made in Docker only, dynamic areas masked).
- Claude looks only at pages that differ, and at overlap, cut-off text, off-screen elements,
  broken images, misalignment.
- Each finding: screenshot with the area marked + description + confidence.

**Read:** visits the module's pages, builds page maps (elements, sections, states, transitions)
and proposes them as a `knowledge/` change on a branch.

**Review:** checks changed files against `CLAUDE.md`, layers, naming, markers, "no sleeps",
"no SQL outside models", "every step has a result check"; runs lint + type check + affected tests;
writes review comments, never rewrites others' code.

## 3. Output folder

```
artifacts/<run-id>/agent/
├── report.md · report.json      # the run report (below)
├── bugs/<test>.md               # ready-to-raise bug reports
├── heals/<test>.json            # each heal: before/after, signals, level, confidence
├── fixes/<element>.patch        # locator patches (+ evidence)
├── drafts/<module>/test_*.py    # explore drafts
├── explore/<module>.md · visual/<module>.md · review.md
├── memory_backlog.jsonl         # only if the memory DB was down
└── audit/                       # every Claude turn, tool call, guard decision, screenshot
```

## 4. The report

1. **Summary:** passed · healed · real bugs · broken · flaky · skipped · needs you;
   L0/L1/L2/L3 counts; Claude calls and cost.
2. **Needs you** (🔴): question, evidence, what was tried.
3. **Real bugs:** steps, expected, actual, screenshots, DB rows, console/network errors.
4. **Healed:** element, old → new, level, confidence; fix status.
5. **Fixes proposed:** patch, branch, evidence.
6. **Weak locators, slow steps, flaky tests.**
7. **Suggestions** (explore / review).

## 5. Result statuses, TCMS and exit codes

| Status | Meaning | Counts as |
|---|---|---|
| `passed` | Passed with no help | pass |
| `healed` | Passed after a 🟢/🟡 heal or recovery verified by the core | pass (listed in the report, D-41) |
| `failed` | Real app bug | failure |
| `broken` | The test broke and could not be healed (incl. 🔴 without a human) | failure |
| `skipped` | Not run, or skipped by a human (reason attached) | not a pass |

Exit code: 0 when every selected test is `passed` or `healed`; 1 otherwise (no known bugs, D-58;
real bugs go to the bug register, `05-testing/bug-register.md`)
(`02-architecture/orchestrator.md` §3).
