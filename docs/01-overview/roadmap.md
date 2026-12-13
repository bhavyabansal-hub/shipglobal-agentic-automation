# Roadmap

> Status: Approved plan · 2026-12-14 · Each phase ends with something that runs (laptop **and** Jenkins).
> Rule: architecture first, automation after. Nothing is automated before Phase 0 is approved.

| Phase | Name | Delivers | Needs from the owner |
|---|---|---|---|
| **0a** | Architecture skeleton ✅ | Repo, layers, contracts, Docker, Jenkinsfiles, SonarQube config, docs | Approval |
| **0b** | Foundation checks | `doctor` command, preflight, `.env` loading, first Jenkins PR build, SonarQube project | Jenkins agent with Docker, SonarQube URL + token |
| **1** | Core (agent-ready) | Config, guards, sessions per actor, smart locators + fingerprints, `@step`, verified actions, widgets, read-only DB, events, reporting, `new-module` | Nothing |
| **2** | First proof | Smoke: admin + vendor logged in together; vendor login + one order flow; headed on the laptop and headless in Jenkins; `run` command | Test accounts, read-only DB user, staging URLs |
| **3** | TCMS live runner | Click Run in TCMS → Chrome opens on the tester's screen → live steps + results per case; `tcms-sync` | TCMS jobs/results API (or its owner) |
| **4** | Suites + Jenkins | smoke / sanity / regression / nightly profiles, post-deploy and nightly jobs, sharding | Deploy job that can trigger ours |
| **5** | **Agent: self-healing** | L1 memory heal → L2 Claude → L3 ask the human (terminal / TCMS) → learned paths, permanent fixes after 3 green runs | Anthropic API key (in `.env` / Jenkins only) |
| **6** | Modules + load | Services module, vendor modules, UI cooks, Locust load profiles | How services work |
| **7** | Agent extras | Explorer, scoring, visual checks, locator health check | — |
| **8** | API (fresh) | `api/` client, API cooks, then API tests | API scope |

Commands not built yet answer with their phase: `python -m sgauto run` → "not built yet (Phase 2)".
