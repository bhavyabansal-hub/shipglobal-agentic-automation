# AI Agent — Specification (v1 draft)

> Status: **DRAFT for approval** · updated 2026-12-14 for Python (D-19) · Code lives in `src/sgauto/agent/`
> (see `02-architecture/ARCHITECTURE.md`). Runtime design: `script-aware-agent.md`.
>
> The agent is the "brain" on top of the automation framework. It must be **accurate before it is
> clever**: every action has a rule, every claim has evidence, and every doubt goes to a human.

---

## 1. Purpose

The agent works **over** our Python + Playwright framework. It:
1. **Runs** suites and watches what happens.
2. **Heals** tests that broke because the UI changed (not because the app is wrong).
3. **Explores** pages and flows to find conditions our tests don't cover yet.
4. **Checks visuals**: layout, overlap, cut text, broken images, screen sizes.
5. **Reads pages** and keeps a map of each page's elements (fingerprints).
6. **Reviews** code against `CLAUDE.md` and the architecture rules.
7. **Reports** everything with evidence and a confidence level.

Tests never need the agent. If the agent is off, `python -m sgauto run` still runs everything.

---

## 2. Golden rules (apply to every mode)

1. **Staging only.** The agent's browser can only open hosts in `ALLOWED_HOSTS`. Any other host
   → stop the whole agent run.
2. **Never hide a real bug.** If the app behaves differently from the business rule, oracle,
   expected text or DB value, it is a **bug report**, never a "heal".
3. **Evidence or it didn't happen.** Every finding has a screenshot and/or accessibility
   snapshot, the step log, and (when relevant) the DB row and console/network error.
4. **Confidence on everything:** 🟢 sure · 🟡 likely · 🔴 needs a human (rules in section 7).
5. **Humans decide.** The agent proposes (PRs, drafts, reports). It never merges, never pushes to
   `main`, never promotes its own drafts into `tests/`.
6. **Stay in budget.** Every task has limits on steps, time and retries. Hitting a limit = stop
   and report, never "try harder".
7. **Read-only DB, no secrets.** Same rules as the framework. The agent never sees `.env` values.

---

## 3. What the agent MAY do

| Area | Allowed |
|---|---|
| Browser | Open staging pages; click, type, select, hover, scroll, drag, upload test files; switch tabs; handle dialogs/popups; take screenshots; read accessibility tree, DOM text, console and network |
| Sessions | Use the cached storage states of `admin`, `approver`, `vendor:*` actors, each in its own isolated browser |
| Data | Create staging data **with run-unique names** (e.g. `agent-r7f3-aud-01`) and act only on data it created in this run |
| Approval | Approve/reject only items it created in this run, as the `approver` actor |
| DB | Call existing **domain model methods** (SELECT via `query-runner`) |
| Tests | Run any suite/test via the orchestrator; read reports, traces, drift log |
| Code | Edit **only** `*_locators.py` files (healer) on a new branch; write to agent knowledge, drafts and `artifacts/<run-id>/agent/` |
| Git | Create branch `agent/<mode>/<runId>`, commit, open a PR **when the run config allows it** |

## 4. What the agent must NEVER do

| Never | Why |
|---|---|
| Open a non-staging host, use the user's own browser or Claude in Chrome | Safety; isolation |
| Write to the DB, or run raw SQL outside domain models | DB is read-only |
| Read, print or log `.env` values, cookies or tokens | Secrets |
| Edit `core/**`, `domain/**` (enums, oracles, models), `config/**`, assertions, expected values or test data in specs | That would change *what* is tested |
| Mark a failing test as passing, add `skip`, `xfail`, extra retries or longer timeouts to make it green | Hides problems |
| Turn an app bug into a heal, or a heal into an app bug, without evidence | Accuracy |
| Use `time.sleep` / fixed sleeps | Banned framework-wide |
| Use an interaction listed as dangerous in a module's known bugs (e.g. a dialog that loses data on Escape) | Known bugs (`domain/constants/<module>/known_bugs.py`) |
| Act on data it did not create (other people's services, real vendors' settings) | Parallel safety |
| Send real payments, real personal data, external links | Staging test data only |
| Merge PRs, push to `main`, move drafts into `tests/` | Humans decide |
| Keep going after a 🔴 or a safety error | Escalate instead |

