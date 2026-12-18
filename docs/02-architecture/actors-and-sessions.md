# Actors and sessions

> Status: Final (v5)

## 1. Actors

| Actor | Panel | Used for | Account |
|---|---|---|---|
| `admin` | Admin | Creating / configuring things | `ADMIN_USER` / `ADMIN_PASSWORD` |
| `approver` | Admin | Approving / rejecting (cannot approve own work) | `APPROVER_USER` / `APPROVER_PASSWORD` |
| `vendor` | Vendor | Seeing / using what admin set up | Leased from the `VENDOR_USERS` pool |

Roles and their settings: `config/actors.yaml`; an actor's `panel` must be one of the panels in
`config/root.yaml` (D-54). Secrets: `.env` only.

## 2. Isolation

- Every actor gets **its own browser context** (own cookies and storage). No logging out to
  switch users.
- One test can use several actors at once: `def test_x(admin, approver, vendor)`.
- Logins are cached as Playwright storage state (`.auth/`, git-ignored) and reused until they expire.

## 2a. How it is built (core 0.4.0, `core/browser`, `core/actors`)

- `sessions()` = the worker's `SessionManager` (one per process, closed at exit). One browser per
  worker; `open(actor, login=, is_logged_in=)` gives an `ActorSession` (context, page, account,
  observer, navigator); `BaseActor` wraps it.
- **Login is given by the ui layer** (`login(page, account)`, `is_logged_in(page)`), so the core
  knows no ShipGlobal screens. Saved login: `.auth/<env>/<account key>.json` (no personal data in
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
  **separate slices** of `VENDOR_USERS` (shard *i* of *n* takes every *n*-th account, `SG_SHARD=i/n`),
  so two machines never lease the same vendor (D-42).

## 5. Ownership

- Everything a run creates is recorded in `state/run-<id>/<worker>-<process>.json` (`core.state`); every
  worker of the run can see it.
- Approve / go-live / delete-type actions are allowed only on items the run owns.
