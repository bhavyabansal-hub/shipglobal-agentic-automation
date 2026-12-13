# Script-aware browser agent (self-healing, goal-driven, human-guided)

> Status: **Draft design** · updated 2026-12-14 · Target: **this** framework (Python + Playwright,
> D-17/D-19). The old vendor repo turned out to be Selenium/SeleniumBase, so the agent is built here.
> Builds on `AGENT.md` (rules, may / never, confidence) and adds the runtime design.

---

## 1. Idea in one line

An agent that thinks and acts in the browser like Claude in Chrome, **but starts from our
scripts instead of from zero**. Our page objects and flows are its skills, our tests are its
goals, our business rules are its judge, and its memory makes it better after every run.

## 2. Why it beats a general browser agent

| Claude in Chrome (general) | Our script-aware agent |
|---|---|
| Starts every task from zero: reads the page, guesses | Knows every page, element and flow from our scripts + memory |
| Clicks element by element (one AI call per click: slow) | Calls whole script skills (`open_service("X")`): one decision runs many steps at script speed |
| Doesn't know what "correct" means | Knows each step's expected result and the business rules (oracles) |
| Forgets after the session | Memory: fingerprints, page map, learned paths, scores; gets better every run |
| Rules are only in the prompt | Rules enforced in code (staging only, read-only DB, owned data only) |
| Needs AI for every step | AI only when scripts + memory can't continue |

## 3. Autonomy ladder (fast first, AI last)

```
 L0  SCRIPT        runs normally, full speed, no AI                         ~ms per step
  │  step fails / unexpected state
 L1  MEMORY        heal locator by fingerprint score; recover via page map  ~ms
  │  not confident
 L2  BRAIN         Claude reasons with goal + page + script skills + memory ~seconds
  │  still stuck
 L3  HUMAN         pauses, asks you; you instruct (or click); it continues   your time
  │
  └─ every L1–L3 success is saved to memory → next time it's solved at a lower level
```

Most runs never leave L0. The aim is that L2/L3 become rarer every week.

## 4. Components

```
 ┌────────────────────────────────────────────────────────────────────────────┐
 │ Your existing tests (pytest)  ─ unchanged test logic                       │
 ├────────────────────────────────────────────────────────────────────────────┤
 │ Instrumentation layer (pytest plugin + decorators)                         │
 │   @step(needs, does, result) on page-object / flow methods                 │
 │   heal.locator("key", primary=...) in page objects                         │
 ├──────────────┬──────────────┬──────────────┬───────────────┬───────────────┤
 │ Browser      │ Supervisor   │ State        │ Recovery      │ Human channel │
 │ connector    │ watches all  │ detector     │ planner       │ terminal +    │
 │ attach /     │ tabs, popups,│ "which page, │ page-map path │ in-browser    │
 │ persistent / │ dialogs, nav,│  which state │ using script  │ panel         │
 │ fresh;       │ console,     │  am I in?"   │ skills        │               │
 │ headed/less  │ network      │              │               │               │
 ├──────────────┴──────────────┴──────────────┴───────────────┴───────────────┤
 │ Brain: Claude (official Anthropic Python SDK, claude-opus-5-5)             │
 │   tools = our script skills first, raw browser actions only as fallback    │
 ├────────────────────────────────────────────────────────────────────────────┤
 │ Healer (fingerprint scoring) · Scorer/Improver · Explorer · Reporter       │
 ├────────────────────────────────────────────────────────────────────────────┤
 │ Memory store (separate DB, never qa_1) + approved knowledge in git         │
 └────────────────────────────────────────────────────────────────────────────┘
```

| Component | Job |
|---|---|
| **Browser connector** | `attach`: connect to an already-open Chrome (dedicated "Automation Chrome" profile started with a debugging port; Chrome blocks this on the personal default profile). `persistent`: saved profile, logins kept, headed or headless. `fresh`: clean isolated contexts for Jenkins/parallel. One switch: `--browser-mode`. |
| **Instrumentation** | Wraps existing page-object/flow methods so every step has: what it needs (precondition), what it does, what result proves it worked (postcondition). Minimal changes to existing code. |
| **Supervisor** | Listens to every page and tab in the browser: new tabs/popups, dialogs, navigations, crashes, console errors, failed requests. Notices when the page is not in the state the script expects (for example someone clicked). |
| **State detector** | Identifies the current page and state from URL + page signature (key elements) stored in memory. |
| **Recovery planner** | Finds a path from the current state to the state the next step needs, using the page map. Edges of the map are **script skills** (e.g. `ServicesList.open_service(name)`), so recovery runs at script speed. |
| **Brain (Claude)** | Used at L2. Gets the goal, current page snapshot, the list of script skills as tools, memory hints and rules. Chooses the next skill (or a raw action if no skill fits). Every choice goes through guards and is verified. |
| **Human channel** | L3 pause (section 6). Terminal prompt plus a small panel inside the browser page. |
| **Healer** | Fingerprint scoring for broken locators (see section 7). |
| **Scorer / Improver** | Scores tests, steps, locators after every run; proposes improvements (section 8). |
| **Explorer** | "Test other conditions": composes script skills with varied data/steps (section 9). |
| **Memory store** | Section 10. |

## 5. How it thinks (one decision)

What Claude receives at L2:

| Part | Example |
|---|---|
| Goal | "Step 4 of `test_vendor_sees_new_service`: make service X live. Needs: Service Details page, status Draft. Result: status badge Live." |
| Where it is | Current URL, page signature match, accessibility snapshot (screenshot only if needed), open tabs, last errors |
| What it can do | Script skills as tools: `ServicesList.search(name)`, `ServicesList.open_service(name)`, `ServiceDetails.go_live()` … plus fallback `click(target)`, `fill(target, value)`, `navigate(route)` |
| What it remembers | Learned paths, past heals on this page, known bugs, last human instructions for this spot |
| Rules | Staging only, owned data only, never change what the test checks, verify every action, confidence levels |

