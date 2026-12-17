"""Run state (H8): run id, unique names, ownership and checkpoints for resume."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path

import pytest

from sgauto.core.config import env
from sgauto.core.config.loader import init_settings
from sgauto.core.errors import ConfigError, SafetyViolationError
from sgauto.core.state import RunState, checkpoint, is_owned_by_run, load_run, run_id, run_state, unique_name
from sgauto.core.state import state as state_mod


def test_run_id_is_created_once_and_shared_with_workers() -> None:
    first = run_id()
    assert re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{4}", first)
    assert run_id() == first
    assert env.get("SG_RUN_ID") == first  # workers started later inherit it


def test_given_run_id_is_used_and_checked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SG_RUN_ID", "nightly-42")
    env.reset()
    assert run_id() == "nightly-42"
    monkeypatch.setenv("SG_RUN_ID", "../../etc")
    env.reset()
    with pytest.raises(ConfigError, match="run id may only hold"):
        run_id()


def test_a_worker_without_the_shared_run_id_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw1")
    env.reset()
    with pytest.raises(ConfigError, match="set by the main process"):
        run_id()


def test_load_run_refuses_a_path_like_run_id(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="run id may only hold"):
        load_run("../../config", tmp_path)


def test_unique_names_never_repeat_across_workers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SG_RUN_ID", "run-123")
    monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw3")
    env.reset()
    a, b = unique_name("Express Service!"), unique_name("Express Service!")
    assert re.fullmatch(r"auto-express-service-run-123-gw3-[0-9a-f]{4}-1", a)
    assert a != b


def test_unique_names_differ_after_a_restart_with_the_same_run_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SG_RUN_ID", "run-123")
    env.reset()
    first = unique_name("service")
    monkeypatch.setattr(state_mod, "_process", None)  # what a new process (--resume) looks like
    assert unique_name("service") != first


def test_ownership_only_for_what_this_run_created(tmp_path: Path) -> None:
    state = RunState(tmp_path, "run-001", "gw0")
    state.record_created("service", 41, name="auto-x", actor="admin", test_id="t1")
    assert state.is_owned("service", "41")  # ids compare as text
    assert not state.is_owned("service", 42)
    assert not state.is_owned("order", 41)
    with pytest.raises(SafetyViolationError, match="not created by run run-001"):
        state.assert_owned("service", 42)


def test_ownership_is_shared_between_workers_of_the_same_run(tmp_path: Path) -> None:
    RunState(tmp_path, "run-001", "gw0").record_created("order", 7)
    assert RunState(tmp_path, "run-001", "gw1").is_owned("order", 7)
    assert not RunState(tmp_path, "run-002", "gw1").is_owned("order", 7)  # other run


def test_checkpoints_keep_the_last_passed_step(tmp_path: Path) -> None:
    state = RunState(tmp_path, "run-001", "gw0")
    state.checkpoint("t1", "Create service", {"service_id": 41})
    state.checkpoint("t1", "Approve service", {"service_id": 41}, stopped=True)
    last = state.last_checkpoint("t1")
    assert last is not None
    assert (last.step, last.data, last.stopped) == ("Approve service", {"service_id": 41}, True)
    assert state.last_checkpoint("t2") is None


def test_checkpoint_data_must_be_plain_json(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="plain JSON"):
        RunState(tmp_path, "run-001", "gw0").checkpoint("t1", "step", {"page": object()})


def test_resume_reads_every_worker_file(tmp_path: Path) -> None:
    RunState(tmp_path, "run-001", "gw0").record_created("service", 1)
    gw1 = RunState(tmp_path, "run-001", "gw1")
    gw1.record_created("order", 2)
    gw1.checkpoint("t9", "Pay", {"order_id": 2}, stopped=True)
    snap = load_run("run-001", tmp_path)
    assert {(c.kind, c.id) for c in snap.created} == {("service", "1"), ("order", "2")}
    assert snap.checkpoints["t9"].step == "Pay"
    with pytest.raises(ConfigError, match="no saved state for run unknown-run"):
        load_run("unknown-run", tmp_path)


def test_two_processes_with_the_same_worker_name_never_overwrite_each_other(tmp_path: Path) -> None:
    parent, child = RunState(tmp_path, "run-001", "gw0"), RunState(tmp_path, "run-001", "gw0")
    parent.record_created("order", 1)
    child.record_created("order", 2)
    parent.record_created("order", 3)
    assert {c.id for c in load_run("run-001", tmp_path).created} == {"1", "2", "3"}
    assert parent.is_owned("order", 2)


def test_a_busy_file_on_windows_is_retried(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    real_replace = Path.replace
    fails = [PermissionError(13, "file in use")]

    def flaky_replace(self: Path, target: Path) -> Path:
        if fails:
            raise fails.pop()
        return real_replace(self, target)

    monkeypatch.setattr(Path, "replace", flaky_replace)
    state = RunState(tmp_path, "run-001", "gw0")
    state.record_created("order", 1)  # first replace fails, the retry succeeds
    assert state.is_owned("order", 1)


def test_state_file_is_written_whole(tmp_path: Path) -> None:
    state = RunState(tmp_path, "run-001", "gw0")
    for i in range(20):
        state.record_created("order", i)
    files = list((tmp_path / "run-run-001").iterdir())
    assert len(files) == 1  # no temp file left behind
    assert re.fullmatch(r"gw0-[0-9a-f]+\.json", files[0].name)
    assert len(json.loads(files[0].read_text(encoding="utf-8"))["created"]) == 20


def test_process_helpers_use_the_repo_state_folder(
    repo_copy: Path, env_file: Callable[[str], Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SG_RUN_ID", "run-abc")
    init_settings(env_file(""), root_dir=repo_copy)
    assert run_state() is run_state()
    run_state().record_created("service", 5)
    checkpoint("t1", "Create")
    assert is_owned_by_run("service", 5)
    assert len(list((repo_copy / "state" / "run-run-abc").glob("main-*.json"))) == 1
