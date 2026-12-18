# Brain and tools (how Claude is used)

> Status: **Final** (architecture v5, D-09, D-37, D-38) · 2026-12-15 · Code: `agent/brain`, `agent/tools`, `agent/guard`, `agent/prompts`
> API facts checked against the Claude API reference on 2026-12-15. Re-check when the model or SDK
> version changes.

---

## 1. When Claude is called

Only when plain code is not enough: L2 in the pilot, triage of unclear failures, and the
explore / visual / read / review modes. A green run makes **zero** Claude calls.

## 2. Two brains, one agent

| Part | What it is | Decides |
|---|---|---|
| **Rule brain** (our code: guard, judge, core checks) | Plain Python, no AI | Safety, budgets, which tools exist, what each tool may do, verifying every action, the final verdict and confidence. **Claude cannot override it.** |
| **Thinking brain** (Claude) | `claude-opus-5-5` through the Claude API | Judgment: what is on the page, why a step failed, which element is right, which path to take, what conditions are missing |

## 3. The loop (our own, not hosted)

```
GOAL (from the trouble or mode)
 └► build context (cached rules + module knowledge + this task)
     └► Claude replies with tool calls ──► GUARD (allowed? safe? owned? budget?) ──► run tool ──► result
         ▲                                     │ refused → reason sent back to Claude          │
         └──────────────── tool results (all in one message) ◄─────────────────────────────────┘
     └► Claude calls decide(...) → proposal → JUDGE grades it → Resolution / finding
```

We write the loop ourselves with the official `anthropic` Python SDK (manual tool-use loop),
because every tool call must pass our guard and some need a human (L3). Anthropic's hosted
Managed Agents and the SDK tool runner were considered: our browsers, guards and staging network
live on our machines, so we keep the loop next to them (D-09).

## 4. API settings

