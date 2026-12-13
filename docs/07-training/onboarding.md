# Onboarding (learning path)

> Status: Draft · For new team members (and a refresher for Claude Code sessions).

## Day 1: understand
1. `docs/README.md`, then `01-overview/goals-and-discussion-summary.md`, `vision.md`, `roadmap.md`, `decisions.md`.
2. `02-architecture/ARCHITECTURE.md` sections 1–4: layers and file structure.
3. `05-testing/coding-standards.md`.

## Day 2: run
1. `06-operations/setup.md`: set up, run the quality checks and `python -m sgauto doctor`.
2. Run `smoke`, then `sanity` for one module headed; open the report and a trace.
3. Follow one test through the layers: test → actor → flow → page → locators → core.

## Day 3: change
1. `add-a-page.md`: add a page object for a small page.
2. `add-a-test.md`: write one `sanity` test using it.
3. Open a PR; docs updated in the same PR.

## Golden rules
- Staging only. DB read-only. No secrets anywhere.
- Don't touch `core`. Don't import another module's files.
- Locators only in `*_locators.py`; SQL only in models; no sleeps.
- Every action verified; every test marked; every check able to fail.
