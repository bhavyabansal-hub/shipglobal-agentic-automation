"""Engine-level enums. Values are stable strings: they appear in config, reports, TCMS and memory."""

from __future__ import annotations

from enum import IntEnum, StrEnum


class Browser(StrEnum):
    CHROMIUM = "chromium"
    MSEDGE = "msedge"
    FIREFOX = "firefox"
    WEBKIT = "webkit"


class BrowserEventKind(StrEnum):
    """What an actor's observer records (H4)."""

    CONSOLE_ERROR = "console_error"
    PAGE_ERROR = "page_error"
    REQUEST_FAILED = "request_failed"
    DIALOG = "dialog"
    PAGE_OPENED = "page_opened"
    NAVIGATED = "navigated"
    UNSAFE = "unsafe"  # left staging


class BrowserMode(StrEnum):
    """How a browser is started (docs/03-agent/agent-architecture.md)."""

    FRESH = "fresh"  # clean isolated contexts (Jenkins, parallel)
    PERSISTENT = "persistent"  # saved profile, logins kept
    ATTACH = "attach"  # connect to an already open "Automation Chrome"


class Level(StrEnum):
    """Agent ladder: L0 script -> L1 memory -> L2 Claude -> L3 human."""

    L0 = "L0"
    L1 = "L1"
    L2 = "L2"
    L3 = "L3"


class Confidence(StrEnum):
    """Graded by the agent's judge from signals, never by Claude alone."""

    SURE = "sure"
    LIKELY = "likely"
    NEEDS_HUMAN = "needs_human"

    @property
    def icon(self) -> str:
        return {"sure": "🟢", "likely": "🟡", "needs_human": "🔴"}[self.value]


class ResultStatus(StrEnum):
    """Final status of one test (docs/03-agent/modes-and-reports.md section 5)."""

    PASSED = "passed"
    HEALED = "healed"
    FAILED = "failed"
    BROKEN = "broken"
    SKIPPED = "skipped"

    @property
    def counts_as_pass(self) -> bool:
        """Only a pass or a verified heal (D-41). No known bugs (D-58): a bug is always red."""
        return self in (ResultStatus.PASSED, ResultStatus.HEALED)


class TestLayer(StrEnum):
    """What a test drives (its `ui` / `api` marker)."""

    __test__ = False  # not a pytest test class

    UI = "ui"
    API = "api"


class BugStatus(StrEnum):
    """A bug in the bug register (D-58): open until its test passes, open again if it fails again."""

    OPEN = "open"
    FIXED = "fixed"


class Effect(StrEnum):
    """What a step or skill does to data. Guards use it (agent-hooks.md H1/H2)."""

    READ_ONLY = "read_only"
    CREATES_DATA = "creates_data"
    CHANGES_DATA = "changes_data"
    IRREVERSIBLE = "irreversible"


class StrategyKind(StrEnum):
    """Locator strategies, in the order they are tried."""

    LABEL = "label"
    ROLE = "role"
    PLACEHOLDER = "placeholder"
    NEAR_TEXT = "near_text"
    CSS = "css"


class ErrorCategory(StrEnum):
    """Meaning of an error, used by the failure classifier and the agent's judge."""

    SAFETY = "safety"
    CONFIG = "config"
    INFRA = "infra"  # the test broke (locator, timing, session): may be healed
    RESULT = "result"  # a step result check failed: bug or question, never healed
    APP_BUG = "app_bug"  # confirmed real bug
    SKIPPED = "skipped"


class ExitCode(IntEnum):
    """Process exit codes used by Jenkins and the runner (orchestrator.md section 3)."""

    OK = 0
    TEST_FAILURES = 1
    STAGE_FAILURE = 2
    SAFETY_VIOLATION = 3
