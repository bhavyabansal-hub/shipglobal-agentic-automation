# Work log: where each area stands

> One row per area and per module. **Update the row in the same change as the code** (CLAUDE.md,
> "After any change"). Details of a change: `src/sgauto/core/CHANGELOG.md` (core),
> `decisions.md` (why), the session log in `project-history.md` (what was discussed).

Current phase: **Phase 1 built (core 0.9.0); Phase 2 next** (first real staging logins).
Last full check: 2026-12-21, all unit tests, ruff, format, mypy, import rules clean.

## Engine (`src/sgauto/core`)

| Area | State | Last change | Next | Open |
|---|---|---|---|---|
| Config (`core/config`) | Built | 2026-12-21 (after `/code-review`): DB schema only from root.yaml (D-62); DB port 1-65535; secret settings equal to framework names refused; customer emails never printed in errors; `noise_watch` added, dead `toast` timeout removed | — | All 6 test passwords are 6 digits (owner keeps them, 2026-12-21): redaction blanks those digits anywhere (order ids, amounts). Admin accounts on the company domain: owner confirmed 2026-12-21 they are test accounts (all accounts are). `server_timezone` unused (hourly cron waits off by 30 min); `Actor.role` / `permissions` read by nothing yet |
| Guards (`core/guards`) | Built | 2026-12-18: exact staging hosts only (D-56) | — | DB host is an IP: not checked against `staging_domain` (D-62) |
| DB (`core/db`) | Built, read-only | 2026-12-20: staging certificate not checked (D-60) | First DB models with the first module | DB user has ALL PRIVILEGES: owner to get a SELECT-only user |
| Browser + sessions (`core/browser`) | Built | 2026-12-21: login waits for one clear sign (D-64, `is_logged_out` required); `close_sessions()` at pytest end | Real login flows (Phase 2) | Admin login is OTP ("Send Verification Code"): how to get the code? |
| Actors (`core/actors`, `ui/actors`) | Base built; factory not yet | 2026-12-19: primary + secondary per panel | Actor factory + fixtures (Phase 2) | `vendor_primary` is no longer a leased pool: parallel vendor tests would share one login |
| Observer (`core/observe`) | Built | 2026-12-21: `stays_on_staging()` (leaving staging on the last click = exit 3); `BrowserEventKind` enum | — | Mid-test logout not detected in the UI |
| Locators (`core/locators`) | Built | 2026-12-21: checks and counts never pass on a fallback alone (D-63); scope flag | Check fingerprints on real pages | H5 captures on every find, also failing runs (must be passed-only before memory, Phase 5) |
| Steps + checks (`core/steps`) | Built | 2026-12-21: fallback rule (D-63) | — | — |
| Actions (`core/actions`) | Built | 2026-12-21: `verified.press` (a key is never sent twice); click-proof watch from config | Register the real loader / spinner once seen | `set_date` reads the field type first: a missing field skips the help desk |
| Widgets (`core/widgets`) | Built, unproven on staging | 2026-12-21: Escape is a verified action; verdict enums | Check `find_row`, toast, carousel, `set_date` on real pages | Heavy for UI not seen yet: review once real pages are seen |
| Help desk (`core/assist`) | Built (no agent yet) | 2026-12-21: limit from agent.yaml (D-61); evidence never hides the error | — | `assert_owned` never called yet (with the first approve / delete flow) |
| Events (`core/events`) | Built | 2026-12-21: every free text redacted by the bus (never ids or enums); typed status / level / exit code | — | `TroubleResolved.resolution` is a plain string (its enum lives in assist) |
| Run state, waits (`core/state`, `core/wait`) | Built | 2026-12-16 | — | — |
| Reporting + bug register (`core/reporting`) | Built, not wired | 2026-12-18: D-58, D-59 | Wire into pytest (Phase 2) | — |
| HTTP client (`core/http`) | Built | 2026-12-18: strict status (`expect=`) | API phase (8) | API path check knows only `/api/v1/...`: confirm before Phase 8 |
| Visual (`core/visual`) | Built | 2026-12-17 | Baselines in Docker | — |
| Cache, logging (`core/cache`, `core/logging`) | Empty placeholders | — | When needed | — |

## Around the engine

| Area | State | Last change | Next | Open |
|---|---|---|---|---|
| CLI + doctor (`cli.py`, `orchestrator/stages/preflight.py`) | `doctor`, `bugs`, `new-module` built; `run`, `runner` say "not built yet" | 2026-12-21: doctor lists allowed hosts, says when the DB certificate is not checked | `run` (Phase 2) | — |
| Runner + TCMS | Not built | — | Phase 3 | TCMS API / owner |
| Agent (`src/sgauto/agent`) | Not built (hooks ready in core) | — | Phase 5a | Anthropic key; memory schema |
| Jenkins / Docker / SonarQube | Files only | 2026-12-14 | Phase 4 | Jenkins agent with Docker |

## Modules

| Module | State | Last change | Next | Open |
|---|---|---|---|---|
| Authentication (first, D-55) | Not started (no module file yet) | 2026-12-21: real login pages looked at (no login): vendor + franchise = email + password at `/auth/login`; admin = email or phone + verification code | `new-module authentication`, then admin / vendor / franchise login tests | Admin OTP; second franchise customer emails empty |
| Services | Config file only | 2026-12-16 | After Authentication | How Services work (recording) |