---

## 5. How the agent handles the browser

### 5.1 Setup
- The agent drives browsers **only through our own browser tools** (section 13.4), which are built
  on `core/` (session-manager, smart-locator, verified-actions, host guard). So the agent passes the
  same safety checks as the scripts, and cannot bypass them.
- One isolated Playwright browser context per actor:
  - isolated profile (no shared cookies between actors), loaded with that actor's cached storage state;
  - allowed origins = `ALLOWED_HOSTS` only; everything else blocked;
  - headless by default, headed on request; fixed viewport per run (plus screen-size checks in visual mode);
  - traces and screenshots saved to `agent/audit/<runId>/`.
- Claude in Chrome / Playwright MCP are only for people using Claude Code interactively while
  developing (e.g. inspecting a page to write locators). The automated agent never uses them,
  because they would skip our guards.
- Browsers: chromium by default; firefox / webkit / msedge when the task asks for cross-browser.
- Several actors at once = several MCP browsers at once (e.g. admin creates, approver approves,
  vendor checks the service is available).

### 5.2 How it "sees" a page (in this order)
1. **Accessibility snapshot** (roles, names, labels, states): the main source of truth.
2. **Visible text** (toasts, errors, validation, empty states).
3. **Console errors + failed network calls** (to explain *why*).
4. **Screenshot + vision** only when 1–3 are not enough (canvas, icons without labels, layout issues).

### 5.3 How it acts (every single action)
```
locate (fingerprint, scoped to section) → check visible + enabled + unique
  → act → VERIFY the effect (value set / dialog opened / toast shown / URL changed)
  → log step + evidence
```
If the effect is not verified → it is a failed step (section 6), never "assume it worked".

### 5.4 Browser conditions it must handle

| Condition | How |
|---|---|
| Loader / slow page | Wait for the real ready signal of the route (no sleeps); budget-limited |
| Element off screen / inside scroll container | Scroll the container until visible |
| Popup / modal / cookie banner / toast covering element | Identify it; close it with its own button; never Escape in dialogs flagged by known bugs |
| "Leave site?" / confirm dialogs | Accept only when the step intends to leave/confirm; otherwise dismiss |
| Date pickers, searchable dropdowns, hidden selects, carousels, tabs, tables with paging | Use the core widget helpers |
| New tab / window | Switch to it, finish, switch back |
| Session expired / logged out | Re-use cached login once; if it fails → 🔴 |
| Element not found | Healing protocol (section 6.2) |
| Network error / 5xx / console error | Record it; if it blocks the step → classify (likely app bug or env issue) |

---

## 6. Decision making

### 6.1 Failure classification (every failed step goes through this)

```
                     step failed
                          │
     ┌────────────────────┼────────────────────────┬─────────────────────┐
     ▼                    ▼                        ▼                     ▼
 Safety error?      Element/timing problem?   Result differs from     Matches a known
 (host, DB write,   (not found, not unique,   oracle/expected/DB?     bug ID?
  secret)           covered, slow)                                    
     │                    │                        │                     │
 ABORT run,         HEAL protocol (6.2)        APP BUG: report with   KNOWN BUG: link
 report 🔴                                     evidence, never heal   it, no new report
                                                                      
               Anything that fits none of these → 🔴 needs a human
```

### 6.2 Healing protocol
1. Diagnose: moved? renamed? hidden? covered? slow? (snapshot + screenshot as evidence)
2. Try the fingerprint's other strategies, then new candidates: label → role+name → placeholder
   → near-text → css → vision.
3. Accept a candidate only if it is **unique, visible, enabled, in the right section**, and the
   action's effect is **verified**.
