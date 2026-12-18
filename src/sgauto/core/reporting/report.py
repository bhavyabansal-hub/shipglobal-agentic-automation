"""Run report: one `TestOutcome` per test, the failure classifier, the exit code, and the files
in `artifacts/<run-id>/` (junit.xml, report.html, summary.md, results.json), plus bug reports.

Statuses (docs/03-agent/modes-and-reports.md §5): passed · healed · failed (real app bug) ·
broken (the test broke) · known_bug (strict xfail) · skipped. Exit code (orchestrator.md §3):
0 when every test is passed / healed / known_bug, 3 on any safety violation, else 1.

Everything written is redacted: no secret, password or token ever reaches a report.
"""

from __future__ import annotations

import html
import json
import re
import sysconfig
from collections import Counter
from dataclasses import asdict, dataclass, field, fields, replace
from enum import Enum
from pathlib import Path
from xml.etree import ElementTree as ET

from sgauto.core.constants import ErrorCategory, ExitCode, ResultStatus
from sgauto.core.errors import (
    AppBehaviourError,
    ResultNotMetError,
    SafetyViolationError,
    SgautoError,
    StepSkippedByHuman,
)
from sgauto.core.observe import redact

_MESSAGE_MAX = 1000
KNOWN_BUG_FIXED = "KNOWN_BUG_FIXED"  # error_code of a known-bug test that passed (bug fixed?)
_ORDER = (
    ResultStatus.FAILED,
    ResultStatus.BROKEN,
    ResultStatus.SKIPPED,
    ResultStatus.KNOWN_BUG,
    ResultStatus.HEALED,
    ResultStatus.PASSED,
)


@dataclass(frozen=True)
class TestOutcome:
    """The result of one test, ready for every report."""

    __test__ = False  # not a pytest test class

    test_id: str  # pytest node id
    name: str  # the test's docstring first line, else its function name
    status: ResultStatus
    duration_s: float = 0.0
    module: str = ""
    panel: str = ""
    tcms_id: str = ""
    category: ErrorCategory | None = None
    error_code: str = ""
    message: str = ""  # redacted, short
    known_bug: str = ""  # bug id of a strict xfail
    heals: int = 0
    evidence: tuple[str, ...] = ()  # file paths relative to the run folder (screenshots, traces)

    @property
    def safety(self) -> bool:
        return self.category is ErrorCategory.SAFETY


def classify(
    error: BaseException | None,
    *,
    heals: int = 0,
    known_bug: str = "",
    skipped: bool = False,
) -> tuple[ResultStatus, ErrorCategory | None]:
    """The failure classifier: what a test's ending MEANS.

    - no error: passed, or healed when the core verified a heal / recovery (D-41);
    - a known bug (strict xfail) that failed on the app's result: known_bug; one that broke for
      another reason: broken; one that PASSED: failed (the bug may be fixed: update the known bugs
      list, never silently green);
    - a human skip or a pytest skip: skipped;
    - a safety stop: broken + safety (exit 3);
    - the app is wrong (AppBehaviourError, a step result not met, a failed assert): failed;
    - anything else (locator, timing, session, config, a crash in our code): broken."""
    if skipped or isinstance(error, (StepSkippedByHuman, *_PYTEST_XFAILED)):
        # pytest.xfail() (a Failed underneath) stops the test before any verdict
        return ResultStatus.SKIPPED, ErrorCategory.SKIPPED
    if error is None:
        if known_bug:  # expected to fail, but passed: never silently green
            return ResultStatus.FAILED, ErrorCategory.RESULT
        return (ResultStatus.HEALED if heals else ResultStatus.PASSED), None
    # An AssertionError judges the app only when a test (or the ui / domain / api layer) raised
    # it. Playwright's expect() (its LOCATOR found nothing), our framework's own asserts and any
    # library's mean the test broke: never "failed", never a green known bug.
    judged = not (isinstance(error, AssertionError) and _raised_outside_tests(error))
    if known_bug and judged and isinstance(error, _APP_RESULT):
        # only the app being wrong reproduces the bug; a test that broke for another reason
        # (locator, timeout, config, our own code) is broken, never a green known bug
        return ResultStatus.KNOWN_BUG, ErrorCategory.APP_BUG
    for kinds, meaning in _MEANINGS:
        if judged and isinstance(error, kinds):
            return meaning
    category = error.category if isinstance(error, SgautoError) else ErrorCategory.INFRA
    return ResultStatus.BROKEN, category


