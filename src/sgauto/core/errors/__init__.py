"""Error hierarchy: SafetyViolationError (aborts run), ConfigError (fail fast), infra errors = 'test
broke' (LocatorNotFound, NotUnique, ActionNotVerified, SessionExpired), AppBehaviourError = 'real
bug' (never healed).
"""

from sgauto.core.errors.errors import (
    ActionNotVerifiedError,
    AppBehaviourError,
    BlockedError,
    ConfigError,
    DbError,
    HttpError,
    InfraError,
    LocatorNotFoundError,
    NotUniqueError,
    PreconditionError,
    ResultNotMetError,
    RowNotFoundError,
    SafetyViolationError,
    SessionExpiredError,
    SgautoError,
    StepSkippedByHuman,
    UnexpectedBodyError,
    UnexpectedStatusError,
    WaitTimeoutError,
)

__all__ = [
    "ActionNotVerifiedError",
    "AppBehaviourError",
    "BlockedError",
    "ConfigError",
    "DbError",
    "HttpError",
    "InfraError",
    "LocatorNotFoundError",
    "NotUniqueError",
    "PreconditionError",
    "ResultNotMetError",
    "RowNotFoundError",
    "SafetyViolationError",
    "SessionExpiredError",
    "SgautoError",
    "StepSkippedByHuman",
    "UnexpectedBodyError",
    "UnexpectedStatusError",
    "WaitTimeoutError",
]