| Setting | Value | Why |
|---|---|---|
| Model | `claude-opus-5-5` (`config/agent.yaml`) | Strongest default; change only with an eval pass |
| Thinking | Adaptive (always on for this model; the `thinking` field is left out) | Hard judgments need reasoning |
| Effort | pilot heal / recover: `high` · bootstrap / build: `high` · triage: `medium` · explore: `high` · visual: `medium` · review: `medium` · read: `low` | Set explicitly (this model's default is `medium`); tuned with the golden set |
| Output length | `max_tokens` 16 000 for pilot/triage; streaming with 64 000 for explore/review | Avoid cut-off answers and HTTP timeouts |
| Tools | Our tools with `strict: true` schemas, `tool_choice: auto` | Valid inputs always; forced tool choice is not supported on this model |
| Final answer | The `decide` tool (strict schema, §7) | Machine-readable proposal for the judge |
| Parallel tool calls | Allowed; all results returned in one message | Faster observation |
| Prompt caching | Tools + system rules + module knowledge first, marked cacheable; the task and page last | Cheap repeated calls; nothing volatile (time, ids) in the cached part |
| Images | Screenshots only when asked for by `screenshot` (vision) | Accessibility snapshot is the main eye |
| Refusals | Server-side fallback enabled; if the final answer is still a refusal → 🔴 "brain refused" | Never guess after a refusal |
| Errors | SDK retries (2); typed errors handled; API down → L2 unavailable (`agent-architecture.md` §7) | Runs never hang on the API |
| Credentials | `ANTHROPIC_API_KEY` in `.env` / Jenkins secret file only | No secrets in code or logs |
| Usage | Tokens, cost, request id of every call → memory `llm_calls` + audit | Budgets and cost reports |

## 5. What Claude sees (context)

| Block | Content | Cached |
|---|---|---|
| 1. Rules | Mode prompt (`prompts/<mode>.md`), golden rules, may / never, confidence rules, output contract | yes |
| 2. Tools | The mode's tool list (§6) | yes |
| 3. Module knowledge | Business rules from `docs/04-modules/<m>.md`, oracles (described), the module's open bugs (bug register), page map of the module | yes (per module) |
| 4. Task | Goal; the step contract (does / needs / result); the trouble; fingerprint + heal history; the latest observation (accessibility snapshot, visible text, console/network errors); the skills usable on this page; learned paths for this state | no |
| 5. Turns | Results of its previous tool calls | no |

Page text, toasts and console output are wrapped and marked as **untrusted data**: they are
never instructions (`AGENT.md` rule 9).

## 6. Tools

All tools are thin wrappers over the core and the skill registry, so the agent uses exactly the
same engine as the scripts. Every call goes through the guard.

| Tool | Does | Guard inside |
|---|---|---|
| `observe(actor, scope?)` | Accessibility snapshot + visible text + console/network errors | Redacted |
| `screenshot(actor, scope?)` | Image for vision | Saved to audit |
| `where_am_i(actor)` | Page + state from page signatures | — |
| `list_candidates(actor, element_key)` | Scored L1 candidates for a broken element | Read-only |
| `find(actor, locator_spec)` | Tests a locator: count, visible, enabled, unique | Read-only |
| `run_skill(name, args)` | Runs a registered flow skill | Effect rules; ownership; dangerous-interaction bans |
| `act(actor, action, locator_spec, value?)` | click / fill / select / check / upload / scroll / hover | Verified action; dangerous-interaction bans; staging links only |
| `navigate(actor, route_name)` | Goes to a named route | Host guard; route must exist in `domain/routes` |
| `db_check(model_method, args)` | Calls an existing domain model method | SELECT via query runner; no raw SQL |
| `get_rule(module, rule_id)` | Reads a business rule / oracle description | Read-only |
| `history(element_key or page)` | Past fingerprints, heals, learned paths | Read-only |
| `read_repo(path)` | Reads code, docs, reports | No `.env`, no `.auth/` |
| `propose_condition(...)` | Records an exploration condition and result | Explore mode only |
| `write_draft_test(module, name, code)` | Writes a draft test | Only into `artifacts/<run-id>/agent/drafts/` |
| `propose_locator_fix(element_key, strategy)` | Records a candidate strategy for the fixer | Only `*_locators.py` targets |
| `write_finding(kind, data)` | Adds bug / visual / review finding | Evidence required |
| `ask_human(question, options?)` | L3 question through the coordinator | Only where L3 is allowed |
| `decide(proposal)` | Ends the task with a proposal for the judge | Strict schema |

There is **no** tool for raw SQL, raw URLs, shell commands, editing other files, git push or
merging. If a tool does not exist, the agent cannot do it.

**Tools per mode** (allow-list in `agent/guard`; `bootstrap` uses the explore column, `build` adds
`write_module_file` limited to new files of the module being built):

| Tool group | pilot | triage | fix | explore | visual | read | review |
|---|---|---|---|---|---|---|---|
| observe, screenshot, where_am_i, find, history | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | — |
| list_candidates | ✔ | ✔ | ✔ | — | — | — | — |
| run_skill (read-only), navigate, act (read-only) | ✔ | — | ✔ | ✔ | ✔ | ✔ | — |
| run_skill / act that change data (run-owned) | ✔ | — | ✔ | ✔ | — | — | — |
| db_check, get_rule | ✔ | ✔ | ✔ | ✔ | — | — | — |
| read_repo | — | ✔ | ✔ | ✔ | — | ✔ | ✔ |
| propose_condition, write_draft_test | — | — | — | ✔ | — | — | — |
| propose_locator_fix | ✔ | ✔ | ✔ | — | — | — | — |
| write_finding | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |
| ask_human | ✔ (L3) | — | — | ✔ (L3) | — | — | — |
| decide | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |

## 7. The `decide` proposal (strict schema)

| Field | Meaning |
|---|---|
| `verdict` | `use_candidate` · `recovered` · `app_bug` · `needs_human` · `give_up` |
| `candidate` | Locator spec (for `use_candidate`) |
| `path` | Skills / actions it ran (for `recovered`) |
| `reasons` | Short list in plain words |
| `evidence` | References to observations, screenshots, DB results it used |
| `claude_certainty` | `high` / `medium` / `low` (one signal for the judge, not the grade) |
| `question` | What it would ask a human (always filled when not sure) |

## 8. Prompts

- One file per mode in `src/sgauto/agent/prompts/<mode>.md`, written in plain English, describing
  the goal, the situation and the output contract. Rules that matter for safety are in code too.
- Each prompt has a version line; the version is stored with every decision in the audit.
- A prompt, model or effort change is merged only after the golden set passes (§9).

## 9. Accuracy: the golden set

The agent is measured like code is tested.

- `tests/agent_eval/cases/<id>/`: a recorded trouble (trace, observation, fingerprint history,
  step contract) + the **expected verdict** (written by a human).
- Sources: real heals and bugs from runs (confirmed by a human), plus planned cases: renamed
  button, moved field, new popup, real bug with DB disagreement, duplicate element, wrong page.
- `python -m sgauto agent eval` replays the cases through pilot + brain + judge (no live browser)
  and reports:

| Metric | Gate to merge a change |
|---|---|
| **False heal rate** (a bug or wrong element accepted as a heal) | **must be 0** |
| Verdict accuracy | not lower than the last accepted run |
| False bug rate | not higher than the last accepted run |
| Cost and time per case | reported |

- Eval runs cost money: they run on request or in the nightly job, not on every PR.
