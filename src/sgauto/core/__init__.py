"""LOCKED ENGINE (no ShipGlobal knowledge). Public API is re-exported from this file only; everything
else in core is internal.

Other layers import `from sgauto.core import ...`, never deep paths.
"""

from sgauto.core.config import Settings, init_settings, load_suite, reset_settings, settings
from sgauto.core.constants import (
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
from sgauto.core.errors import (
    ActionNotVerifiedError,
    AppBehaviourError,
    BlockedError,
    ConfigError,
    InfraError,
    LocatorNotFoundError,
    NotUniqueError,
    PreconditionError,
    ResultNotMetError,
    SafetyViolationError,
    SessionExpiredError,
    SgautoError,
    StepSkippedByHuman,
)
from sgauto.core.guards import assert_allowed_host, assert_safe_link, assert_safe_select

__version__ = "0.1.0"

__all__ = [
    "ActionNotVerifiedError",
    "AppBehaviourError",
    "BlockedError",
    "Browser",
    "BrowserMode",
    "Confidence",
    "ConfigError",
    "Effect",
    "ErrorCategory",
    "ExitCode",
    "InfraError",
    "Level",
    "LocatorNotFoundError",
    "NotUniqueError",
    "PreconditionError",
    "ResultNotMetError",
    "ResultStatus",
    "SafetyViolationError",
    "SessionExpiredError",
    "Settings",
    "SgautoError",
    "StepSkippedByHuman",
    "StrategyKind",
    "assert_allowed_host",
    "assert_safe_link",
    "assert_safe_select",
    "init_settings",
    "load_suite",
    "reset_settings",
    "settings",
]
