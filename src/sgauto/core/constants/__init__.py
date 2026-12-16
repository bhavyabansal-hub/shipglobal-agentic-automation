"""Engine-level enums and constants: timeouts, browsers, tags, suites, confidence levels, locator
strategy kinds, error codes. No product values (those live in sgauto.domain).
"""

from sgauto.core.constants.enums import (
    Browser,
    BrowserMode,
    Confidence,
    Effect,
    ErrorCategory,
    ExitCode,
    Level,
    ResultStatus,
    StrategyKind,
)

__all__ = [
    "Browser",
    "BrowserMode",
    "Confidence",
    "Effect",
    "ErrorCategory",
    "ExitCode",
    "Level",
    "ResultStatus",
    "StrategyKind",
]
