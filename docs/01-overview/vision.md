# Vision — AI-Driven UI Automation Agent

## 1. Our aim
Build a UI automation system that tests like a skilled human tester, not like a fragile script.

Normal automation scripts break when a button moves, a label changes, a popup appears or a page
loads slowly. Then someone has to fix the locator by hand, and nothing gets tested in the meantime.

We want a **brain on top of our scripts**: an AI agent that can see the browser, understand the
page, recover when something goes wrong, keep the test going, find new cases on its own, and keep
the code clean, the same way Claude in Chrome works in a browser, but built for our own test suite
and more reliable.

**Target:** 95–99% of test runs finish with a correct result without anyone fixing anything by hand.

## 2. The problems we are solving
| Problem today | What we want |
|---|---|
| A locator breaks → test fails → manual fix | The agent finds the element another way, continues, and proposes a permanent fix |
| Developers will not add `data-testid` | Smart locators that do not depend on developer support |
| Popups, loaders, carousels, date pickers, dropdowns break scripts | The agent handles every browser condition like a human would |
| Scripts test only what was written | The agent explores and suggests new edge cases |
| UI issues (overlaps, cut text, wrong layout) are missed | Screenshot-based visual checks |
| Code quality drifts as more people add tests | An automatic reviewer enforces our code standards |
| One browser, one login at a time | Many browsers and many user sessions in parallel |
| Fully depending on AI is risky | Scripts always run on their own; the agent is an extra layer, not a requirement |

## 3. What the agent must be able to do

### 3.1 See and understand the browser
- Take screenshots and **look** at the page (vision).
- Read the page structure (accessibility tree / DOM) to know what each element is.
- Read page text to find missing info, error messages, toasts and validation messages.
- Read console errors and network requests to explain *why* something failed.

### 3.2 Control the browser like a human
- Click, type, select, hover, drag, upload files.
- Scroll the page and scroll inside containers until an element is visible.
- Handle popups, confirm dialogs, "Leave site?" prompts, cookie banners, toasts.
- Handle loaders and slow pages by waiting for the real state, never with fixed sleeps.
- Handle tricky widgets: date pickers, searchable dropdowns, hidden selects, carousels, tabs,
  modals, infinite lists, tables with paging.
- Open new tabs/windows and switch between them.
- Run **many browsers at once** (Chrome, Edge, Firefox, Safari/WebKit), each user role in its
  own isolated session (admin, approver, several vendors) in the same test.

### 3.3 Never stop on a small problem (self-healing)
When a step fails, the agent:
1. Works out what went wrong (element moved? renamed? hidden? popup in the way? page slow?).
2. Tries other ways to find the element (label → role → placeholder → nearby text → css → vision).
3. Continues the test if it is confident.
4. Records what happened and how sure it is: 🟢 sure / 🟡 likely / 🔴 needs a human.
5. Proposes a permanent locator fix, verifies it passes **3 runs in a row**, and opens a PR for
   human review. It never merges on its own.
6. Separates **"the test broke"** from **"the app has a real bug"**. A real bug is reported, never
   "healed" away.

### 3.4 Strong locators (the foundation)
Locators are the most important part. If they are right, everything else works.
- Each element has a **fingerprint**: several ways to find it, scoped to its section of the page.
- Every match must be visible, enabled and **unique**.
- After every action, the agent checks it really worked (the value was set, the dialog opened).
- Fingerprints are generated automatically from the page structure.
- A nightly **locator health check** visits every page and warns before a locator breaks.
- Every time a fallback was needed, it is logged (drift report), so weak locators are fixed early.

### 3.5 Explore and find new cases
- Read a page and list everything that can be tested on it.
- Suggest edge cases: empty values, very long text, special characters, past/future dates,
  duplicates, double clicks, back button, refresh mid-flow, slow network.
- Write draft test scripts for the good ones; a human approves them before they join the suite.

### 3.6 Find UI issues
- Compare screenshots with approved baselines.
- Detect overlapping elements, cut-off text, broken images, misaligned layouts, wrong colours,
  elements outside the screen, and issues at different screen sizes.
- Attach the screenshot and a clear description to every finding.

### 3.7 Keep the code clean (reviewer)
- Every change is checked against our code standards (in `CLAUDE.md`).
- Lint, type-check and run the tests automatically before anything is marked done.
- Keep the folder structure, naming and page-object pattern consistent.
- Can handle large files and a growing codebase without breaking structure.

### 3.8 Verify results deeply
- Check the UI **and** the database (read-only `SELECT` queries) **and** emails, so a test
  proves the real result, not just what the screen shows.
- Complete multi-user flows end to end, e.g. one user creates, another approves, a third sees
  the result, all automatically.

### 3.9 Report clearly
- A simple report after every run: passed, failed, healed, real bugs found, new cases suggested.
- Each bug comes with steps, expected result, actual result and screenshots, ready to raise.

## 4. How it is built (layers)
```
 ┌───────────────────────────────────────────────────────────┐
 │ AI Agent layer (optional brain)                           │
 │  Runner · Healer · Explorer · Visual checker · Page reader │
 │  Reviewer · Reporter                                       │
 ├───────────────────────────────────────────────────────────┤
 │ Browser control: Playwright for Python                     │
 │  (screenshots, page structure, clicks, scroll, many        │
 │   browsers, isolated sessions)                             │
 ├───────────────────────────────────────────────────────────┤
 │ Test framework: Python + pytest + Playwright               │
 │  Tests · Page objects · Smart locators · Widget helpers    │
 │  Sessions · DB (read-only) · Mail · Waits                  │
 ├───────────────────────────────────────────────────────────┤
 │ Knowledge: CLAUDE.md · business rules · bug register ·     │
 │  code standards · locator registry                         │
 └───────────────────────────────────────────────────────────┘
```
- **Scripts run on their own** with `python -m sgauto run`: fast, cheap, no AI needed.
- **The agent runs on top** when we want healing, exploring, visual checks or reviews.
- Claude Code is the main working tool for building it; the agent itself uses our own guarded
  browser tools (D-10).

## 5. Safety rules (always)
- Staging only. The agent refuses to act on any other host.
- Database: read-only. No insert, update, delete or drop, ever. Ask a human first if needed.
- No passwords or keys in code, chat or logs; they live only in a local `.env` file.
- The agent never merges code or pushes to `main`; it opens PRs for human review.
- The agent reports real app bugs; it never hides them by "healing".

## 6. First use case
**Operations: testing new services before they go live.** The agent and scripts must cover whole
service changes end to end across the admin, vendor and franchise panels, in several browsers, with DB checks.
(Marketing is parked; the vendor panel, already well known, is used for the first proof.)

## 7. Roadmap
See `roadmap.md` (architecture → core → first proof → TCMS live runner → suites/Jenkins →
self-healing agent → modules + load → agent extras → fresh API).

## 8. How we measure success
- ≥ 95% of runs finish with a correct result without anyone fixing anything by hand.
- Healed locators fixed permanently within one PR cycle.
- Zero false "passes": a real bug must always fail the test.
- New edge cases suggested by the agent each sprint.
- A new service can be covered by automation before it goes live.

## 9. Still needed from the team
- How the Operations services work (pages, steps, expected results).
- Our code standards.
- Test accounts (approver, vendors) and a read-only DB user.
