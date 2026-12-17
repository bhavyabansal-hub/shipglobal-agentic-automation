"""AGENT HOOK H8: run id, unique names, what THIS run created (ownership) and checkpoints (resume).

Files: state/run-<run id>/<worker>-<process token>.json, one per process, so no two processes ever
write the same file (no locks needed). Written atomically (temp file + replace), so a crash never
leaves half a file.
"""

from __future__ import annotations

import itertools
import json
import os
import re
import secrets
import threading
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sgauto.core.config import env
from sgauto.core.config.loader import settings
from sgauto.core.errors import ConfigError, SafetyViolationError
from sgauto.core.wait import poll_until

_RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{5,63}$")
_NOT_NAME = re.compile(r"[^a-z0-9]+")


def _checked(run: str) -> str:
    if not _RUN_ID.match(run):
        raise ConfigError("a run id may only hold letters, digits and '-' (6-64 characters)")
    return run


def run_id() -> str:
    """The run's id, shared by all its worker processes (SG_RUN_ID).

    The main process creates it before workers start (pytest_configure in tests/conftest.py, later
    the orchestrator); a worker without it is refused, because each worker would make its own id.
    """
    value = env.get("SG_RUN_ID")
    if value is None:
        if env.is_set("PYTEST_XDIST_WORKER"):
            raise ConfigError("SG_RUN_ID must be set by the main process before workers start")
        value = f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"
        env.export("SG_RUN_ID", value)  # workers started after this inherit it
    return _checked(value)


def worker_id() -> str:
    """pytest-xdist worker name (gw0, gw1 ...) or 'main'."""
    return env.get("PYTEST_XDIST_WORKER", "main") or "main"


_counter_lock = threading.Lock()
_process: tuple[int, str, itertools.count[int]] | None = None


def _process_token() -> tuple[str, itertools.count[int]]:
    """A random token + counter for THIS process (new after a fork or a --resume restart)."""
    global _process  # noqa: PLW0603 - one per process by design
    if _process is None or _process[0] != os.getpid():
        _process = (os.getpid(), secrets.token_hex(2), itertools.count(1))
    return _process[1], _process[2]


def unique_name(prefix: str) -> str:
    """A name no other run, worker or process can produce, e.g.
    auto-service-20261216-103015-ab12-gw0-7f3a-3 (prefix, run id, worker, process token, counter)."""
    clean = _NOT_NAME.sub("-", prefix.lower()).strip("-") or "item"
    with _counter_lock:
        token, counter = _process_token()
        n = next(counter)
    return f"auto-{clean}-{run_id()}-{worker_id()}-{token}-{n}"


def _now() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class CreatedItem:
    kind: str  # e.g. "service", "order"
    id: str
    name: str | None = None
    actor: str | None = None
    test_id: str | None = None
    at: str = field(default_factory=_now)


@dataclass(frozen=True)
class Checkpoint:
    test_id: str
    step: str  # the last PASSED step
    data: dict[str, Any] = field(default_factory=dict)  # ids/names the test uses; never secrets
    stopped: bool = False  # True when a human said `stop`
    at: str = field(default_factory=_now)


@dataclass(frozen=True)
class RunSnapshot:
    """Everything a run recorded, all workers merged (for --resume and reports)."""

    run_id: str
    created: list[CreatedItem]
    checkpoints: dict[str, Checkpoint]


def _retry_on_windows_lock[T](action: Callable[[], T]) -> T:
    """Windows refuses to replace or open a file another process is reading at that instant
    (PermissionError). Try again for a moment instead of failing the test."""

    def attempt() -> tuple[T]:
        return (action(),)

    return poll_until(
        attempt, timeout_s=3, interval_s=0.05, message="state file busy", retry_on=(PermissionError,)
    )[0]


def _read(path: Path) -> tuple[list[CreatedItem], dict[str, Checkpoint]]:
    raw = json.loads(_retry_on_windows_lock(lambda: path.read_text(encoding="utf-8")))
    created = [CreatedItem(**item) for item in raw.get("created", [])]
    checkpoints = {k: Checkpoint(**v) for k, v in raw.get("checkpoints", {}).items()}
    return created, checkpoints


