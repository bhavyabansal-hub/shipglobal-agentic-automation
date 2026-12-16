# Test cases (the test function IS the test case)

> Status: **Final** (D-51, replaces D-48) · 2026-12-16 · Checked by `tests/unit/test_architecture.py`
> · Sync: `src/sgauto/integrations/tcms/` (Phase 3)

## 1. The idea in simple words

Same way as the API repo: **one test function = one test case**. There is no separate list of
cases, so cases and scripts can never disagree.

| What | Where | Written by |
|---|---|---|
| **What is correct** (business rules) | `docs/04-modules/<module>.md` → "2. Business rules" | A person, once per module, short |
| **Module settings** | `config/modules/<module>.yaml` | Developer |
| **Automated test cases** | `tests/ui/<panel>/<module>/test_*.py` (one function = one case) | People or the agent |
| **Manual / planned cases** (no script yet) | TCMS | Testers |

## 2. How a test case looks

```python
"""Vendor KYC submit (UI).

Rules (docs/04-modules/kyc.md):
  - All required docs uploaded -> toast "KYC submitted successfully", status "Under review"
  - File over 5 MB -> error, Submit stays disabled
"""

@pytest.mark.sanity
@pytest.mark.ui
@pytest.mark.vendor
@pytest.mark.kyc
@pytest.mark.tcms("TC-KYC-001")
def test_vendor_submits_valid_kyc(...):
    """Vendor uploads all required docs and submits -> status Under review."""
```

- **File docstring:** what the file covers and the rules it checks.
- **Function docstring:** what this case checks (TCMS shows it as the case description).
- **Asserts:** the expected result; messages come from `domain/messages`, never typed by hand.
- **`tcms("TC-<MODULE>-<NNN>")`:** the case id in TCMS; unique, never reused.

## 3. Checks (fail the build)

`tests/unit/test_architecture.py`:
- every test in `tests/ui`, `tests/api`, `tests/smoke` has a docstring, a `tcms(id)` marker,
  exactly one level marker, `ui` or `api`, a panel marker and a module marker (all registered);
- every module in `config/modules/` has `docs/04-modules/<module>.md` with a "2. Business rules"
  section.

## 4. How the agent uses this

| Agent job | Uses |
|---|---|
| Module with no scripts (bootstrap + build) | The module doc's **Business rules** = what is correct; writes test files |
| `test <module>` / explore | Runs the tests; judges new edge cases against the Business rules; drafts new test files on a branch |
| Triage | The failed test's docstrings + the module's Business rules decide bug vs not |

## 5. TCMS side (Phase 3)

`python -m sgauto tcms-sync` asks pytest for every test (id, name, docstrings, markers, file) and
sends the list to TCMS. A run started in TCMS for a case id runs the test with that `tcms` id; the
case gets `passed` / `healed` / `failed` / `broken` / `known_bug` / `skipped`
(`03-agent/modes-and-reports.md` §5). Cases with no script are created and kept in TCMS as manual.
