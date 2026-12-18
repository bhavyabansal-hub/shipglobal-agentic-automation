# Healing, recovery and the judge

> Status: **Final** (architecture v5, D-35, D-36) · 2026-12-15 · Code: `agent/healer`, `agent/recovery`, `agent/judge`

---

## 1. Kinds of trouble and allowed answers

| Trouble (from the core) | Usual cause | First handled by | Allowed answers |
|---|---|---|---|
| `LOCATOR_NOT_FOUND` | Element renamed, moved, restructured | Healer (L1) | `USE_CANDIDATE`, `RECOVERED_RETRY`, `APP_BUG`, `GIVE_UP` |
| `LOCATOR_NOT_UNIQUE` | New duplicate element, wider scope | Healer (L1) | same as above |
| `BLOCKED` | Popup, overlay, cookie banner, toast over the element | Recovery (L1) | `RECOVERED_RETRY`, `GIVE_UP` |
| `ACTION_NOT_VERIFIED` | Click did nothing visible; slow page; wrong element | Recovery, then brain | `RECOVERED_RETRY`, `USE_CANDIDATE`, `APP_BUG`, `GIVE_UP` |
| `PRECONDITION_NOT_MET` | Wrong page or state before the step | Recovery (L1) | `RECOVERED_RETRY`, `GIVE_UP` |
| `SESSION_EXPIRED` | Logged out | Recovery: one fresh login | `RECOVERED_RETRY`, `GIVE_UP` |
| `RESULT_NOT_MET` | **The app did not do what the step promised** | Judge with evidence | `APP_BUG`, `GIVE_UP`, `SKIP_STEP` (human only) |

## 2. L1 healing: scoring candidates

1. Take the broken element's last good fingerprint from memory (H5).
2. Collect candidates **inside the same scope** (section / dialog), same element family (button,
   link, input, select…).
3. Score each candidate (weights in `config/agent.yaml`, later tuned per page from heal history):

| Feature | Weight |
|---|---|
| Role | 0.20 |
| Accessible name / label | 0.25 |
| Visible text | 0.15 |
| Same section (scope) | 0.15 |
| Nearby text (labels, headers around it) | 0.10 |
| Stable attributes (id, name, type, aria-*) | 0.10 |
| Position in the section | 0.05 |

4. **Gates** (all must hold): visible, enabled, unique in scope, top score at least 0.10 above
   the second.
5. Decision:

| Top score | What happens |
|---|---|
| ≥ 0.85 and gates pass | L1 answers `USE_CANDIDATE` (the core still verifies) |
| 0.65 – 0.85 | L2: Claude decides, with the top candidates and their scores |
| < 0.65 | L2 with the hint "element probably removed or changed a lot" |

Vision (screenshot) is only used by Claude at L2, never by L1, and a vision-only match is 🔴.

## 3. Recovery: "where am I and how do I get back?"

**State detector:** matches the current URL and page signature (H7) → `(page, state)`, plus known
popups from `domain` (e.g. merchant agreement popup).

**Planner:** shortest path in the **page graph** from the current state to the state the step
`needs`. Edges are **read-only skills** (navigation, open, search, close) learned from passing runs
and approved page maps. Steps:

1. Close a known blocker with its own button (never Escape on dialogs listed in the module's
   dangerous interactions, `domain/constants/<module>/dangers.py`).
2. Follow the path with read-only skills; check `needs` after each edge.
3. `needs` holds → `RECOVERED_RETRY`. No path, or a path that would change data → L2.
4. L2: Claude sees the state, the target, and the read-only skills; proposes a path; the judge
   accepts it only if `needs` holds after it.
5. Session expired → one fresh login through the auth flow → retry; fails again → 🔴.

## 4. Verification (done by the core, every time)

A heal or recovery counts only if the core sees, itself:
1. the element is visible, enabled and unique in its scope,
2. the action's effect (value set, dialog opened, URL changed, toast shown…),
3. the step's `result` check passes.

If any of these fails, the original error stands (`HealRejected`).

## 5. The judge: who decides and how sure

The judge is plain code. Claude's proposal is **one signal**; the judge combines signals:

| Signal | Meaning |
|---|---|
| S1 | L1 memory score ≥ 0.85 for the element |
| S2 | Claude chose the element / path |
| S3 | S1 and S2 point to the **same** element |
| S4 | Core verified the action effect |
| S5 | Core verified the step result |
| S6 | DB check or oracle agrees with the UI |
| S7 | The same test is an open bug in the bug register (`05-testing/bug-register.md`) |
| S8 | Vision-only match |
| S9 | Console error or failed request (≥ 400) during the step |

Decision table (first matching row wins):

| # | Situation | Verdict | Confidence |
|---|---|---|---|
| 1 | Safety guard fired | ABORT run | — |
| 2 | S7 | APP_BUG, "seen before" (still failed and red, D-58: never healed, never green) | 🟢 |
| 3 | Heal or recovery, S4 + S5, and (S1 or S3) | HEALED / RECOVERED | 🟢 |
| 4 | Heal or recovery, S4 + S5, only S2 (memory 0.65–0.85) | HEALED / RECOVERED | 🟡 |
| 5 | Heal used and S5 failed | NEEDS HUMAN (wrong element or bug, can't tell) | 🔴 |
| 6 | S8 (vision only) | NEEDS HUMAN | 🔴 |
| 7 | `RESULT_NOT_MET`, no heal on this step, S6 disagrees with expected too | APP_BUG | 🟢 |
| 8 | `RESULT_NOT_MET`, no heal, UI only (no DB/oracle for this step), or S9 | APP_BUG | 🟡 |
| 9 | `RESULT_NOT_MET`, UI and DB disagree with each other | NEEDS HUMAN | 🔴 |
| 10 | Anything else | NEEDS HUMAN | 🔴 |

🔴 → L3 if allowed in this place; otherwise `GIVE_UP` and the test ends `broken` (or `failed` for
rows 7–8 when a human confirms).

## 6. From a heal to a permanent fix

1. A heal is stored as a **candidate strategy** for that element in memory. Next runs try it at L1
   (logged as drift, so it stays visible).
2. The **fixer** checks candidates after each run. When a candidate has passed **3 runs in a row,
   on chromium + one other browser**, it writes a patch to the `*_locators.py` file:
   the new strategy goes first; the old one stays as a fallback until the next release.
3. Output depends on `config/agent.yaml` `fixes.mode`:
   - `branch` (default): local branch `agent/fix/<run-id>` + `fixes/<element>.patch` + evidence;
     the owner reviews and pushes their own way.
   - `pr`: same, plus a PR opened with `GITHUB_TOKEN` (fine-grained, PR rights only).
   - `off`: suggestion in the report only.
4. **Never applied automatically, never merged by the agent** (D-35). A rejected fix lowers that
   pattern's score (`memory-and-learning.md` §6).
5. The same element healed in 3 runs with no merged fix → listed as "weak locator" in the report.

## 7. What healing may never touch

Assertions, expected values, messages, oracles, enums, routes, test files, config, core, domain.
If a real fix needs any of these, the agent reports it as a suggestion for a human.