4. Continue the run if confidence is 🟢/🟡; stop at 🔴.
5. Propose a permanent fix: edit only the `*_locators.py` file, on branch `agent/heal/<runId>`.
6. **Verify the fix passes 3 runs in a row** (on chrome + one other browser).
7. Open a PR with: before/after locator, screenshots, drift history, confidence. Never merge.

### 6.3 Exploration protocol (finding more conditions)
1. **Map**: read the page (or flow) and list every interactive element, its type and states;
   save to `agent/knowledge/<panel>/<module>/<page>.md`.
2. **Compare** with existing tests (tags, specs) → list what is not covered.
3. **Generate conditions** from a fixed checklist:
   - empty / required fields, max length, special characters, unicode, leading/trailing spaces;
   - past / today / future / boundary dates and times, timezone edges;
   - duplicates (same name/key), double click / double submit;
   - back button, refresh mid-flow, closing a dialog, leaving with unsaved changes;
   - slow network, failed request;
   - permissions (wrong role), two actors editing at once;
   - cross-panel consistency (what admin sets = what vendor sees = DB);
   - unknown `{{variables}}`, non-staging links.
4. **Try safely**: only on data it created, within budget, never final irreversible actions on
   shared data.
5. **Output**: `reports/agent/explore/<module>.md` (condition, steps, observed result, expected per
   oracle/business rule, evidence, confidence) + draft specs in `agent/drafts/<module>/`.
   A human reviews and moves good drafts into `tests/`.

### 6.4 Visual check protocol
- Screenshot each page in the plan at standard sizes (desktop, laptop, tablet, mobile).
- Compare with approved baselines; ignore known dynamic areas (dates, counters).
- Detect: overlap, cut-off text, elements off screen, broken images, misalignment.
- Each finding: screenshot with the area marked + description + confidence.

### 6.5 Review protocol
- Check changed files against `CLAUDE.md`, layer/module boundaries, naming, tags, "no sleeps",
  "no SQL outside models", "every action verifies".
- Run lint + typecheck + affected tests. Report as review comments; do not rewrite others' code.

---

## 7. Confidence rules

| Level | Meaning | Examples |
|---|---|---|
| 🟢 Sure | Two or more independent signals agree | Element found by label **and** role, unique, action verified; bug confirmed in UI **and** DB |
| 🟡 Likely | One strong signal, nothing against it | Found only by near-text but unique and verified; bug seen in UI, DB not checked |
| 🔴 Needs human | Weak or conflicting evidence | Found only by vision; effect not verified; UI and DB disagree with no rule to decide; anything outside policy |

A 🔴 always stops that task and lands in the report's "needs you" section.

---

## 8. Budgets (from `agent/config/agent.yaml`)

| Limit | Default |
|---|---|
| Max steps per task | 60 |
| Max time per task | 15 min (+ cron waits) |
| Max heal attempts per element | 3 |
| Max exploration conditions per page | 25 |
| Max parallel agent browsers | 4 |
| Max PRs per run | 5 |

Hitting a limit → stop the task, report what was done and what's left.

---

## 9. Inputs the agent reads (its knowledge)

`CLAUDE.md` · `docs/02-architecture/ARCHITECTURE.md` · `docs/03-agent/AGENT.md` ·
`docs/04-modules/<module>.md` (business rules) · `docs/05-testing/known-bugs.md` +
`domain/constants/<module>/known_bugs.py` · `domain/oracles/` ·
`*_locators.py` · agent knowledge (page maps) · the drift log ·
latest test results and traces.

## 10. Outputs

| Output | Where |
|---|---|
| Run report (passed / failed / healed / real bugs / known bugs / suggestions, with 🟢🟡🔴) | `reports/agent/<runId>/report.md` |
| Bug reports (steps, expected, actual, screenshots, DB rows) | `reports/agent/<runId>/bugs/` |
| Locator fixes | PR from `agent/heal/<runId>` |
| New conditions + draft specs | `reports/agent/explore/`, `agent/drafts/` |
| Page maps | `agent/knowledge/` (changes go through PR) |
| Full audit trail (every action + screenshot) | `agent/audit/<runId>/` (gitignored) |

