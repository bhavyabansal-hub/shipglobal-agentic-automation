# Agent architecture

> Status: **Final** (architecture v5, D-29 … D-43) · 2026-12-15 · Code: `src/sgauto/agent/`
> Read `README.md` first for the simple picture. This file is the full design: parts, packages,
> processes, and five stories that follow one problem from start to end.

---

## 1. Design goals

| Goal | Design answer |
|---|---|
| **Accurate** | Claude proposes; the judge (plain code) decides and grades; the core re-verifies every answer |
| **Safe** | Every tool call passes the guard; recovery uses read-only skills only; agent errors never change a result |
| **Fast** | AI only when scripts and memory can't continue; skills run whole tasks at script speed |
| **Learns** | Every green run refreshes fingerprints; every L1–L3 success becomes memory |
| **Explainable** | Every decision has signals, evidence, level, confidence and the prompt version in the audit |
| **Measurable** | A golden set (`tests/agent_eval/`) scores accuracy before any prompt or model change |
| **Replaceable parts** | Modes, tools, strategies and front-ends are added as files, not by editing others |

## 2. Big picture

```
┌──────────────────────────────── main process: python -m sgauto run --agent ────────────────────────────────┐
│                                                                                                               │
│  COORDINATOR (one per run)                         ORCHESTRATOR                                               │
│   · run budget (calls, cost, fix branches)          preflight → plan → auth → provision → execute → report    │
│   · memory writer (single writer)                        │                                                     │
│   · human channel: terminal / TCMS / panel relay         │ pytest -p sgauto.agent.pilot                        │
│   · local socket for workers                             ▼                                                     │
│        ▲                                  ┌──────────── worker 1..N (separate processes) ─────────────┐      │
│        │ ask budget, ask human,           │ test → actor → flow → page → CORE                          │      │
│        │ send learning events             │                         │ stuck? help desk (H3)            │      │
│        └──────────────────────────────────┤                         ▼                                  │      │
│                                           │ PILOT: L1 healer + recovery (memory snapshot)              │      │
│                                           │        L2 brain (Claude) via tools + guard                 │      │
│                                           │        judge grades → Resolution back to core              │      │
│                                           └─────────────────────────────────────────────────────────────┘      │
│  AFTER PYTEST: TRIAGE (classify failures) → FIXER (verify heals, locator patches) → REPORTER                 │
└───────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
         │ memory DB (shared MySQL schema / SQLite)        │ artifacts/<run-id>/agent/        │ TCMS (runner)
```

## 3. Packages (`src/sgauto/agent/`)

| Package | Job | Uses | Must NOT |
|---|---|---|---|
| `coordinator` | One per run in the main process: budgets, memory writer, human channel hub, local socket server | memory, human, report | Drive a browser |
| `pilot` | pytest plugin loaded in each worker: implements the core `Assist`; runs the ladder L1 → L2 → L3 | healer, recovery, brain, judge, coordinator client | Pass a step by itself |
| `brain` | Claude loop: builds context, calls the API, runs tool calls through the guard, returns a proposal | tools, guard, prompts | Decide the final verdict or confidence |
| `prompts` | Versioned system prompts per mode (`<mode>.md`) | — | Hold rules that only live in prompts (rules are code) |
| `tools` | The agent's hands and eyes: thin wrappers over core, skills, domain models, memory | core, ui.flows (skills), domain | Expose raw SQL, raw URLs, shell or file writes outside allowed paths |
| `guard` | Checks every tool call before it runs: mode allow-list, host, ownership, skill effect, known-bug bans, budget | core guards, state | Be bypassed: tools are only callable through it |
| `judge` | Deterministic decision table: verdict + confidence from signals | — (pure functions) | Call Claude or the browser |
| `healer` | L1 candidate scoring against fingerprints; heal records | memory snapshot, core observe | Accept a candidate without core verification |
| `recovery` | State detector (page signatures) + planner (page graph of read-only skills) + known popups | memory, domain routes, skills | Use data-changing skills |
| `human` | Question/answer protocol and front-ends: terminal, in-browser panel, TCMS | coordinator | Bypass guards for an instruction |
| `memory` | Working-memory store (SQLAlchemy Core), migrations, snapshot loader, approved-knowledge export | — | Point at `qa_1` |
| `report` | Agent report, bug reports, heals, audit trail, TCMS statuses | — | Change test results |
| `modes` | One file per job: `triage`, `fix`, `explore`, `visual`, `read`, `review`, `eval` | all above | Skip the guard or the judge |

