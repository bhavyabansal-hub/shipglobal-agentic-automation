"""Error hierarchy. The class says what an error MEANS, so reports and the agent can tell
"the test broke" from "the app has a real bug".

Messages never contain secret values (only names of settings).
"""

from __future__ import annotations

from sgauto.core.constants.enums import ErrorCategory, ExitCode


class SgautoError(Exception):
    """Base of every framework error."""

    category: ErrorCategory = ErrorCategory.INFRA
    exit_code: ExitCode = ExitCode.TEST_FAILURES
    code: str = "SG000"


class SafetyViolationError(SgautoError):
    """A safety rule was broken (non-staging host, unsafe SQL, unsafe link). The run stops."""

    category = ErrorCategory.SAFETY
    exit_code = ExitCode.SAFETY_VIOLATION
    code = "SG001"


class ConfigError(SgautoError):
    """Configuration or .env is missing or invalid. Fails fast before any test runs."""

    category = ErrorCategory.CONFIG
    exit_code = ExitCode.STAGE_FAILURE
    code = "SG002"


# --- "the test broke" (infra): may be healed or recovered by the agent ---------------------------


class InfraError(SgautoError):
    """The test could not do its step. Not a verdict on the app."""

    category = ErrorCategory.INFRA
    code = "SG100"


class LocatorNotFoundError(InfraError):
    code = "SG101"


class NotUniqueError(InfraError):
    code = "SG102"


class ActionNotVerifiedError(InfraError):
    """The action ran but its effect was not seen."""

    code = "SG103"


class BlockedError(InfraError):
    """A popup, overlay or banner covers the element."""

    code = "SG104"


class PreconditionError(InfraError):
    """The page or state is not what the step needs."""

    code = "SG105"


class SessionExpiredError(InfraError):
    code = "SG106"


class WaitTimeoutError(InfraError):
    """poll_until() gave up: the expected thing did not happen in time."""

    code = "SG108"


class DbError(InfraError):
    """The read-only database could not answer (connection, timeout, row shape)."""

    code = "SG107"


class HttpError(InfraError):
    """An HTTP call got no answer from the app (no connection, timeout, a staging gateway's
    502 / 503 / 504). A WRONG answer is the app's: UnexpectedStatusError / UnexpectedBodyError."""

    code = "SG109"


# --- results and bugs: never healed ------------------------------------------------------------


class ResultNotMetError(SgautoError):
    """A step ran but its result check failed. A bug or a question for a human, never a heal."""

    category = ErrorCategory.RESULT
    code = "SG200"


class RowNotFoundError(ResultNotMetError):
    """The table was there and its module's `loaded=` proof held, but no row shows the text (on
    any page): a verdict on the app. Deliberately NOT a LocatorNotFoundError: a missing or
    unreadable table must never pass as 'this row is gone'."""

    code = "SG201"


class AppBehaviourError(SgautoError):
    """Confirmed real bug: the app differs from the expected result, rule or DB."""

    category = ErrorCategory.APP_BUG
    code = "SG300"


class UnexpectedStatusError(AppBehaviourError):
    """An API answered with a status the call did not expect (checklist 3-4): the app is wrong,
    the test fails and the bug is recorded. The message names method, endpoint, expected, got."""

    code = "SG301"


class UnexpectedBodyError(AppBehaviourError):
    """An API answered with the expected status but a body that cannot be read (not JSON): the
    app is wrong, the test fails and the bug is recorded."""

    code = "SG302"


class StepSkippedByHuman(SgautoError):  # noqa: N818 (name is part of the agreed public API)
    """A human told the agent to skip a step. The test is reported as skipped, never passed."""

    category = ErrorCategory.SKIPPED
    code = "SG400"
