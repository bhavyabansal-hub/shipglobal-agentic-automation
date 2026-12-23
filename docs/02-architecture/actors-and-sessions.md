# Actors and sessions

> Status: Final (v5)

## 1. Actors

| Actor | Panel | Used for | Account |
|---|---|---|---|
| `admin_primary` | Admin | Creating things and raising requests (maker) | one account in `root.yaml` |
| `admin_secondary` | Admin | Approving / rejecting (checker: cannot approve own work, `must_differ_from: admin_primary`) | one account in `root.yaml` |
| `vendor_primary` | Vendor | Seeing / using what admin set up | one account (several with `lease: true`) |
| `vendor_secondary` | Vendor | A second vendor: one vendor must never see another's data | one account, `must_differ_from: vendor_primary` |
| `franchise_primary` | Franchise | The franchise owner: onboards their customers, does their KYC, places orders for them (customers are data, not actors, D-57) | one account in `root.yaml` |
| `franchise_secondary` | Franchise | A second franchise owner (data kept apart) | one account, `must_differ_from: franchise_primary` |

**Franchise customers** never log in: the franchise owner does their KYC and places orders for
them. They are records under their owner (`customers:` of the franchise actor, a primary and a
secondary each; orders need one). Each customer sits under one owner only and is never a login
account; their emails are redacted like accounts. Tests that only use a customer (orders) use
these fixed ones; a test that changes a customer (KYC, edit) creates its own through the UI/API,
so the shared ones never change (owner, 2026-12-19).

Roles exist on the **admin** panel only (superadmin, admin, manager, user groups); vendor and
franchise accounts have none (owner, 2026-12-19). Raising and approving need two admin accounts
only. **Access management** (later) adds one admin actor per role / user group, each with its
OWN login: one shared login would make every "this group cannot do X" test check the same
account.

Actors and their staging test accounts: `actors:` in `config/root.yaml` (D-56: test data, still redacted in
logs, reports and prompts). An actor's `panel` must be one of the panels in `config/root.yaml`
(D-54). One account, or several with `lease: true`; never the same account twice in a pool;
`must_differ_from` refuses a shared account (maker / checker). An account not filled in yet fails
when the actor logs in, never at start-up. The login page is not in config: the module's login
code passes its route (`login_path=`, from `domain/routes`).

## 2. Isolation

- Every actor gets **its own browser context** (own cookies and storage). No logging out to
  switch users.
- One test can use several actors at once: `def test_x(admin_primary, admin_secondary, vendor_primary)`.
- Logins are cached as Playwright storage state (`.auth/`, git-ignored) and reused until they expire.

## 2a. How it is built (core 0.4.0, `core/browser`, `core/actors`)

- `sessions()` = the worker's `SessionManager` (one per process, closed at exit). One browser per
  worker; `open(actor, login=, is_logged_in=, is_logged_out=, login_path=)` gives an `ActorSession` (context, page, account,
  observer, navigator); `BaseActor` wraps it.
- **Login is given by the ui layer** (`login(page, account)`, `is_logged_in(page)`,
  `is_logged_out(page)` = its login form is shown), so the core knows no ShipGlobal screens.
  The panels draw after the page loads (seen on staging: `/` moves to `/auth/login` ~250 ms
  later), so the core **waits for one clear sign** (up to the navigation timeout), never a
  one-time look (D-64): logged in → reuse; login page → log in, wait for the user to show,
  save, back to the start page and wait again; neither sign → a clear `WaitTimeoutError`. Saved login: `.auth/<env>/<account key>.json` (no personal data in
  the name), reused while younger than `session.auth_max_age_h`; a failed login raises
  `SessionExpiredError`.
- **Modes** (`BROWSER_MODE`): `fresh` (default; clean contexts, saved logins), `persistent` (a
  browser profile per account in `.browser-profiles/`), `attach` (connect to a Chrome on THIS
  machine started with `--remote-debugging-port`, `CDP_URL`; never closed by us).
- Browser: `chromium` uses installed Google Chrome (`session.chromium_channel`) and falls back to
  Playwright's Chromium; `msedge`, `firefox`, `webkit` as configured.
- **Host guard twice:** the navigator checks the host before and after every `goto`; the observer
  watches every main-frame navigation (e.g. a link click) and the next step stops with
  `SafetyViolationError` if any tab left staging.

## 3. Module flows on actors

Each module adds a group to the actors: `admin.services.*`, `vendor.services.*`. Later modules
add their own (`admin.<module>.*`). The actor classes stay small.

## 4. Account pool (parallel safety)

- Vendor accounts are **leased**: a test takes one, uses it, gives it back.
- Lock files make this safe across parallel pytest-xdist workers.
- If no account is free, the test waits (`session.lease_wait_s`), then fails with a clear message.
- A lease is an **OS lock** on `.locks/<actor>/<key>.lock`, held while the test uses the account.
  The OS releases it when the process ends, even after a crash, so there are no stale locks.
- More vendor accounts = more parallel combined tests.
- Lock files only work on one machine. Jenkins shards on different machines therefore get
  **separate slices** of the vendor pool (shard *i* of *n* takes every *n*-th account, `SG_SHARD=i/n`),
  so two machines never lease the same vendor (D-42).

## 5. Ownership

- Everything a run creates is recorded in `state/run-<id>/<worker>-<process>.json` (`core.state`); every
  worker of the run can see it.
- Approve / go-live / delete-type actions are allowed only on items the run owns.