class RunState:
    def __init__(self, folder: Path, run: str, worker: str, token: str | None = None):
        self.run_id = _checked(run)
        self.worker = worker
        self.run_dir = folder / f"run-{run}"
        # One file per PROCESS: a forked helper or a --resume restart never overwrites another
        # process's file; load_run() merges them all.
        self._file = self.run_dir / f"{worker}-{token or secrets.token_hex(4)}.json"
        self._lock = threading.Lock()
        self._created: list[CreatedItem] = []
        self._checkpoints: dict[str, Checkpoint] = {}

    # --- ownership ----------------------------------------------------------------------------
    def record_created(
        self,
        kind: str,
        item_id: object,
        *,
        name: str | None = None,
        actor: str | None = None,
        test_id: str | None = None,
    ) -> CreatedItem:
        item = CreatedItem(kind=kind, id=str(item_id), name=name, actor=actor, test_id=test_id)
        with self._lock:
            self._created.append(item)
            self._save()
        return item

    def is_owned(self, kind: str, item_id: object) -> bool:
        """Did THIS run (any of its workers) create it?"""
        key = (kind, str(item_id))
        with self._lock:
            if any((c.kind, c.id) == key for c in self._created):
                return True
        if not self.run_dir.is_dir():  # nothing saved yet by any worker of this run
            return False
        return any((c.kind, c.id) == key for c in self.snapshot().created)

    def assert_owned(self, kind: str, item_id: object) -> None:
        """Guard before approve / go-live / delete-type actions (actors-and-sessions.md §5)."""
        if not self.is_owned(kind, item_id):
            raise SafetyViolationError(
                f"{kind} {item_id} was not created by run {self.run_id}; refusing to change it"
            )

    # --- checkpoints --------------------------------------------------------------------------
    def checkpoint(
        self, test_id: str, step: str, data: dict[str, Any] | None = None, *, stopped: bool = False
    ) -> Checkpoint:
        """Record the last PASSED step of a test (and the data it uses) for resume."""
        point = Checkpoint(test_id=test_id, step=step, data=dict(data or {}), stopped=stopped)
        try:
            json.dumps(point.data)
        except TypeError as exc:
            raise ConfigError(f"checkpoint data of {test_id} must be plain JSON values: {exc}") from exc
        with self._lock:
            self._checkpoints[test_id] = point
            self._save()
        return point

    def last_checkpoint(self, test_id: str) -> Checkpoint | None:
        with self._lock:
            return self._checkpoints.get(test_id)

    # --- files --------------------------------------------------------------------------------
    def snapshot(self) -> RunSnapshot:
        return load_run(self.run_id, self.run_dir.parent)

    def _save(self) -> None:
        self.run_dir.mkdir(parents=True, exist_ok=True)
        data = {
            "run_id": self.run_id,
            "worker": self.worker,
            "created": [asdict(c) for c in self._created],
            "checkpoints": {k: asdict(v) for k, v in self._checkpoints.items()},
        }
        tmp = self._file.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        _retry_on_windows_lock(lambda: tmp.replace(self._file))  # atomic: never half a file


def load_run(run: str, folder: Path | None = None) -> RunSnapshot:
    """Merge every worker file of a run. Unknown run id -> ConfigError."""
    run_dir = (folder or _state_folder()) / f"run-{_checked(run)}"
    if not run_dir.is_dir():
        raise ConfigError(f"no saved state for run {run} (looked in {run_dir})")
    created: list[CreatedItem] = []
    checkpoints: dict[str, Checkpoint] = {}
    for path in sorted(run_dir.glob("*.json")):
        items, points = _read(path)
        created += items
        for test_id, point in points.items():
            if test_id not in checkpoints or point.at > checkpoints[test_id].at:
                checkpoints[test_id] = point
    return RunSnapshot(run_id=run, created=created, checkpoints=checkpoints)


def _state_folder() -> Path:
    return settings().root_dir / "state"


def artifacts_dir() -> Path:
    """This run's output folder: `artifacts/<run id>/` (reports, drift log, fingerprints, evidence)."""
    folder = settings().root_dir / "artifacts" / run_id()
    folder.mkdir(parents=True, exist_ok=True)
    return folder


_jsonl_lock = threading.Lock()


def append_jsonl(name: str, record: dict[str, Any]) -> None:
    """Append one JSON line to `artifacts/<run id>/<name>-<worker>.jsonl` (one file per worker:
    parallel workers never write the same file)."""
    path = artifacts_dir() / f"{name}-{worker_id()}.jsonl"
    line = json.dumps(record, ensure_ascii=False, default=str) + "\n"
    with _jsonl_lock, path.open("a", encoding="utf-8") as fh:
        fh.write(line)


_current: tuple[int, RunState] | None = None
_current_lock = threading.Lock()


def run_state() -> RunState:
    """This process's RunState (one per worker), created on first use."""
    global _current  # noqa: PLW0603 - one per process by design
    with _current_lock:
        if _current is None or _current[0] != os.getpid():
            _current = (os.getpid(), RunState(_state_folder(), run_id(), worker_id(), _process_token()[0]))
        return _current[1]


def reset_run_state() -> None:
    """Forget the current RunState (tests only)."""
    global _current  # noqa: PLW0603
    with _current_lock:
        _current = None


def is_owned_by_run(kind: str, item_id: object) -> bool:
    return run_state().is_owned(kind, item_id)


def checkpoint(
    test_id: str, step: str, data: dict[str, Any] | None = None, *, stopped: bool = False
) -> Checkpoint:
    return run_state().checkpoint(test_id, step, data, stopped=stopped)