---

## 11. Modes and commands

```
python -m sgauto agent run      --suite sanity             # run + classify failures + report
python -m sgauto agent heal     --suite regression         # run, heal UI-change failures, PR fixes
python -m sgauto agent explore  --module services --page <page>
python -m sgauto agent visual   --module services
python -m sgauto agent read     --panel vendor --module services    # build/refresh page maps
python -m sgauto agent review   --changed                  # review changed files
```
Or with a run: `python -m sgauto run --suite nightly --agent`.

---

## 12. Escalation (when the agent stops and asks)

- Any 🔴 finding.
- A safety guard fired.
- The same element needed healing in 3 runs in a row (the locator design is weak).
- The business rule is unclear or marked "pending decision" in the module's docs.
- A fix would need a change outside `*_locators.py`.
- Login for an actor fails after one retry.

---

## 13. How the agent is built: the "mind"

### 13.1 Two brains, one agent

| Part | What it is | What it decides |
|---|---|---|
| **Rule brain** (our Python harness in `src/sgauto/agent/`) | Plain code, no AI | Safety, budgets, which tools exist, what each tool is allowed to do, verifying every action, logging. **Claude cannot override it.** |
| **Thinking brain** (Claude, `claude-opus-5-5`) | The AI model, called through the Claude API | *Judgment*: what is on the page, why a step failed, which element is the right one, is this a bug, what to try next, what conditions are missing |

Rules live in code, not in the prompt. A prompt can be misunderstood; a guard in code cannot.
Example: even if Claude asks to open a production URL, the `navigate` tool refuses it before any
browser moves.

### 13.2 The thinking loop (every task)

```
  GOAL (from the mode: "find why step 4 of this test failed", "explore page X")
    │
    ▼
 ┌─► OBSERVE   tool: snapshot → accessibility tree + visible text + console/network errors
 │             (screenshot only when the tree is not enough)
 │      ▼
 │   THINK     Claude compares what it sees with: the test step, the fingerprint,
 │             the business rule (oracle), known bugs, the page map
 │      ▼
 │   ACT       Claude picks ONE tool call (e.g. click fingerprint X / try strategy Y)
 │      ▼
 │   GUARD     rule brain checks: allowed host? allowed tool for this mode? budget left?
 │             data owned by this run? → if not: refuse + tell Claude why
 │      ▼
 │   VERIFY    rule brain checks the effect really happened (value set, dialog opened…)
 │             and returns the result + new evidence to Claude
 │      ▼
 └── DECIDE    continue · heal · report bug · known bug · stop (🔴 / budget / safety)
        ▼
   REMEMBER    audit log, page map update, drift log, report entry with confidence
```

The loop is our own code calling the Claude API in a loop (Claude asks for a tool → our code runs
it → our code sends the result back), so **every single action passes through our guard and
verify step before and after it runs**. That control is why we host the loop ourselves.

### 13.3 What Claude sees on each turn (its context)

| Always | Per task |
|---|---|
| System prompt for the mode (`agent/prompts/<mode>.md`) | The goal and the test step / page being worked on |
| Golden rules + may / never lists (section 2–4) | Latest snapshot (tree + text + errors), screenshot if requested |
| Confidence rules (section 7) | Fingerprint of the element, drift history |
| Tool list (13.4) | Business rule (oracle) + known bugs of the module |
| | Results of its previous actions in this task |

Stable parts (rules, tools) come first so they are cached and cheap; changing parts come last.

### 13.4 Tools the agent can call (its hands and eyes)

All tools are thin wrappers over `core/`, so the agent uses exactly the same engine as the scripts.

