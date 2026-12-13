# Setup (laptop)

> Status: Draft

## Requirements
- Python 3.12 (Windows: per-user install, on PATH)
- Git, Google Chrome (or run `python -m playwright install chromium`)
- Access to staging hosts and the `qa_1` DB (SELECT-only user)
- Docker (optional locally, required on Jenkins agents)

## Steps (Windows PowerShell)
```powershell
git clone <github url> shipglobal-agentic-automation
cd shipglobal-agentic-automation
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.lock
.\.venv\Scripts\python -m pip install --no-deps -e .
.\.venv\Scripts\python -m pre_commit install
Copy-Item .env.example .env      # then fill it in YOURSELF; never paste values in chat or commits
.\.venv\Scripts\python -m sgauto doctor      # Phase 0b: checks keys (names only), hosts, DB, browser
```

Always call tools through Python (`.\.venv\Scripts\python -m ruff ...`): see "Windows Smart App
Control" below.

## Quality checks (same as Jenkins)
```powershell
.\.venv\Scripts\python -m ruff check .
.\.venv\Scripts\python -m ruff format --check .
.\.venv\Scripts\python -m mypy
.\.venv\Scripts\lint-imports
.\.venv\Scripts\python -m pytest tests/unit
```

## Troubleshooting
| Problem | Check |
|---|---|
| `DLL load failed ... An Application Control policy has blocked this file` (mypy, import-linter) or "Permission denied" on `.venv\Scripts\*.exe` | **Windows Smart App Control** blocks unsigned native add-ons. Ruff, pytest and Playwright work; mypy and import-linter then only run in Jenkins/Docker. Fix: run checks in Docker/WSL, or ask IT. Turning Smart App Control off can't be undone without reinstalling Windows, so don't do it casually |
| Lock file installs fail on Linux | Windows-only packages in `requirements.lock` must keep `; sys_platform == "win32"` markers (re-add after `pip-compile`) |
| `SafetyViolationError` | URL host not in `ALLOWED_HOSTS` |
| DB preflight fails | DB user must be read-only; VPN / network access |
| Login fails | Credentials in `.env`; delete `.auth/` to force a fresh login |
| `venv` or `.env` vanished | Cloud sync (OneDrive) can remove ignored folders; keep a copy of `.env` outside the repo |
