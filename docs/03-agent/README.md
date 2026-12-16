# The agent in one page

> Status: **Final** (architecture v5) · 2026-12-15 · Start here, then read the files in §7.

## 1. What it is, in simple words

Our test scripts are like a **train on rails**: very fast, but if one rail is missing the train
stops and someone has to fix the rail by hand.

The agent is the **driver who knows the whole railway**. When a rail is missing, it:
1. looks at what is wrong,
2. finds a safe way around it,
3. keeps the journey going,
4. writes down exactly where the rail was missing, so it gets fixed for good,
5. and **never says "we arrived" when the train did not arrive** (a real bug is always reported).

It is not a simple tool that only retries. It sees the page, understands the step, knows the
business rules, remembers past runs, asks you when it is truly stuck, and gets better every week.

## 2. Three promises

| Promise | How it is kept |
|---|---|
| **Accurate before clever** | Claude only *proposes*. Our code checks every proposal, verifies every action and grades the confidence (`healing-and-recovery.md` §5) |
| **Never hides a real bug** | A failed step result can never be healed, only reported (`02-architecture/agent-hooks.md` H3) |
| **Tests never need it** | With the agent off, the same tests run at full script speed |

## 3. The ladder: fast first, AI last

```
 L0  SCRIPT    the test runs normally, no AI                               milliseconds
  │  a step is stuck
 L1  MEMORY    find the element again by its fingerprint; known way back   milliseconds
  │  not sure
 L2  CLAUDE    reasons with the page, the step, the rules, the skills      seconds
  │  still stuck
 L3  YOU       pauses and asks you; you type or click; it continues        your time
  │
  └─ every success at L1–L3 is saved → next time it is solved one level lower
```

Most runs never leave L0. The goal is that L2 and L3 get rarer every week.

**Script first, AI only when needed (D-45).** AI is used only when a script gets stuck in the
middle of a run (the ladder above), or when a module has **no scripts yet**: then the agent tests
the module itself and writes the full script suite for it, once (`module-builder.md`).

**One command to test a module (D-47):** `python -m sgauto test kyc` runs KYC's scripts, then the
agent explores new edge cases on its own and turns the good ones into new test scripts for you to
approve. What is "correct" comes from the Business rules in `docs/04-modules/kyc.md` (D-51).

## 4. The parts

| Part | Job in one line | File |
|---|---|---|
| **Pilot** | Lives inside each test worker, answers the core's "help desk" calls | `agent-architecture.md` |
| **Coordinator** | One per run: budgets, memory writer, the human channel | `agent-architecture.md` |
| **Healer** | Scores candidates to find a moved / renamed element (L1) | `healing-and-recovery.md` |
| **Recovery** | Knows which page it is on and the way back (page map + skills) | `healing-and-recovery.md` |
| **Brain** | Claude: reasons when memory is not enough (L2) | `brain-and-tools.md` |
| **Tools** | The only things Claude can do; each one guarded | `brain-and-tools.md` |
| **Guard** | Checks every tool call: host, data ownership, budget, mode | `brain-and-tools.md` |
| **Judge** | Plain-code rules that decide heal / bug / known bug / needs human, and the confidence | `healing-and-recovery.md` |
| **Human channel** | Asks you (terminal, in-browser panel, TCMS) and continues | `human-channel.md` |
| **Memory** | Fingerprints, heals, page map, learned paths, scores | `memory-and-learning.md` |
| **Bootstrap + Builder** | Tests a module that has no scripts, then writes its full script suite | `module-builder.md` |
| **Triage, Fixer, Explorer, Visual checker, Page reader, Reviewer, Eval** | The agent's jobs after or outside a run | `modes-and-reports.md` |
| **Rules** | What it may and must never do | `AGENT.md` |

## 5. Where it runs

| Place | Highest level | Who answers L3 | Locator fixes |
|---|---|---|---|
| Your laptop (`run --agent --headed`) | L3 | you, in the terminal or the browser panel | branch + patch for you |
| TCMS live runner | L3 | the tester, in TCMS or the browser panel | branch + patch |
| Jenkins post-deploy / nightly | L2 | nobody: stops as 🔴, question kept in the report | branch + patch archived |
| Agent off | L0 | — | — |

## 6. How the core helps it

The core gives the agent its nerves: step contracts with real checks, the skill list, the help
desk, the observer, fingerprints, events, page signatures, run state. See
`02-architecture/agent-hooks.md`.

## 7. Reading order

1. `AGENT.md`: rules (may / never, confidence, budgets, escalation)
2. `agent-architecture.md`: parts, packages, processes, five stories from start to end
3. `healing-and-recovery.md`: L1 scoring, recovery, the judge, permanent fixes
4. `brain-and-tools.md`: how Claude is called, its context, its tools, accuracy checks
5. `human-channel.md`: asking you and continuing
6. `memory-and-learning.md`: what it remembers and how it improves
7. `module-builder.md`: script first; a module with no scripts is tested and scripted by the agent
8. `modes-and-reports.md`: triage, fix, explore, visual, read, review, eval; reports