# the test's own checks: pytest's helpers (pytest.raises(match=) asserts inside pytest) count too
_TEST_LAYERS = ("sgauto.ui", "sgauto.domain", "sgauto.api", "_pytest", "pytest")
# Only the test layers above judge the app; every other sgauto package (core, orchestrator,
# generators, agent, ... and any added later) is our own framework, as is Playwright.
_FRAMEWORK = ("playwright", "sgauto")


def _library_dirs() -> tuple[Path, ...]:
    paths = sysconfig.get_paths()
    return tuple(Path(paths[k]).resolve() for k in ("purelib", "platlib", "stdlib"))


def _raised_outside_tests(error: BaseException) -> bool:
    """True when the error's last frame is in playwright, our framework layers or an installed
    library / the standard library (not a test, not the ui / domain / api layer)."""
    tb = error.__traceback__
    if tb is None:
        return False
    while tb.tb_next is not None:
        tb = tb.tb_next
    module = str(tb.tb_frame.f_globals.get("__name__", ""))
    if any(module == name or module.startswith(name + ".") for name in _TEST_LAYERS):
        return False  # may be installed in site-packages (Docker): still the test's own check
    if any(module == name or module.startswith(name + ".") for name in _FRAMEWORK):
        return True
    where = Path(tb.tb_frame.f_code.co_filename).resolve()
    return any(where.is_relative_to(folder) for folder in _LIBRARY_DIRS)


def _pytest_failed() -> tuple[type[BaseException], ...]:
    """pytest.fail("...") raises pytest's own Failed (not an AssertionError): a failed check too."""
    try:
        import pytest  # noqa: PLC0415 - reporting also works where pytest is not installed
    except ImportError:
        return ()
    failed: type[BaseException] = pytest.fail.Exception
    return (failed,)


def _pytest_xfailed() -> tuple[type[BaseException], ...]:
    """pytest.xfail("...") raises XFailed, a SUBCLASS of Failed, and pytest.skip("...") raises
    Skipped: the test stopped unjudged."""
    try:
        from _pytest.outcomes import Skipped, XFailed  # noqa: PLC0415 - optional, like _pytest_failed
    except ImportError:
        return ()
    xfailed: type[BaseException] = XFailed
    skipped: type[BaseException] = Skipped
    return (xfailed, skipped)


_LIBRARY_DIRS = _library_dirs()
_PYTEST_FAILED = _pytest_failed()
_PYTEST_XFAILED = _pytest_xfailed()
_APP_RESULT: tuple[type[BaseException], ...] = (
    AppBehaviourError,
    ResultNotMetError,
    AssertionError,
    *_PYTEST_FAILED,
)

# Errors with a fixed meaning, checked in order (everything else is "the test broke").
_MEANINGS: tuple[
    tuple[type[BaseException] | tuple[type[BaseException], ...], tuple[ResultStatus, ErrorCategory]], ...
] = (
    (SafetyViolationError, (ResultStatus.BROKEN, ErrorCategory.SAFETY)),
    (AppBehaviourError, (ResultStatus.FAILED, ErrorCategory.APP_BUG)),
    ((ResultNotMetError, AssertionError, *_PYTEST_FAILED), (ResultStatus.FAILED, ErrorCategory.RESULT)),
)


def outcome(
    test_id: str,
    name: str,
    error: BaseException | None = None,
    *,
    heals: int = 0,
    known_bug: str = "",
    skipped: bool = False,
    **details: object,
) -> TestOutcome:
    """Build an outcome from how a test ended (the pytest plugin calls this)."""
    status, category = classify(error, heals=heals, known_bug=known_bug, skipped=skipped)
    message = ""
    if error is not None:
        message = redact(str(error) or type(error).__name__)[:_MESSAGE_MAX]
    code = error.code if isinstance(error, SgautoError) else (type(error).__name__ if error else "")
    if error is None and known_bug and status is ResultStatus.FAILED:
        message = f"known bug {known_bug} did not reproduce: is it fixed? Update the known bugs list"
        code = KNOWN_BUG_FIXED
    return TestOutcome(
        test_id=test_id,
        name=name,
        status=status,
        category=category,
        error_code=code,
        message=message,
        known_bug=known_bug,
        heals=heals,
        **details,  # type: ignore[arg-type]
    )


