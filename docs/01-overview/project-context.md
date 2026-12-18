# Project context (handoff from planning chat, Dec 2026)

> **Update 2026-12-14:** stack is now Python + Playwright (D-19); the "Architecture plan" and
> "Build phases" below are historical. Current plan: `roadmap.md`, `02-architecture/ARCHITECTURE.md`.
>
> **Scope change (2026-12-11):** the user decided to build the **Services** module first.
> Marketing is out of scope for now (kept below only as background for a later module).
> Structure: `docs/02-architecture/ARCHITECTURE.md` · agent rules: `docs/03-agent/AGENT.md` ·
> decisions: `docs/01-overview/decisions.md`. The "Architecture plan" and "Build phases" below are
> the original plan; where they differ (e.g. `helpers/` → `core/`), the architecture doc wins.

## Goal
Build a reliable UI automation framework for ShipGlobal staging:
1. First suite: **Marketing campaigns** (feature already QA-tested manually — best known flow).
2. Main suite: **Operations — new services going live** (details to be supplied by the user).
3. On top: an **AI agent layer** that runs scripts, self-heals locators, explores new cases,
   takes screenshots, checks UI issues, and reviews code against standards.

## Environments (staging)
- Admin: https://avinash2.a.stg.shipgl.in  (Modules > Broadcasts > Marketing)
- Vendor panel: https://avinash2.v.stg.shipgl.in
- Mail catcher (emtrap): https://emtrap.shipgl.in/dashboard/mail
- DB: MySQL, database `qa_1` (host/user/password in `.env` — ask for a SELECT-only DB user)
- Cron runs every 5 minutes (:00, :05, :10 …). Tests schedule sends at the next slot.

## Roles / sessions
- `admin` — creates campaigns and audiences.
- `approver` — a different admin account; creator cannot approve own campaign.
- `vendor:<id>` — vendor panel logins (test vendors e.g. 59996, 60495, 61743). Password in `.env`.

## Marketing campaign flow
Wizard: Goal → Audience → Channels → Message → Schedule → Safety → Send for approval.
- Audience: Rolling / One-time, accounts, combined conditions, exclude, manual vendor IDs.
  Each run needs a new audience name and unique key.
- Channels: Email + Panel banner (WhatsApp unticked in tests).
- Message: email/banner content, button links (must be staging links).
- Schedule: always Custom dates; send time; email times; days between sends; banner views/gap.
- Safety: skip vendors messaged in last N days; count results for N days.
- Approval: approver approves (or rejects with reason).
- Campaign view: Overview, Reach, Delivery table, Banner metrics (seen/views/clicks/dismissed),
  History, Results (Orders, Revenue, Order mix). Actions: Pause (with confirm), End, Cancel.

### Business rules (confirmed by user)
- **One-time:** audience is fixed at approval. A vendor that matches later must NOT get the mail/banner.
- **Rolling:** new matching vendors are added on each cron run and get the messages.
- Goal reached (e.g. first order placed) → vendor should stop seeing the banner (`goal_status`).
- Vendor communication preferences must be respected.

## DB tables (qa_1) — SELECT only
- `campaign` (campaign_status: draft, pending_approval, approved, running…; audience_mode one_time|rolling;
  cta_url, start/end_date, send_time, locked_count, approved_by/at, rejected_reason…)
- `campaign_recipient` (recipient_group target|excluded, exclude_reason, entered_at, send_count,
  banner_impressions/clicks/dismissed_at, goal_status: 0 counted, 2 already reached goal)
- `campaign_delivery` (channel, send_round, delivery_status, skip_reason, sent_at, delivered_at, read_at)
- `campaign_channel`, `campaign_approval_log`, `audience_segment`, `audience_condition`,
  `vendor_communication_preference`, `vendor`

## Bugs open at the last staging re-test (old repo; now: tests fail, bug register, D-58)
Still open:
- BE-1: banner keeps showing after vendor reaches goal (first order); goal_status stays 0.
- NEW: Rolling campaign sent to vendors with goal_status=2 (already reached goal).
- NEW: campaign.cta_url stored as production app.shipglobal.in even when staging links set.
- NEW: banner first_seen recorded before email sent.
- BE-2: delivered_at set only on open (UI shows "–"); confirm if intended.
- BE-3: One-time sent 2 emails — pending decision.
- FE-1: Escape closes "New combined condition" and loses data.
- FE-2: unknown `{{variable}}` accepted in message.
- FE-5: list shows "No end" wrongly. FE-6: "locked" label shown on Rolling.
- FE-10: email header spans not clickable. FE-12: "1 days". FE-13: shows "−31".
- FE-16: default link is production app.shipglobal.in. FB-3: any external domain accepted as link.
Fixed (keep as regression tests): FE-7, FE-8, FE-9, FE-14, FE-15, FB-1, FB-2, FB-4.

## Architecture plan
- Playwright projects: chrome, edge, firefox, webkit; `fullyParallel`, workers 4.
- `helpers/sessions.ts` — isolated, saved logins per role.
- `helpers/smartLocator.ts` — multi-strategy locator with scope, checks, drift log.
- `helpers/db.ts` — read-only MySQL helper (rejects non-SELECT).
- `helpers/cron.ts` — next 5-min slot, wait until slot + buffer.
- `helpers/mail.ts` — read emtrap.
- Agent layer (later): Playwright MCP (isolated), runner, healer (fix verified 3 runs, opens PR),
  explorer, visual checker, reviewer, reporter with 🟢🟡🔴 confidence.

## Build phases
1. Scaffold: config, sessions, smartLocator, db, cron, mail helpers, lint/TS.
2. Marketing suite incl. auto-approval, One-time vs Rolling, banner metrics, tests for the open bugs.
3. Operations / new-service suite (waiting for service info + code standards from user).
4. Agent layer + Playwright MCP.
5. Nightly run, locator health check, HTML report.

## Waiting on user
- Operations service info (how services work, pages, expected results).
- Team code standards.
- Approver account, SELECT-only DB user, vendor test accounts (all into `.env`).
