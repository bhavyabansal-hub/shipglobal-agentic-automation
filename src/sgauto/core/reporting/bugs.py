"""Bug register (D-58): every app bug any run found, kept across runs, for developers.

A bug = a test that FAILED (the app was wrong). It is OPEN until the same test passes (or heals)
in a later run, then FIXED; failing again opens it again. A broken or skipped run of the test
says nothing about the bug: it stays as it was. No known bugs: nothing here makes a run green.

Files in the register folder (`defaults.reporting.bugs_dir` of root.yaml):
- `register.json`: every bug, for tools (`python -m sgauto bugs` lists and re-runs them);
- `BUGS.md`: open bugs per module, then fixed ones, for developers.
Read, changed and written under an OS lock: two runs finishing together never lose a bug, and
reading waits for a writer (Windows cannot replace a file that is open).
Nothing secret: it is built only from a RunReport, whose outcomes are all redacted (RunReport.add).
"""

from __future__ import annotations

import contextlib
import json
from collections.abc import Iterator
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from sgauto.core.config.loader import settings
from sgauto.core.constants import JSON_INDENT, BugStatus, ResultStatus, TestLayer
from sgauto.core.reporting.report import RunReport, TestOutcome
from sgauto.core.utils.file_lock import held, replace_file

_REGISTER = "register.json"
_PAGE = "BUGS.md"
_LOCK = ".register.lock"
_FIXED_BY = (ResultStatus.PASSED, ResultStatus.HEALED)


@dataclass(frozen=True)
class Bug:
    key: str  # the bug's identity: a hash of the test's REAL node id (redacted ids collide)
    test_id: str  # the test that found it, as shown (redacted)
    node: str  # what pytest runs to check it again (never a redacted id)
    name: str
    module: str
    panel: str
    layer: TestLayer | None
    tcms_id: str
    error_code: str
    message: str  # what was wrong, last time it was seen (redacted)
    status: BugStatus
    first_seen_run: str
    first_seen_at: str
    last_seen_run: str
    last_seen_at: str
    runs_seen: int
    fixed_in_run: str = ""

    @property
    def summary(self) -> str:
        """What is wrong, in one line."""
        lines = self.message.strip().splitlines()
        return lines[0] if lines else "-"

    @classmethod
    def from_json(cls, data: dict[str, object]) -> Bug:
        layer = data.get("layer")
        return cls(
            **{
                **data,
                "status": BugStatus(str(data["status"])),
                "layer": TestLayer(str(layer)) if layer else None,
            }  # type: ignore[arg-type]
        )


class BugRegister:
    def __init__(self, folder: Path):
        self.folder = folder
        self._wait_s = settings().root.defaults.reporting.bugs_lock_wait_s

    @property
    def page(self) -> Path:
        return self.folder / _PAGE

    @contextlib.contextmanager
    def locked(self) -> Iterator[None]:
        """The register's OS lock (other runs wait while it is held)."""
        with held(self.folder / _LOCK, wait_s=self._wait_s, what="the bug register"):
            yield

    def bugs(self) -> list[Bug]:
        """Every bug. Read under the lock: on Windows a run cannot replace a file being read."""
        with self.locked():
            return self._read()

    def _read(self) -> list[Bug]:
        path = self.folder / _REGISTER
        if not path.is_file():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        return [Bug.from_json(b) for b in data["bugs"]]

    def open(
        self, *, module: str | None = None, panel: str | None = None, layer: TestLayer | None = None
    ) -> list[Bug]:
        return [
            b
            for b in self.bugs()
            if b.status is BugStatus.OPEN
            and (module is None or b.module == module)
            and (panel is None or b.panel == panel)
            and (layer is None or b.layer is layer)
        ]

    def record(self, report: RunReport, *, at: datetime | None = None) -> None:
        """Add a run: its app bugs open (or reopen), its passes fix open bugs."""
        when = (at or datetime.now(UTC)).isoformat(timespec="seconds")
        with self.locked():
            known = {b.key: b for b in self._read()}  # the lock is held: never self.bugs()
            for result in report.outcomes:
                bug = known.get(result.key)
                if result.status is ResultStatus.FAILED:
                    known[result.key] = _seen(bug, result, report.run_id, when)
                elif bug is not None and bug.status is BugStatus.OPEN and result.status in _FIXED_BY:
                    known[result.key] = replace(bug, status=BugStatus.FIXED, fixed_in_run=report.run_id)
            self._write(sorted(known.values(), key=lambda b: (b.module, b.test_id)))

    def _write(self, bugs: list[Bug]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({"bugs": [asdict(b) for b in bugs]}, indent=JSON_INDENT, default=str)
        for name, text in ((_REGISTER, payload), (_PAGE, _page(bugs))):
            tmp = self.folder / f"{name}.tmp"
            tmp.write_text(text, encoding="utf-8")
            replace_file(tmp, self.folder / name)  # atomic; retried while Windows holds it


def _seen(bug: Bug | None, result: TestOutcome, run_id: str, when: str) -> Bug:
    """The bug after its test failed again (or for the first time)."""
    latest = {
        "test_id": result.test_id,
        "node": result.node,
        "name": result.name,
        "module": result.module,
        "panel": result.panel,
        "layer": result.layer,
        "tcms_id": result.tcms_id,
        "error_code": result.error_code,
        "message": result.message,
        "status": BugStatus.OPEN,
        "last_seen_run": run_id,
        "last_seen_at": when,
        "fixed_in_run": "",
    }
    if bug is None:
        return Bug(key=result.key, first_seen_run=run_id, first_seen_at=when, runs_seen=1, **latest)  # type: ignore[arg-type]
    return replace(bug, runs_seen=bug.runs_seen + 1, **latest)  # type: ignore[arg-type]


def _page(bugs: list[Bug]) -> str:
    open_bugs = [b for b in bugs if b.status is BugStatus.OPEN]
    fixed = [b for b in bugs if b.status is BugStatus.FIXED]
    lines = ["# App bugs found by the automation", "", f"{len(open_bugs)} open · {len(fixed)} fixed", ""]
    for module in sorted({b.module or "-" for b in open_bugs}):
        lines += [f"## {module}", ""]
        for b in (x for x in open_bugs if (x.module or "-") == module):
            where = " · ".join(x for x in (b.panel, b.layer.value if b.layer else "", b.tcms_id) if x)
            lines += [
                f"- **{b.name}** ({where})",
                f"  - Test: `{b.test_id}`",
                f"  - What is wrong: {b.summary}",
                f"  - Seen in {b.runs_seen} run(s): first {b.first_seen_run} ({b.first_seen_at}), "
                f"last {b.last_seen_run} ({b.last_seen_at})",
            ]
        lines.append("")
    if fixed:
        lines += ["## Fixed", ""]
        lines += [f"- {b.name} (`{b.test_id}`): passed in {b.fixed_in_run}" for b in fixed]
    return "\n".join(lines) + "\n"
