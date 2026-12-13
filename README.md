# ShipGlobal Agentic Automation

Self-healing UI automation for the ShipGlobal **admin and vendor panels** (staging), with an AI
agent on top that heals broken locators, recovers, asks the tester when stuck and never hides a real
bug. Python + Playwright + pytest. API automation is added later in the same repo.

> **Status: Phase 0a: architecture skeleton.** No test automation yet. See `docs/01-overview/roadmap.md`.

## Start here
- `docs/README.md`: docs index and reading order
- `docs/02-architecture/ARCHITECTURE.md`: layers, structure, rules
- `docs/06-operations/setup.md`: install and run

## Quick start (Windows)
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.lock
.\.venv\Scripts\python -m pip install --no-deps -e .
.\.venv\Scripts\python -m pytest tests/unit     # architecture self-checks
.\.venv\Scripts\python -m sgauto --help         # the one command (Jenkins, TCMS runner, laptop)
```

## Layout
```
src/sgauto/   core 🔒 · domain · ui (pages, flows, actors) · api (later) · provisioners ·
              generators · integrations/tcms · orchestrator · agent 🧠 · runner · cli
tests/        unit · smoke · ui/{admin,vendor,workflows,visual} · api (later)
config/       YAML only (environments, actors, suites, setup, agent, load)
docs/         the reference for everything
```