Inside the agent, dependencies also point one way:
`modes / coordinator / pilot` → `brain` → `tools` → `guard` → `judge · healer · recovery · memory · human · report` → core / domain / ui.flows.

## 4. Four ways the agent runs

| Way | Started by | When | What it does |
|---|---|---|---|
| **A. In the run (pilot)** | `python -m sgauto run --agent` (or suite `agent: true`, or the TCMS runner) | While tests run | Answers the core's help desk: heal, recover, ask the human, or report a bug, so the test continues |
| **B. After the run** | Same command, after pytest | Run finished | **Triage** classifies every failure from artifacts; **Fixer** turns repeated, verified heals into locator patches; **Reporter** writes the report |
| **D. No scripts yet** | Plan stage, for modules with `scripts: none` (D-45) | When the module is in the run | **Bootstrap** tests the module itself, then the **builder** writes its full script suite (`module-builder.md`) |
| **C. On demand** | `python -m sgauto agent <mode>` | Any time / nightly | `explore`, `visual`, `read`, `review`, `eval`, `triage --run <id>`, `fix` |

Settings per place come from `config/agent.yaml` (`places:` section):

| Place | max level | human channel | fixes.mode |
|---|---|---|---|
| laptop | L3 | terminal + browser panel (headed) | branch |
| runner (TCMS) | L3 | TCMS question + browser panel | branch |
| jenkins | L2 | none (question saved in report) | branch (patch archived) |

## 5. The life of one trouble (main sequence)

```
 1. Core: step "Make the service live" → locate GO_LIVE → not found
 2. Core: TroubleRaised event; help desk → pilot.on_trouble(Trouble)
 3. Pilot: ask coordinator "budget left for this test/run?"            (no → GIVE_UP)
 4. Pilot: known bug signature match? (judge)                           (yes → GIVE_UP, triage marks known_bug)
 5. Pilot L1: recovery.where_am_i() — right page? popup in the way?
              healer.score(candidates in scope vs fingerprint of GO_LIVE)
 6. Judge: L1 enough? (score ≥ 0.85, unique, gap to second ≥ 0.10) → Resolution(USE_CANDIDATE, L1)
              else → L2
 7. Pilot L2: brain with goal + step contract + observation + fingerprint history + skills
              Claude calls tools (find, snapshot, run_skill …) → each call through the guard
              Claude ends with decide(proposal, reasons, evidence refs)
 8. Judge: grades the proposal from signals → 🟢 / 🟡 continue · 🔴 → L3 if allowed, else GIVE_UP
 9. Pilot L3 (if allowed): coordinator asks the human; answer → brain turns it into tool calls → judge
10. Core: re-verifies the answer (unique/visible/enabled → action → effect → step result)
11. Core: StepHealed event (or HealRejected → original error)
12. Coordinator: writes heal event + new fingerprint + metrics to memory; audit + report entries
```

## 6. Five stories

### Story 1: a button was renamed ("Go live" → "Publish service")
1. Core cannot find `GO_LIVE` → help desk.
2. L1: in the "Service details" section, one button has the same role, same position, same nearby
   text; name differs. Score 0.78 → not enough for L1 alone.
3. L2: Claude sees the snapshot: no "Go live", one "Publish service" button, page shows status
   "Draft". It proposes that button.
4. Judge: memory (0.78) and Claude agree on the same element → two signals → 🟢 if verified.
5. Core clicks it, sees the effect, step result "status badge = Live" passes → `StepHealed` 🟢.
6. Test continues and passes; result status `healed`.
7. After 3 green runs with this heal (chromium + one other browser), the fixer writes a patch
   adding `role=("button", "Publish service")` first in `GO_LIVE`, on branch `agent/fix/<run-id>`.

