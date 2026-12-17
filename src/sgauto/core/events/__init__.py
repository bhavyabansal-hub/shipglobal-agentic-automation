"""AGENT HOOK H6. Typed event bus: RunStarted ... RunFinished (step, locator, popup, help desk, human
and safety events). Every event has run id, test id, step, actor, time. A subscriber error never
breaks a run.
"""

from sgauto.core.events.events import (
    ActionUnverified,
    Event,
    EventBus,
    HealRejected,
    HumanAnswered,
    HumanAsked,
    LocatorFallback,
    PopupAppeared,
    RunFinished,
    RunStarted,
    SafetyViolation,
    StepFailed,
    StepHealed,
    StepPassed,
    StepStarted,
    TestFinished,
    TestStarted,
    TroubleRaised,
    TroubleResolved,
    bus,
    reset_bus,
)

__all__ = [
    "ActionUnverified",
    "Event",
    "EventBus",
    "HealRejected",
    "HumanAnswered",
    "HumanAsked",
    "LocatorFallback",
    "PopupAppeared",
    "RunFinished",
    "RunStarted",
    "SafetyViolation",
    "StepFailed",
    "StepHealed",
    "StepPassed",
    "StepStarted",
    "TestFinished",
    "TestStarted",
    "TroubleRaised",
    "TroubleResolved",
    "bus",
    "reset_bus",
]
