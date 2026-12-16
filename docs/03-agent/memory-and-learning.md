# Memory and learning

> Status: **Final** (architecture v5, D-26, D-34) · 2026-12-15 · Code: `agent/memory`

---

## 1. Two kinds of memory

| Kind | Holds | Where | Changes |
|---|---|---|---|
| **Working memory** | Fingerprints, heals, page graph, learned paths, metrics, runs | A small database (§2) | Every run |
| **Approved knowledge** | Locator files, page maps | Git: `*_locators.py`, `knowledge/<panel>/<module>/<page>.yaml` | Only through reviewed PRs |

The working memory can always be rebuilt from git + new runs; nothing in it is the only copy of
something important.

## 2. Where the working memory lives

| Setup | DSN (`AGENT_MEMORY_DSN` in `.env`) | Use |
|---|---|---|
| **Shared (target)** | MySQL schema `ui_automation_memory` on a server the owner provides, own user with read/write on that schema only | Laptops, TCMS runner and Jenkins learn together |
| Single laptop / offline | `sqlite:///state/agent_memory.db` | Development, no shared server yet |

- **Never `qa_1`.** Preflight refuses a memory DSN with the same host + database as `DB_*`.
- Library: **SQLAlchemy Core** (agent only). Schema changes as numbered SQL migrations in
  `agent/memory/migrations/` with a `schema_version` table.
- **One writer per run:** workers send learning events to the coordinator, which writes. Workers
  read a **snapshot** loaded at start (only the modules in the plan), so L1 is fast and SQLite
  never locks.
- Rows carry the environment (staging host), browser and framework version.

## 3. Tables

| Table | Holds |
|---|---|
| `elements` | Element key → latest fingerprint, last seen, stability score |
| `fingerprint_history` | Fingerprint changes over time per element |
| `heal_events` | Trouble → chosen element / path, score, level (L1–L3), signals, confidence, outcome |
| `candidate_strategies` | Healed strategies waiting for 3 green runs; fix status |
| `page_states` | Page signatures and states seen |
| `page_graph` | State A + skill → state B (read-only edges used by recovery) |
| `learned_paths` | Human instructions turned into reusable paths, success count |
| `checkpoints` | Run, test, step, created data, for resume |
| `step_metrics` | Duration, waits, retries, heals per step per run |
| `runs` | Suite, place, browser, results, counts per level (L0–L3) |
| `conditions` | Explored conditions, results, bug or not |
| `feedback` | Human corrections ("wrong heal", "real bug", "fix rejected") |
| `llm_calls` | Mode, prompt version, tokens, cost, request id, duration |
| `schema_version` | Migration level |

## 4. What gets learned, when

| Event | Learning |
|---|---|
| Every green step | Fingerprint of each element refreshed (H5); page graph edge confirmed |
| A heal 🟢/🟡 | `heal_events` + candidate strategy; next runs try it at L1 |
| 3 green runs with a candidate (2 browsers) | Fixer writes a locator patch (`healing-and-recovery.md` §6) |
| A human instruction that worked | Learned path (🟡, then 🟢 after 3 successes) |
| A human correction | `feedback` row; the scores of that pattern go down |
| A rejected fix | Candidate marked rejected; not proposed again for that element |
| Many heals on one page | Scoring weights tuned for that page (e.g. "labels change here, roles don't") |
| Pass only on retry | Test marked flaky in metrics and report |

## 5. Scores the agent keeps

| Score | Used for |
|---|---|
| Locator health (heals / fallbacks over time) | "Weak locator" list in the report |
| Step speed (slow steps, long waits) | Suggestions for better waits |
| Test stability (flaky passes) | Report with evidence |
| Autonomy (how often L2 / L3 were needed) | The weekly target: fewer every week |
| Agent accuracy (from feedback and the golden set) | Gate for prompt / model changes |

## 6. Retention and privacy

- Raw per-run rows: 90 days; aggregated scores kept.
- No secrets and no personal data: fingerprints and snapshots are redacted by the core (H4);
  screenshots stay in `artifacts/`, never in the database.