### Story 2: wrong page / popup in the way
1. Step `vendor.services.open_service` needs `on_page(SERVICES_LIST)`; precondition fails.
2. L1 recovery: state detector says "Dashboard + merchant agreement popup" (a known popup in
   `domain`). Plan: close popup with its own button → `vendor.nav.open_services` (READ_ONLY skill).
3. Runs the plan, `needs` now holds → `RECOVERED_RETRY` 🟢. No Claude call needed.
4. If the state was unknown, L2 Claude gets the page and the list of read-only skills and proposes
   a path; the judge only accepts it if `needs` holds afterwards.

### Story 3: a real bug
1. `make_live` clicks the right button (primary locator, no heal), but the result check
   "status = Live" fails; the badge still says "Draft".
2. Help desk: `RESULT_NOT_MET`. Allowed answers: `APP_BUG` / `GIVE_UP` only.
3. Pilot gathers evidence: screenshot, snapshot, console errors (a 500 on the publish request),
   DB check `service_model.by_id` → status `draft`.
4. Judge: UI + DB + failed request agree → `APP_BUG` 🟢 → test **fails** as a real bug with a ready
   bug report (steps, expected, actual, evidence).

### Story 4: stuck, ask the human, continue
1. A new "Confirm with OTP" dialog appears before publishing. L1 has no memory of it; L2 Claude
   finds no skill that fits and no safe action → 🔴.
2. Laptop run, L3 allowed: terminal and browser panel show
   `⏸ Step 4/9 "Make the service live": a new dialog "Confirm with OTP" blocks the page. What should I do?`
3. Tester types: `enter 123456 in the OTP box and press Confirm` (staging OTP).
4. Brain turns it into tool calls (fill, click), guard checks them, core verifies the dialog closed
   and the step result passed → continues.
5. Memory saves a **learned path** for this state; next time it is solved at L1 (🟡 until it has
   worked 3 times). The report lists it so a human can add it to the page object properly.

### Story 5: nightly in Jenkins (no human)
1. Nightly suite runs with `--agent`; place `jenkins` → max level L2.
2. Two tests healed 🟢, one stopped 🔴 (question kept in the report: "what I would have asked").
3. Triage classifies all failures; fixer writes one patch (a heal that reached 3 green runs).
4. Report: passed / healed / real bugs / known bugs / broken / needs you; patches and evidence are
   archived as build artifacts. Exit code from the test results (`orchestrator.md` §3).

## 7. When parts of the agent fail

| Failure | Behaviour |
|---|---|
| Claude API down, rate-limited or refuses | L1 still works; L2 troubles become 🔴 "brain unavailable"; run continues |
| Memory DB down | Pilot works without memory snapshot (L2/L3 only); learning is written to `artifacts/<run-id>/agent/memory_backlog.jsonl` and loaded later |
| Coordinator unreachable from a worker | That worker's pilot answers `GIVE_UP`; tests fail normally |
| Any exception inside the agent | Logged in audit; core raises the test's original error |
| Budget exhausted | `GIVE_UP` with reason "budget"; listed in the report |
| Safety guard fires | Run stops (exit 3), whatever the agent wanted |

## 8. Speed targets

| Level | Target |
|---|---|
| L0 | No overhead beyond fingerprint capture (< 5 ms per locate) |
| L1 | < 300 ms per trouble (memory snapshot in RAM) |
| L2 | < 60 s per trouble typical; budget 3 min |
| Green run cost | Zero Claude calls |

## 9. What is built when

| Phase | Agent parts |
|---|---|
| 1 | Core hooks H1–H9 (no agent yet), with unit tests |
| 5a | coordinator, pilot, memory, healer (L1), recovery, judge, brain (L2), guard, tools, human (terminal) → **first end-to-end heal → core v1 locked** |
| 5b | triage, fixer, report, golden set + `agent eval`, browser panel, TCMS questions (with runner) |
| 6 | bootstrap + module builder (first used to build the Services module) |
| 7 | explore, visual, read (page maps), review |