What it must answer: the next skill/action + why + expected result. The harness runs it,
**verifies the result**, and feeds back what happened. Loop until the step's result holds, or
the budget is used, then go to L3.

## 6. When stuck: ask the human, then continue

```
⏸  Stuck at step 4/9: need "Service Details" for service X. I can't find the way.
   Tell me what to do next, or do it yourself in the browser.
   > click the three dots next to service X, then Edit
```

| You type | Agent does |
|---|---|
| An instruction in plain words | Finds matching element(s), acts, verifies, continues. Several matches → numbers them on the page (1, 2, 3) and asks which. None → says what it sees, asks to rephrase |
| `done` | You did it yourself; it re-reads the page and continues from the same step |
| `skip` | Step reported as skipped (never hidden), moves on |
| `bug` | Files an app bug with screenshot + evidence, stops this test |
| `stop` | Saves checkpoint and stops; `resume <run-id>` continues later from this step |

The same prompt appears in a small panel inside the browser page (shadow DOM, isolated so it
can't affect the app, locators or screenshots; hidden in headless/CI). Every instruction becomes
a **learned path** in memory, so the same question isn't asked twice.

## 7. Self-healing locators

1. Every passing run saves a **fingerprint** per element: role, accessible name, label, text,
   tag, id, stable classes, parent section, nearby text, position.
2. Locator not found → score every candidate on the page against the fingerprint.
3. High score + unique → use it (🟢). Medium → Claude decides with snapshot + fingerprint (🟡).
   Low → fail as a real change or bug (🔴).
4. Every action verified after it runs. If the action "works" but the result is wrong, it's a
   **bug**, not a heal.
5. Same heal works 3 runs in a row → permanent locator fix applied automatically (locator files
   only) and listed in the run report; anything else goes as a suggestion for review.

No machine-learning model is trained. Memory + weighted similarity + Claude for hard cases is
more accurate, explainable and works from the first run. Heal history later tunes the weights
(e.g. "labels change often on this page, roles don't").

## 8. Scoring and self-improvement

Recorded per run, per step: duration, wait time, retries, heals, fallback strategy used,
recoveries, human help, pass on retry (flaky).

| Score | Action |
|---|---|
| Locator health (heals / fallbacks over time) | Auto-strengthen after verification |
| Step speed (slow steps, long waits) | Suggest the right wait / reuse of state |
| Test stability (flaky passes) | Report with evidence |
| Autonomy (how often L2/L3 needed) | Learn paths; target: fewer every week |

Rule: only verified locator fixes apply automatically. Changes to test logic are suggestions a
human approves, so the agent can never "improve" a test into one that misses real bugs.

## 9. Testing other conditions

`explore <module> --flow <flow> --conditions "empty name, past date, double submit, wrong role"`

- Reuses script skills; changes data or step order per condition.
- Judges results with the business rules and expected messages.
- Saves every condition tried + result in memory (no repeats, full history).
- Writes draft tests for useful cases; a human promotes them.

## 10. Memory

| Store | Holds | Where |
|---|---|---|
| Working memory | Changes every run | Separate small DB shared by laptops and Jenkins (e.g. MySQL schema `ui_automation_memory`; SQLite for a single laptop). **Never `qa_1`.** |
| Approved knowledge | Permanent, reviewed | Git (locator files, page map exports, rules) |

| Table | Holds |
|---|---|
| `elements` | Element key → latest fingerprint, last seen, stability score |
| `heal_events` | Broken → chosen element, score, level (L1/L2/L3), confidence, outcome |
| `page_states` | Page signatures used by the state detector |
| `page_graph` | Transitions: state A + skill → state B |
| `learned_paths` | Human instructions turned into reusable paths |
| `checkpoints` | Run, test, step, created data, current state, for resume |
| `step_metrics` | Speed, waits, retries, heals per step per run |
| `runs` | Suite, browser, mode, results, autonomy level counts |
| `conditions` | Explored conditions, results, bug or not |
| `feedback` | Human corrections ("wrong heal", "real bug"), lowering future scores for that pattern |

## 11. Speed

- L0 is plain script speed; AI is never in the normal path.
- L1 is milliseconds (in-memory fingerprint cache loaded once per run).
- L2 uses **skills**, so one AI decision can run a whole flow at script speed.
- `fresh` + headless + parallel in Jenkins; `persistent` keeps logins; `attach` is for working
  together (one shared window, not parallel).

## 12. Safety (unchanged)

Staging hosts only · `qa_1` read-only · secrets only in `.env` / Jenkins credentials · acts only
on data the run created · never edits assertions or expected values · never merges ·
dedicated Chrome profile, never the personal one.

## 13. Where it plugs in (answered 2026-12-14)

| Question | Answer |
|---|---|
| Where `@step` and healing hooks live | `sgauto.core.steps` (`@step`) and `sgauto.core.locators` (fingerprints, capture, strategy registry) |
| How browsers start (three modes) | `sgauto.core.browser` (`fresh` / `persistent` / `attach`, headed or headless); the TCMS runner uses headed |
| How tests are organised for suites | pytest markers + `config/suites/*.yaml` (`05-testing/test-suites.md`) |
| Keep the old repo's structure? | No: new repo with `02-architecture/ARCHITECTURE.md`; the old repo's knowledge (queries, rules, app quirks) moves into `domain` module by module |
| Human channel in TCMS | `POST .../question` in the runner contract (`02-architecture/runner-and-tcms.md`) |
| Memory store | D-26: separate small DB (`AGENT_MEMORY_DSN`) + approved knowledge in git |
