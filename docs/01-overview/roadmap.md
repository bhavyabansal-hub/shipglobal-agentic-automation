# Roadmap

> Status: Approved plan · updated 2026-12-15 (architecture v5 final) · Each phase ends with
> something that runs on the laptop, and in Jenkins once Jenkins exists.
> Rule: architecture first, automation after. Don't build ahead of the current phase.

| Phase | Name | Delivers | Needs from the owner |
|---|---|---|---|
| **0a** | Architecture skeleton ✅ | Repo, layers, contracts, Docker, Jenkinsfiles, SonarQube config, docs | — |
| **0b** | Final architecture ✅ (2026-12-15) | Architecture v5: agent design in full (`03-agent/`), core hooks (`02-architecture/agent-hooks.md`), skeleton packages | — |
| **1** | Core v0 (agent-ready) ✅ built 2026-12-17 (core 0.6.0; review of chunk 6 pending) | Config + env (one settings file per module, D-50), guards, errors, constants, events, state + checkpoints, waits, read-only DB, HTTP client, browser sessions per actor + observer, smart locators + fingerprint capture, `@step` with checks, skill registry, help desk (`Assist`), verified actions, widgets, visual compare, reporting; `doctor`, `new-module`; unit tests for all | Nothing |
| **2** | First proof | Smoke: admin, vendor and franchise logged in together; vendor login + one order flow; headed on the laptop, headless in Docker; `run` command | Test accounts, read-only DB user, staging URLs |
| **3** | TCMS live runner | Click Run in TCMS → Chrome opens on the tester's screen → live steps + results per case; `tcms-sync` sends the repo's test cases to TCMS | TCMS jobs/results API (or its owner) |
| **4** | Suites + Jenkins | smoke / sanity / regression / nightly profiles, post-deploy and nightly jobs, sharding, SonarQube gate | Jenkins agent with Docker, SonarQube URL + token, deploy job that can trigger ours |
| **5a** | **Agent: pilot** | Coordinator, pilot (help desk), memory, L1 healer + recovery, judge, guard, tools, L2 brain, L3 in the terminal → **first end-to-end heal → core v1 locked** | Anthropic API key (in `.env` / Jenkins only); agent memory DB (or SQLite at first) |
| **5b** | **Agent: after the run** | Triage, fixer (locator patches after 3 green runs), reports, golden set + `agent eval`, browser panel, TCMS questions | — |
| **6** | Module builder + modules + load | `test <module>` command with explore (D-47), bootstrap + builder modes (`03-agent/module-builder.md`); Services module built by the agent and approved; vendor and franchise modules; UI cooks | Business rules for each module in `docs/04-modules/<m>.md` (D-51) |
| **7** | Agent extras | Visual, read (page maps), review | — |
| **8** | API (fresh, D-57) | `api/endpoints` + clients for admin, vendor, franchise; API cooks; then API tests per face | API scope |
| **9** | Load (D-57) | Locust users per face (admin, vendor, franchise) + mixed traffic, using the API clients; a few real browsers timing pages | Load windows agreed with the team |

Jenkins can be connected in any phase as soon as a Jenkins agent with Docker exists; the files are
ready (D-27).

Commands not built yet answer with their phase: `python -m sgauto run` → "not built yet (Phase 2)".
