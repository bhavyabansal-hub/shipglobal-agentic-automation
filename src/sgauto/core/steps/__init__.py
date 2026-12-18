"""AGENT HOOK H1. @step(does, needs, result, effect, skill) for page/flow methods. needs and
result are executable checks (on_page, has_text, visible ...); result is required. Failing checks go
to the help desk (H3).
"""

from sgauto.core.steps.checks import (
    AllOf,
    AnyOf,
    Check,
    CheckResult,
    Not,
    count_is,
    dialog_closed,
    dialog_open,
    enabled,
    has_attribute,
    has_text,
    has_value,
    hidden,
    on_page,
    toast_shown,
    url_matches,
    visible,
)
from sgauto.core.steps.step import StepFunction, StepSpec, step

__all__ = [
    "AllOf",
    "AnyOf",
    "Check",
    "CheckResult",
    "Not",
    "StepFunction",
    "StepSpec",
    "count_is",
    "dialog_closed",
    "dialog_open",
    "enabled",
    "has_attribute",
    "has_text",
    "has_value",
    "hidden",
    "on_page",
    "step",
    "toast_shown",
    "url_matches",
    "visible",
]
