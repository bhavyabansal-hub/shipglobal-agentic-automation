# Live runner and TCMS

> Status: Final (v5) (decision D-21) · Code: `src/sgauto/runner/`, `src/sgauto/integrations/tcms/`

## 1. What the owner wants

Click **Run** in TCMS → the UI automation starts **live on screen**: Chrome opens and you watch it
work, with live steps and a result per case in TCMS. No Jenkins needed for this.

## 2. Option 1 first: runner on the tester's own machine

```
TCMS  [▶ Run TC-101, TC-102]  ── creates a job
        ▲                          │
        │ results, live steps      │ runner asks "any job for me?" every few seconds
        │                          ▼
  RUNNER  python -m sgauto runner   (on the tester's laptop)
        └─ python -m sgauto run --cases TC-101,TC-102 --headed
             └─ Chrome opens on this screen; agent heals; asks the tester when stuck (L3)
```

- **The runner pulls jobs (polling).** TCMS never connects into a laptop: no open ports, no
  firewall problems, and the same runner works on a server later.
- One runner per machine, named by `RUNNER_NAME`; TCMS can target a runner or "any".
- Results go back per case id; live steps come from the core event bus.
- If TCMS is down, the runner waits and retries; a running job keeps running and reports when
  TCMS is back. Normal runs (`python -m sgauto run`) never need TCMS.

**Option 2 (later):** runner on a server with a virtual screen; the live browser picture is
streamed into the TCMS page. Only the runner's display setting changes, not the tests.

## 3. Linking tests to TCMS cases

```python
@pytest.mark.sanity
@pytest.mark.tcms("TC-101")
def test_vendor_creates_and_pays_order(vendor, prepare): ...
```

| Lives in TCMS | Lives in this repo |
|---|---|
| Case id, title, description, manual steps, priority, owner, run history | The automated test (code, data, checks) |
| "Is this case automated?" (filled by `tcms-sync`) | `@pytest.mark.tcms("<id>")` on the test |

- **We do not pull test cases from TCMS to run them.** An automated test is code; a text case
  can't run by itself, and runs would break when TCMS changes or is down.
- **The test function is the test case** (D-51, `05-testing/test-cases.md`).
  `python -m sgauto tcms-sync` collects every test through pytest (tcms id, name, docstrings,
  markers) and sends the list to TCMS after merges. Manual cases are kept in TCMS.
- Later (agent): read a case's manual steps from TCMS to write a **draft** test for human review.

## 4. Contract with TCMS (to agree with the TCMS owner)

| Direction | Call | Payload (fields) |
|---|---|---|
| runner → TCMS | `GET  /api/automation/jobs/next?runner=<name>` | → job id, case ids or suite, env, browser, requested by |
| runner → TCMS | `POST /api/automation/jobs/<id>/start` | runner, run id, framework version |
| runner → TCMS | `POST /api/automation/jobs/<id>/events` | case id, step, status, time, message (live) |
| runner → TCMS | `POST /api/automation/jobs/<id>/results` | case id, status, duration, error, screenshot/trace link, healed, confidence |
| runner → TCMS | `POST /api/automation/jobs/<id>/question` | (L3) question, options; TCMS returns the tester's answer |
| runner → TCMS | `POST /api/automation/jobs/<id>/finish` | totals, exit code, report link |
| sync → TCMS | `PUT  /api/automation/cases` | automated case list |

Auth: a token in `TCMS_TOKEN` (`.env` / Jenkins). Endpoint names are proposals until the TCMS side exists.

### Result statuses

| Our status | Meaning |
|---|---|
| `passed` | Passed with no help |
| `healed` | Passed after the agent fixed a locator/step (confidence attached) |
| `failed` | Real app bug (evidence attached) |
| `broken` | The test itself broke and could not be healed |
| `known_bug` | Failed as expected for a known bug id |
| `skipped` | Not run (reason attached) |