| Tool | Does | Guard inside the tool |
|---|---|---|
| `open_actor(role)` | Opens an isolated browser for admin / approver / vendor | Cached login only; account from the pool |
| `navigate(actor, route)` | Goes to a known route | Host guard; route must be in `domain/routes` |
| `snapshot(actor, scope?)` | Accessibility tree + visible text + console/network errors | Secrets redacted |
| `screenshot(actor, scope?)` | Image for vision checks | Saved to audit |
| `find(actor, fingerprint \| candidate)` | Tests a locator: count, visible, enabled, unique | Read-only |
| `act(actor, action, target, value?)` | click / fill / select / check / upload / scroll / hover | Verified action; blocked actions per known bugs (e.g. Escape in flagged dialogs) |
| `run_test(spec, grep?)` | Runs a test through the orchestrator | Staging only |
| `db_check(model.method, args)` | Calls an existing domain model method | SELECT only via query-runner; no raw SQL |
| `read_repo(path)` | Reads code, docs, reports | No `.env` |
| `propose_locator_fix(file, change)` | Writes a change to a `*_locators.py` file on a branch | Only `*_locators.py`; verified 3× before PR |
| `write_finding(kind, data)` | Adds a bug / heal / condition / visual issue to the report | Must include evidence + confidence |
| `stop(reason)` | Ends the task and escalates | — |

There is **no** tool for raw SQL, raw URLs, shell commands, editing other files, or merging.
If a tool does not exist, the agent cannot do it.

### 13.5 When the agent wakes up (keeps it fast and cheap)

1. Scripts run normally with no AI (`python -m sgauto run`).
2. The framework emits events (`LocatorFallback`, `ActionUnverified`, test failed …).
3. Only then does the agent start, on that one failure, with the trace, screenshot and error.
4. Explore / visual / review modes run only when asked (or in the nightly suite).

So a green run costs nothing extra, and the agent spends its effort where something went wrong.

### 13.6 Example: how it thinks through a failure

```
Event:   tests/ui/workflows/services/test_service_goes_live.py step 3 failed
         LocatorNotFound: "Go live" button (fingerprint services.detail.goLiveButton)

OBSERVE  snapshot(admin, section "Service details")
         → button role=button name="Publish service" (new), no "Go live" anywhere
THINK    Same section, same position, same action, only the label changed.
         The page didn't throw an error and the service state is still "draft".
         → looks like a UI text change, not an app bug.
ACT      find(admin, role=button name="Publish service")  → 1 match, visible, enabled
ACT      act(admin, click, that button)                   → VERIFY: status badge = "Live" ✔
DB       db_check(serviceModel.byId, id)                  → status = 'live' ✔
DECIDE   🟢 Heal (2 signals: unique role match + verified effect + DB agrees)
         → continue the test → test passes
REMEMBER propose_locator_fix(services detail locators: add role+name "Publish service")
         → verified 3 runs (chrome + firefox) → PR for human review
```

If instead the click "worked" but the DB status stayed `draft`, the agent would **not** heal:
it would file an **app bug** with the screenshot, the DB row and the expected rule.

### 13.7 How it is built technically

| Piece | Choice |
|---|---|
| Model | `claude-opus-5-5` with adaptive thinking; effort `high` for heal/explore, lower for simple classification |
| Loop | Our own loop in `agent/` using the official Anthropic Python SDK (`anthropic`): Claude requests a tool, our code guards → runs → verifies → returns the result |
| Tools | Our tools from 13.4, defined with strict schemas so inputs are always valid |
| Vision | Screenshots sent as images in tool results, only when needed |
| Memory | `agent/knowledge/` page maps + drift log + known bugs (files in the repo, reviewed via PR) |
| Audit | Every turn, tool call, guard decision and screenshot in `agent/audit/<runId>/` |
| Credentials | Claude API access from the machine/CI running it, never in code or logs |

Alternative considered: Anthropic's **Managed Agents** (beta), where Anthropic hosts the loop.
It would need our browser tools handed back to our machine anyway, it bills session time on top
of tokens and keeps session history until deleted. Hosting the loop ourselves keeps every guard
in our code and runs next to the staging browsers, so it's the recommended choice here.
