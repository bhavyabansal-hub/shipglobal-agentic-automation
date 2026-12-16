# Actors and sessions

> Status: Final (v5)

## 1. Actors

| Actor | Panel | Used for | Account |
|---|---|---|---|
| `admin` | Admin | Creating / configuring things | `ADMIN_USER` / `ADMIN_PASSWORD` |
| `approver` | Admin | Approving / rejecting (cannot approve own work) | `APPROVER_USER` / `APPROVER_PASSWORD` |
| `vendor` | Vendor | Seeing / using what admin set up | Leased from the `VENDOR_USERS` pool |

Roles and their settings: `config/actors.yaml`. Secrets: `.env` only.

## 2. Isolation

- Every actor gets **its own browser context** (own cookies and storage). No logging out to
  switch users.
- One test can use several actors at once: `def test_x(admin, approver, vendor)`.
- Logins are cached as Playwright storage state (`.auth/`, git-ignored) and reused until they expire.

## 3. Module flows on actors

Each module adds a group to the actors: `admin.services.*`, `vendor.services.*`. Later modules
add their own (`admin.<module>.*`). The actor classes stay small.

## 4. Account pool (parallel safety)

- Vendor accounts are **leased**: a test takes one, uses it, gives it back.
- Lock files make this safe across parallel pytest-xdist workers.
- If no account is free, the test waits (bounded), then fails with a clear message.
- More vendor accounts = more parallel combined tests.
- Lock files only work on one machine. Jenkins shards on different machines therefore get
  **separate slices** of `VENDOR_USERS` (shard *i* of *n* takes every *n*-th account), so two
  machines never lease the same vendor (D-42).

## 5. Ownership

- Everything a run creates is recorded in `state/run-<id>.json` (`core.state`).
- Approve / go-live / delete-type actions are allowed only on items the run owns.
