# Script first, AI only when needed · the module builder

> Status: **Final** (D-45, D-46) · 2026-12-15 · Code: `agent/modes` (`bootstrap`, `build`), `orchestrator` (plan stage)
> Owner rule: "AI works only if a script has an issue in between, or when a module has no script
> yet. Then it tests the module itself and writes full scripts, so AI use goes down as testing
> goes on."

---

## 1. The rule in one picture

```
                    a test is needed for module M
                                 │
            ┌────────────────────┴─────────────────────┐
            ▼                                          ▼
   scripts exist for M                         NO scripts for M yet
            │                                          │
   SCRIPTS RUN (L0, no AI)                    AGENT TESTS M ITSELF (bootstrap, AI)
            │                                          │
   a step gets stuck?                          then BUILDS the full script suite for M
     no  → done, zero AI                               │
     yes → pilot helps (L1 → L2 → L3)          you approve the rules + the code once
           script continues                            │
           fix patch after 3 green runs                ▼
                                              from now on: scripts run, AI only on trouble
```

**AI is used in exactly two situations:**

| Situation | What the AI does | How often |
|---|---|---|
| A script has a problem in the middle of a run | Pilot heals / recovers / asks, then a locator patch | Rare, and rarer every week |
| A module has no scripts yet | Bootstrap: tests the module itself; Build: writes the full scripts | **Once per module** (and again only for a big redesign) |

Green runs of scripted modules make **zero** AI calls.

## 2. How the system knows "no script yet"

Each module's file `config/modules/<module>.yaml` has a `scripts` state:

| State | Meaning | What `run` does for this module |
|---|---|---|
| `none` | No scripts | Routes it to **bootstrap** (agent-led testing), then **build** |
| `draft` | Builder wrote scripts, waiting for your review | Bootstrap again only if asked; drafts are not run in suites |
| `ready` | Approved scripts in `tests/` | Normal scripts (L0), AI only on trouble |

The orchestrator's **plan** stage reads this state and splits the run: `ready` modules → pytest;
`none` modules → agent bootstrap (needs `--agent`; without it the plan lists them as "not covered").
A module that is `ready` but whose suite selects no tests for the requested markers is reported as
a coverage gap, never silently skipped.

## 3. Bootstrap: the agent tests a module with no scripts

The agent works from **goals**, using generic skills (open page, fill form, pick option, submit,
read table) and the skills of other modules (login, navigation, provisioners).

1. **Discover (read only):** open the module from the menu; visit every page, tab and dialog;
   map elements, forms, tables, filters, actions and transitions. Nothing is changed yet.
2. **Learn (on its own data only):** fill forms with generated valid data (run-unique names),
   submit, and record what changes on screen and in the DB (read-only SELECTs, including finding
   the module's tables). Buttons like delete, approve, pay, send, cancel are used **only on records
   this run created**; anything else → ask.
3. **Rules:** read the business rules (see §5) and compare what the app did with them.
4. **Test:** run the module's main journeys (per panel and combined admin → vendor) and the edge
   cases from the exploration checklist (`modes-and-reports.md` §2).
5. **Report:** what works, **suspected bugs** (errors, 5xx, UI ≠ DB, rule broken) with evidence,
   and the page map. The pilot's rules all apply: guards, judge, budgets, evidence.

Results of a bootstrap are marked **provisional** until the rules are confirmed (§5).

## 4. Build: the agent writes the full script suite

Right after bootstrap, the builder writes the module **in our normal structure, exactly like a
hand-written module** (it starts from `python -m sgauto new-module <m>`):

| Layer | Generated |
|---|---|
| `config/modules/<m>.yaml`, marker | Module settings and scripts state |
| `domain/` | Enums (values seen in UI and DB), routes + page signatures + ready checks, messages (toasts, validation texts), DB models (read-only SQL with `%s`), oracle **stubs** from the rules, known popups |
| `ui/pages/` | `<page>_locators.py` (fingerprints from the page map) + `<page>_page.py` (`@step` with `result` checks) |
| `ui/flows/`, actor groups | Business tasks as skills with effects |
| `generators/` | Builders (valid unique data) and matrices (edge cases per form) |
| `provisioners/` | UI cook for the module's prerequisites |
| `tests/` | **Deep coverage**: smoke · sanity happy path per panel · combined admin + vendor / franchise workflow · regression for every rule · edge-case matrices per form · DB checks · negative and permission cases |
| `docs/04-modules/<m>.md` | Filled from `_template.md`: rules, pages, flows, tables, coverage |

Then it **proves its own work** before handing it over:
1. All quality checks pass (ruff, architecture tests, markers).
2. Every generated test passes **3 runs in a row on 2 browsers** (except tests that find suspected
   bugs: they stay failing, with a clear message, and are listed for the owner; never xfail, D-58).
3. **Every check can fail:** for each assertion, the builder runs it once against a deliberately
   wrong expected value and confirms it fails (no always-true checks).
4. Coverage table: every rule, page, form and action → which test covers it.

Output: branch `agent/build/<m>` + patch + build report. `scripts` becomes `draft`.

## 5. The two places a human is needed (once per module)

| # | Why | How |
|---|---|---|
| 1 | **Business rules.** The agent can learn how the app *behaves*, but not what is *correct*. If it learned only from the app, today's bugs would become "expected" in the scripts | **The "Business rules" section of `docs/04-modules/<m>.md`** (D-51, `05-testing/test-cases.md`), proposed from the module's product bible `knowledge/bible/<m>.md` (D-53) and approved by you; where it is incomplete, a short list of questions the agent asks you |
| 2 | **Code approval.** Humans decide code (`AGENT.md`) | Review the build branch; you push and merge your way; `scripts` becomes `ready` |

Everything else (discovering, testing, writing, proving, later healing) needs nobody.

## 6. What the builder may write

Only **new files of the module being built** (all layers listed in §4) and its module file, on
its own branch. It never edits core, other modules, shared `common/` code or existing tests. If it
needs a shared change (e.g. a new widget), it lists it in the build report as a request.

## 7. One command: `python -m sgauto test <module>` (D-47)

```
test kyc
  1. KYC has no scripts?  → bootstrap + build (above), then continue
  2. run KYC's scripts (L0, no AI; pilot only if a step is stuck)
  3. explore: the agent thinks of NEW edge cases (checklist + Business rules + existing tests + what it sees),
     tries them on its own data, judges them against the module's Business rules
  4. output: bugs found · new draft test files for them (branch)
  5. you approve → the scripts go into tests/ → next time they run as scripts, no AI
```

Budgets from `config/agent.yaml` limit step 3; without `--agent`-capable settings (no API key) the
command runs step 2 only and says so.

## 8. AI use over time (the goal)

| Week | AI use |
|---|---|
| New module | High, once: bootstrap + build |
| After approval | Near zero: scripts run; AI only for stuck steps |
| UI change | Short burst: pilot heals, fixer patch after 3 green runs; big redesign → re-build that part |

Tracked per module in memory (`runs`, `llm_calls`) and shown in every report: AI calls per run,
per module, trending down.
