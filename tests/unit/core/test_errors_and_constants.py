"""Error meanings, exit codes and engine enums."""

from __future__ import annotations

import pytest

from sgauto import core
from sgauto.core import (
    ActionNotVerifiedError,
    AppBehaviourError,
    Confidence,
    ConfigError,
    ErrorCategory,
    ExitCode,
    InfraError,
    LocatorNotFoundError,
    ResultNotMetError,
    ResultStatus,
    SafetyViolationError,
    SgautoError,
    StepSkippedByHuman,
)


@pytest.mark.parametrize(
    ("error", "category", "exit_code"),
    [
        (SafetyViolationError, ErrorCategory.SAFETY, ExitCode.SAFETY_VIOLATION),
        (ConfigError, ErrorCategory.CONFIG, ExitCode.STAGE_FAILURE),
        (LocatorNotFoundError, ErrorCategory.INFRA, ExitCode.TEST_FAILURES),
        (ActionNotVerifiedError, ErrorCategory.INFRA, ExitCode.TEST_FAILURES),
        (ResultNotMetError, ErrorCategory.RESULT, ExitCode.TEST_FAILURES),
        (AppBehaviourError, ErrorCategory.APP_BUG, ExitCode.TEST_FAILURES),
        (StepSkippedByHuman, ErrorCategory.SKIPPED, ExitCode.TEST_FAILURES),
    ],
)
def test_every_error_says_what_it_means(
    error: type[SgautoError], category: ErrorCategory, exit_code: ExitCode
) -> None:
    assert issubclass(error, SgautoError)
    assert error.category is category
    assert error.exit_code is exit_code


def test_a_result_failure_is_never_an_infra_error() -> None:
    # The agent may heal infra errors only; a failed step result must never look healable.
    assert not issubclass(ResultNotMetError, InfraError)
    assert not issubclass(AppBehaviourError, InfraError)


def test_error_codes_are_unique() -> None:
    errors = [getattr(core, n) for n in core.__all__ if n.endswith(("Error", "Human"))]
    codes = [e.code for e in errors]
    assert len(codes) == len(set(codes))


def test_statuses_that_count_as_pass() -> None:
    passing = {s for s in ResultStatus if s.counts_as_pass}
    assert passing == {ResultStatus.PASSED, ResultStatus.HEALED}  # no known bugs (D-58)


def test_confidence_icons() -> None:
    assert [c.icon for c in Confidence] == ["🟢", "🟡", "🔴"]


def test_public_api_names_exist() -> None:
    for name in core.__all__:
        assert hasattr(core, name), name
