# Everyday commands

> Status: Draft · Commands answer "not built yet (Phase N)" until their phase is done.

| I want to… | Command |
|---|---|
| Run smoke | `python -m sgauto run --suite smoke` |
| Run sanity for all modules | `python -m sgauto run --suite sanity` |
| Run sanity for services only | `python -m sgauto run --suite sanity --module services` |
| Run on another browser | `python -m sgauto run --suite regression --browser msedge` |
| Watch it live | add `--headed` |
| Run TCMS cases | `python -m sgauto run --cases TC-101,TC-102 --headed` |
| Start the TCMS live runner | `python -m sgauto runner` |
| Prepare data via UI / API | add `--setup ui` or `--setup api` |
| Run one test file quickly | `python -m pytest tests/ui/vendor/orders/test_x.py --headed` |
| Open a failure trace | `python -m playwright show-trace artifacts/<run-id>/traces/<test>.zip` |
| Run with the agent | `python -m sgauto run --suite sanity --agent` |
| Agent explore a page | `python -m sgauto agent explore --module services --page <page>` |
| Load test | `python -m sgauto load --profile light` |
| Check setup | `python -m sgauto doctor` |
| Create a module | `python -m sgauto new-module <name>` |
| Sync automated cases to TCMS | `python -m sgauto tcms-sync` |
| Quality checks | `python -m ruff check .` · `python -m mypy` · `lint-imports` · `python -m pytest tests/unit` |
