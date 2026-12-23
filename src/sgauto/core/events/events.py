"""AGENT HOOK H6: typed events and the event bus (agent-hooks.md H6).

Every event carries run id, test id, step, actor and time. Subscribers (reporters, TCMS live
publisher, agent coordinator) get them in order. A subscriber that fails is logged and skipped:
it can never break a run.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, fields, replace
from datetime import UTC, datetime
from enum import Enum
from typing import Any

from sgauto.core.constants import Confidence, ExitCode, Level, ResultStatus

log = logging.getLogger("sgauto.core.events")


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, kw_only=True)
class Event:
    run_id: str
    test_id: str | None = None
    step: str | None = None
    actor: str | None = None
    at: datetime = field(default_factory=_now)

    @property
    def name(self) -> str:
        return type(self).__name__

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready (for jsonl files and the TCMS live publisher)."""
        data = asdict(self)
        data["at"] = self.at.isoformat()
        return {"event": self.name, **data}


# --- run and test ---------------------------------------------------------------------------------
@dataclass(frozen=True, kw_only=True)
class RunStarted(Event):
    suite: str | None = None


@dataclass(frozen=True, kw_only=True)
class RunFinished(Event):
    exit_code: ExitCode  # required: a run end never says "success" by default


@dataclass(frozen=True, kw_only=True)
class TestStarted(Event):
    __test__ = False  # not a pytest class


@dataclass(frozen=True, kw_only=True)
class TestFinished(Event):
    __test__ = False
    status: ResultStatus | None = None


# --- steps ---------------------------------------------------------------------------------------
@dataclass(frozen=True, kw_only=True)
class StepStarted(Event):
    pass


@dataclass(frozen=True, kw_only=True)
class StepPassed(Event):
    duration_ms: int = 0


@dataclass(frozen=True, kw_only=True)
class StepFailed(Event):
    error_code: str = ""
    message: str = ""


@dataclass(frozen=True, kw_only=True)
class StepHealed(Event):
    level: Level | None = None  # L1 memory / L2 Claude / L3 human
    confidence: Confidence | None = None
    element: str = ""  # element key, when an element was healed


# --- page and locator signals ----------------------------------------------------------------------
@dataclass(frozen=True, kw_only=True)
class LocatorFallback(Event):
    element: str = ""
    strategy: str = ""  # which fallback strategy matched (drift)


@dataclass(frozen=True, kw_only=True)
class ActionUnverified(Event):
    element: str = ""
    expected: str = ""


@dataclass(frozen=True, kw_only=True)
class PopupAppeared(Event):
    popup: str = ""
    handled: bool = False


# --- help desk and human ------------------------------------------------------------------------
@dataclass(frozen=True, kw_only=True)
class TroubleRaised(Event):
    error_code: str = ""
    message: str = ""


@dataclass(frozen=True, kw_only=True)
class TroubleResolved(Event):
    resolution: str = ""
    level: str = ""


@dataclass(frozen=True, kw_only=True)
class HealRejected(Event):
    reason: str = ""


@dataclass(frozen=True, kw_only=True)
class HumanAsked(Event):
    question: str = ""


@dataclass(frozen=True, kw_only=True)
class HumanAnswered(Event):
    answer: str = ""


@dataclass(frozen=True, kw_only=True)
class SafetyViolation(Event):
    message: str = ""


Handler = Callable[[Event], None]


class EventBus:
    """Synchronous, in-process. Handlers run in subscribe order; their errors are contained."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subs: list[tuple[Handler, tuple[type[Event], ...]]] = []
        self.errors = 0  # how many handler errors were contained (for reports)

    def subscribe(self, handler: Handler, *types: type[Event]) -> Callable[[], None]:
        """Call `handler` for the given event types (none = all). Returns an unsubscribe function."""
        entry = (handler, types or (Event,))
        with self._lock:
            self._subs.append(entry)

        def unsubscribe() -> None:
            with self._lock:
                if entry in self._subs:
                    self._subs.remove(entry)

        return unsubscribe

    def publish(self, event: Event) -> None:
        """Every text field is redacted first: no producer can leak a secret by forgetting."""
        event = _redacted(event)
        with self._lock:
            subs = list(self._subs)  # a handler may (un)subscribe while we deliver
        for handler, types in subs:
            if not isinstance(event, types):
                continue
            try:
                handler(event)
            except Exception:
                self.errors += 1
                log.exception("event subscriber %r failed on %s (run continues)", handler, event.name)


_IDS = frozenset({"run_id", "test_id", "actor"})  # join events, run folders and TCMS: never rewritten


def _redacted(event: Event) -> Event:
    """The event with every free-text field redacted (secrets from .env / root.yaml / login
    tokens). Ids and enum values are never rewritten (a secret may be a piece of an id)."""
    # imported here: observe publishes events, so a top-level import would be a cycle
    from sgauto.core.observe import redact  # noqa: PLC0415

    texts = {
        f.name: v
        for f in fields(event)
        if f.name not in _IDS and isinstance(v := getattr(event, f.name), str) and not isinstance(v, Enum)
    }
    clean: dict[str, Any] = {name: redact(v) for name, v in texts.items()}
    return replace(event, **clean) if clean != texts else event


_bus = EventBus()


def bus() -> EventBus:
    """The process-wide event bus."""
    return _bus


def reset_bus() -> None:
    """A fresh bus (tests only)."""
    global _bus  # noqa: PLW0603 - process-wide by design
    _bus = EventBus()
