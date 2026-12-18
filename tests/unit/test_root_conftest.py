"""The root conftest: every pytest process (each xdist worker too) closes its DB connections
when its session ends (owner's checklist 3: one connection set per process, always closed)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

ROOT_CONFTEST = Path(__file__).resolve().parents[1] / "conftest.py"


def _root_conftest() -> ModuleType:
    spec = importlib.util.spec_from_file_location("sg_root_conftest_under_test", ROOT_CONFTEST)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("exit_status", [pytest.ExitCode.OK, pytest.ExitCode.TESTS_FAILED])
def test_each_pytest_process_closes_its_database_at_session_end(
    exit_status: pytest.ExitCode, monkeypatch: pytest.MonkeyPatch
) -> None:
    conftest = _root_conftest()
    closed: list[bool] = []
    monkeypatch.setattr(conftest, "close_database", lambda: closed.append(True))
    conftest.pytest_sessionfinish(object(), exit_status)  # a failed run closes too
    assert closed == [True]
