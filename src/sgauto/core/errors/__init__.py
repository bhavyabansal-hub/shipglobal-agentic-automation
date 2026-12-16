"""Error hierarchy: SafetyViolationError (aborts run), ConfigError (fail fast), infra errors = 'test
broke' (LocatorNotFound, NotUnique, ActionNotVerified, SessionExpired), AppBehaviourError = 'real
bug' (never healed).
"""

from sgauto.core.errors.errors import (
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

__all__ = [
    "ActionNotVerifiedError",
    "AppBehaviourError",
    "BlockedError",
    "ConfigError",
    "InfraError",
    "LocatorNotFoundError",
    "NotUniqueError",
    "PreconditionError",
    "ResultNotMetError",
    "SafetyViolationError",
    "SessionExpiredError",
    "SgautoError",
    "StepSkippedByHuman",
]
