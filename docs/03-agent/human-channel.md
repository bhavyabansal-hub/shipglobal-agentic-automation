# Human channel (L3): ask, then continue

> Status: **Final** (architecture v5, D-33) · 2026-12-15 · Code: `agent/human`, `agent/coordinator`

---

## 1. When the agent asks

- The judge graded the best option 🔴, and this place allows L3 (`config/agent.yaml` `places`).
- A business rule is unclear or "pending decision" in the module doc.
- A new screen or dialog appears that no skill, memory or safe action can handle.

## 2. What you see

```
⏸  [worker 2] test_vendor_sees_service_after_admin_makes_it_live
   Step 4/9 "Make the service live" (admin)
   A new dialog "Confirm with OTP" blocks the page. I can't find a safe way on.
   Options: 1) type an instruction  2) do it yourself, then type `done`
            `skip` · `bug` · `stop` · `why`
   >
```

The same question appears in a small panel inside the browser page (headed runs) and, for TCMS
runs, in TCMS.

## 3. Your answers

| You type | Agent does |
|---|---|
| An instruction in plain words | Brain turns it into tool calls; the guard checks them; the core verifies; continues. Several matches → numbers them on the page (1, 2, 3) and asks which. None → says what it sees and asks again |
| `done` | You did it yourself in the browser; it re-reads the page, checks the step `needs`/`result`, continues |
| `skip` | The step ends as `skipped by human` (reported, never a pass); the test stops |
| `bug` | Files an app bug with the evidence; the test fails as a real bug |
| `stop` | Saves a checkpoint and stops this test (§7) |
| `why` | Shows what it sees, what it tried and why it is unsure |

Your instruction never bypasses safety: an instruction to open another host, write to the DB or
touch data the run doesn't own is refused with the reason.

## 4. How it works inside (parallel-safe)

- Test workers have no keyboard. So the **coordinator** (main process) owns the human channel.
- Workers talk to it over a **local socket** (Python `multiprocessing.connection`, 127.0.0.1 only,
  a run-unique key kept in `state/run-<id>/coordinator.json`, git-ignored).
- **One question at a time.** Other workers that need you wait in a queue (their tests pause);
  the terminal shows how many are waiting.
- Browser panel: injected in a shadow DOM (isolated from the app, never in locators or
  screenshots); its input goes page → worker → coordinator.
- TCMS: the runner forwards the question (`POST .../question`) and the answer back
  (`runner-and-tcms.md`).
- No answer within 10 min (configurable) → the test stops as 🔴 `broken`, question in the report.

## 5. Learning from your answers

- A successful instruction becomes a **learned path** in memory: `(page, state, step) → actions`.
- Next time the same state appears, L1 tries the learned path (🟡 until it has worked 3 times, then
  🟢 like any verified recovery).
- The report lists learned paths so a human can turn them into proper page-object code.

## 6. Where there is no human

Jenkins and headless runs have max level L2. A 🔴 there stops the test as `broken`, and the report
keeps "what I would have asked" with the evidence, so a human can answer it later (the answer can
be recorded with `python -m sgauto agent triage --run <id>` and becomes a learned path).

## 7. Stop and resume (honest version)

pytest cannot freeze a test in the middle and continue days later. So:
- `stop` records a checkpoint: the test, the step reached, the data this run created.
- `python -m sgauto run --resume <run-id>` re-runs the stopped tests **from their start**, reusing
  the created data and provisioned prerequisites from the checkpoint, and fast-forwards through
  the passed steps at script speed (L0).
