# Setup (laptop)

> Status: Draft

## Requirements
- Python 3.12 (Windows: per-user install, on PATH; macOS: `brew install python@3.12` or python.org)
- Works on **Windows, macOS and Linux** (Jenkins runs Linux in Docker, so every build also proves
  Linux). Only the commands below differ.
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
Copy-Item .env.example .env      # DB credentials only (D-56); fill in YOURSELF, never paste in chat
.\.venv\Scripts\python -m sgauto doctor      # checks keys (names only), panel hosts, DB read-only, browser
```

## Steps (macOS / Linux terminal)
```bash
git clone <github url> shipglobal-agentic-automation
cd shipglobal-agentic-automation
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock     # Windows-only packages are skipped automatically
.venv/bin/python -m pip install --no-deps -e .
.venv/bin/python -m pre_commit install
cp .env.example .env              # then fill it in YOURSELF
.venv/bin/python -m playwright install chromium webkit   # or use installed Google Chrome
.venv/bin/python -m sgauto doctor
```

| Windows | macOS / Linux |
|---|---|
| `.\.venv\Scripts\python -m ...` | `.venv/bin/python -m ...` |
| `Copy-Item .env.example .env` | `cp .env.example .env` |
| import-linter 2.x blocked by Smart App Control (use `scripts/lint_imports_laptop.py`) | mypy / import-linter run normally |
| WebKit = Safari-like engine | WebKit on macOS = closest to real Safari |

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
| `DLL load failed ... An Application Control policy has blocked this file` (mypy, import-linter) or "Permission denied" on `.venv\Scripts\*.exe` | **Windows Smart App Control** blocks unsigned native add-ons. Ruff, pytest, Playwright and mypy (`python -m mypy`, uncompiled) work. For import-linter use the stand-in: `python -m venv .venv-lint`, `.venv-lint\Scripts\python -m pip install "grimp<3" "import-linter<1.12"`, then `.venv-lint\Scripts\python scripts\lint_imports_laptop.py` (same contracts). Fix: run checks in Docker/WSL, or ask IT. Turning Smart App Control off can't be undone without reinstalling Windows, so don't do it casually |
| Lock file installs fail on Linux | Windows-only packages in `requirements.lock` must keep `; sys_platform == "win32"` markers (re-add after `pip-compile`) |
| `SafetyViolationError` | URL host not an allowed host (`root.yaml`, under `staging_domain`) |
| DB preflight fails | DB user must be read-only; VPN / network access |
| Login fails | Test account in `config/root.yaml` `actors`; delete `.auth/` to force a fresh login |
| `venv` or `.env` vanished | Cloud sync (OneDrive) can remove ignored folders; keep a copy of `.env` outside the repo |