def _redact_all(value: object) -> object:
    """Every text inside any value (str, list, tuple, dict, at any depth); enums kept as they are.
    A list or other container comes back as a tuple (outcomes are frozen)."""
    if isinstance(value, Enum):
        return value
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {_redact_all(k): _redact_all(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return tuple(_redact_all(v) for v in value)
    return value


@dataclass
class RunReport:
    run_id: str
    outcomes: list[TestOutcome] = field(default_factory=list)

    def add(self, result: TestOutcome) -> None:
        """Kept redacted: every report file is written from these (test ids carry parameters such
        as account names; an outcome may be built without outcome()). EVERY text field, so a
        field added later cannot be missed."""
        cleaned = {f.name: _redact_all(getattr(result, f.name)) for f in fields(result)}
        self.outcomes.append(replace(result, **cleaned))

    def counts(self) -> dict[ResultStatus, int]:
        seen = Counter(o.status for o in self.outcomes)
        return {status: seen.get(status, 0) for status in _ORDER}

    def exit_code(self) -> ExitCode:
        if any(o.safety for o in self.outcomes):
            return ExitCode.SAFETY_VIOLATION
        if not self.outcomes:
            return ExitCode.STAGE_FAILURE  # nothing ran (a selection typo): never a green run
        if all(o.status.counts_as_pass for o in self.outcomes):
            return ExitCode.OK
        return ExitCode.TEST_FAILURES

    def write(self, folder: Path) -> dict[str, Path]:
        """Write junit.xml, report.html, summary.md and results.json into `folder`."""
        folder.mkdir(parents=True, exist_ok=True)
        files = {
            "junit": folder / "junit.xml",
            "html": folder / "report.html",
            "summary": folder / "summary.md",
            "json": folder / "results.json",
        }
        files["junit"].write_bytes(self.junit())
        files["html"].write_text(self.html(), encoding="utf-8")
        files["summary"].write_text(self.summary(), encoding="utf-8")
        files["json"].write_text(self.json(), encoding="utf-8")
        return files

    # --- formats -------------------------------------------------------------------------------
    def summary(self) -> str:
        counts = self.counts()
        lines = [
            f"# Run {self.run_id}",
            "",
            f"**Exit code {int(self.exit_code())}** · {len(self.outcomes)} tests"
            + (
                "  \n**No tests ran**: check the suite, markers, modules or case ids."
                if not self.outcomes
                else ""
            ),
            "",
            "| Status | Tests |",
            "|---|---|",
            *(f"| {status.value} | {n} |" for status, n in counts.items()),
        ]
        problems = [o for o in self._sorted() if not o.status.counts_as_pass]
        if problems:
            lines += ["", "## Needs attention", ""]
            lines += [f"- **{o.status.value}** `{o.test_id}`: {_one_line(o.message)}" for o in problems]
        healed = [o for o in self.outcomes if o.status is ResultStatus.HEALED]
        if healed:
            lines += ["", "## Healed (verified by the core, check the locators)", ""]
            lines += [f"- `{o.test_id}` ({o.heals} heal(s))" for o in healed]
        known = [o for o in self.outcomes if o.status is ResultStatus.KNOWN_BUG]
        if known:
            lines += ["", "## Known bugs still present", ""]
            lines += [f"- {o.known_bug}: `{o.test_id}`" for o in known]
        return "\n".join(lines) + "\n"

    def junit(self) -> bytes:
        """JUnit XML for Jenkins: failed -> failure, broken -> error, skipped -> skipped; healed and
        known_bug pass (with a property saying so)."""
        counts = self.counts()
        suite = ET.Element(
            "testsuite",
            name=f"sgauto run {self.run_id}",
            tests=str(len(self.outcomes)),
            failures=str(counts[ResultStatus.FAILED]),
            errors=str(counts[ResultStatus.BROKEN]),
            skipped=str(counts[ResultStatus.SKIPPED]),
            time=f"{sum(o.duration_s for o in self.outcomes):.3f}",
        )
        for o in self.outcomes:
            classname, _, name = _xml(o.test_id).rpartition("::")
            case = ET.SubElement(
                suite, "testcase", classname=classname, name=name, time=f"{o.duration_s:.3f}"
            )
            props = ET.SubElement(case, "properties")
            for key, value in (
                ("status", o.status.value),
                ("tcms_id", o.tcms_id),
                ("known_bug", o.known_bug),
            ):
                if value:
                    ET.SubElement(props, "property", name=key, value=_xml(value))
            tag = {
                ResultStatus.FAILED: "failure",
                ResultStatus.BROKEN: "error",
                ResultStatus.SKIPPED: "skipped",
            }
            if o.status in tag:
                ET.SubElement(
                    case, tag[o.status], type=_xml(o.error_code), message=_xml(_one_line(o.message))
                ).text = _xml(o.message)
        return bytes(ET.tostring(suite, encoding="utf-8", xml_declaration=True))

    def json(self) -> str:
        return json.dumps(
            {
                "run_id": self.run_id,
                "exit_code": int(self.exit_code()),
                "counts": {s.value: n for s, n in self.counts().items()},
                "tests": [asdict(o) for o in self.outcomes],
            },
            indent=2,
            default=str,
        )

    def html(self) -> str:
        counts = self.counts()
        tiles = "".join(
            f'<div class="tile {s.value}"><b>{n}</b><span>{s.value.replace("_", " ")}</span></div>'
            for s, n in counts.items()
        )
        rows = "".join(
            f'<tr class="{o.status.value}"><td>{_e(o.status.value)}</td><td><code>{_e(o.test_id)}</code>'
            f"<div>{_e(o.name)}</div></td><td>{_e(o.module)}</td><td>{o.duration_s:.1f}s</td>"
            f"<td>{_e(o.known_bug or o.error_code)}</td><td><pre>{_e(o.message)}</pre>"
            f"{''.join(f'<a href="{_e(p)}">{_e(Path(p).name)}</a> ' for p in o.evidence)}</td></tr>"
            for o in self._sorted()
        )
        return _HTML.format(run=_e(self.run_id), code=int(self.exit_code()), tiles=tiles, rows=rows)

    def _sorted(self) -> list[TestOutcome]:
        return sorted(self.outcomes, key=lambda o: (_ORDER.index(o.status), o.test_id))


def bug_report(result: TestOutcome, *, steps: list[str], expected: str, environment: str) -> str:
    """A bug report a developer can act on (Markdown, redacted). Only for real app bugs."""
    if result.status not in (ResultStatus.FAILED, ResultStatus.KNOWN_BUG):
        raise ValueError(f"bug reports are for app bugs, not '{result.status}' ({result.test_id})")
    if result.error_code == KNOWN_BUG_FIXED:
        raise ValueError(
            f"{result.known_bug} no longer reproduces ({result.test_id}): not a new bug; check it is"
            " fixed and update the known bugs list"
        )
    lines = [
        f"# {_one_line(result.name or result.test_id)}",
        "",
        f"- Module: {result.module or '-'} · Panel: {result.panel or '-'} · Environment: {environment}",
        f"- Test: `{result.test_id}`" + (f" · TCMS {result.tcms_id}" if result.tcms_id else ""),
        *([f"- Known bug: {result.known_bug}"] if result.known_bug else []),
        "",
        "## Steps",
        *(f"{n}. {step}" for n, step in enumerate(steps, 1)),
        "",
        "## Expected",
        expected,
        "",
        "## Observed",
        result.message or "(no message)",
        "",
        "## Evidence",
        *(f"- {p}" for p in result.evidence),
    ]
    return redact("\n".join(lines)) + "\n"


_NOT_XML = re.compile("\x1b\\[[0-9;]*[A-Za-z]|[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def _xml(text: str) -> str:
    """Text safe for XML 1.0: colour codes and control characters removed (Jenkins rejects them)."""
    return _NOT_XML.sub("", text)


def _e(text: str) -> str:
    return html.escape(text, quote=True)


def _one_line(text: str) -> str:
    first = text.strip().splitlines()[0] if text.strip() else ""
    return first[:200]


_HTML = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Run {run}</title>
<style>
body{{font:14px system-ui,sans-serif;margin:24px;color:#222}} h1{{margin:0 0 4px}}
.tiles{{display:flex;gap:8px;margin:16px 0}} .tile{{padding:8px 14px;border-radius:6px;background:#f2f2f2}}
.tile b{{display:block;font-size:22px}} .failed b,.broken b{{color:#b00020}} .healed b{{color:#a86b00}}
.passed b,.known_bug b{{color:#1b7a2f}} table{{border-collapse:collapse;width:100%}}
td,th{{border-bottom:1px solid #ddd;padding:6px;text-align:left;vertical-align:top}}
tr.failed td:first-child,tr.broken td:first-child{{color:#b00020;font-weight:600}}
pre{{white-space:pre-wrap;margin:0;font-size:12px}} code{{font-size:12px}}
</style></head><body>
<h1>Run {run}</h1><div>Exit code <b>{code}</b></div>
<div class="tiles">{tiles}</div>
<table><thead><tr><th>Status</th><th>Test</th><th>Module</th><th>Time</th><th>Code / bug</th>
<th>Message / evidence</th></tr></thead><tbody>{rows}</tbody></table>
</body></html>
"""
