# Known bugs

> Status: Draft · One section per module. IDs also live in `src/sgauto/domain/constants/<module>/known_bugs.py`.

## How tests handle known bugs
- The test is marked `@pytest.mark.known_bug("<id>")`; the framework turns it into a **strict
  xfail**: it must fail, and when the bug is fixed it passes "unexpectedly" and the run tells us.
- Then we remove the marker and move the bug to "Fixed"; the test stays as a regression test.
- The `known_bugs` suite runs only these tests. The agent never "heals" a known bug.
- Each id in `known_bugs.py` also has a **failure signature** (step name, error kind, text pattern)
  so the agent's judge recognises it (`03-agent/healing-and-recovery.md` §5), and an optional list
  of **dangerous interactions** the agent must avoid (e.g. Escape in a dialog that loses data).

## services
| ID | Bug | Test | Status |
|---|---|---|---|
| — | None recorded yet | | |

## marketing (parked)
Open bugs from the last marketing re-test are listed in `01-overview/project-context.md`.
