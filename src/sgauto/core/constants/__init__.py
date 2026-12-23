"""Engine-level enums and constants: timeouts, browsers, tags, suites, confidence levels, locator
strategy kinds, error codes. No product values (those live in sgauto.domain).
"""

from sgauto.core.constants.enums import (
    Browser,
    BrowserEventKind,
    BrowserMode,
    BugStatus,
    Confidence,
    Effect,
    ErrorCategory,
    ExitCode,
    Level,
    ResultStatus,
    StrategyKind,
    TestLayer,
)
from sgauto.core.constants.units import JSON_INDENT, MS_PER_S, OWNER_ONLY, S_PER_H, S_PER_MIN, ms, seconds

__all__ = [
    "JSON_INDENT",
    "MS_PER_S",
    "OWNER_ONLY",
    "S_PER_H",
    "S_PER_MIN",
    "Browser",
    "BrowserEventKind",
    "BrowserMode",
    "BugStatus",
    "Confidence",
    "Effect",
    "ErrorCategory",
    "ExitCode",
    "Level",
    "ResultStatus",
    "StrategyKind",
    "TestLayer",
    "ms",
    "seconds",
]
