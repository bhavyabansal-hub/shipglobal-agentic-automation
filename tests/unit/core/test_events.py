"""Event bus (H6): typed events, ordered delivery, filtering, and failing subscribers never break a run."""

from __future__ import annotations

import json
import logging

import pytest

from sgauto.core.events import (
    Event,
    EventBus,
    LocatorFallback,
    StepFailed,
    StepPassed,
    StepStarted,
    bus,
)


def test_events_carry_run_test_step_actor_and_time() -> None:
    event = StepFailed(run_id="r1", test_id="t1", step="Publish", actor="admin", error_code="SG101")
    data = event.to_dict()
    assert data["event"] == "StepFailed"
    assert {data["run_id"], data["test_id"], data["step"], data["actor"]} == {"r1", "t1", "Publish", "admin"}
    assert data["at"].endswith("+00:00")  # UTC
    json.dumps(data)  # ready for jsonl / TCMS


def test_events_cannot_be_changed_after_creation() -> None:
    event = StepStarted(run_id="r1")
    with pytest.raises(AttributeError):
        event.step = "x"  # type: ignore[misc]


def test_handlers_get_events_in_order_and_can_filter_by_type() -> None:
    b = EventBus()
    everything: list[str] = []
    only_steps: list[str] = []
    b.subscribe(lambda e: everything.append(e.name))
    b.subscribe(lambda e: only_steps.append(e.name), StepStarted, StepPassed)
    for event in (StepStarted(run_id="r"), LocatorFallback(run_id="r"), StepPassed(run_id="r")):
        b.publish(event)
    assert everything == ["StepStarted", "LocatorFallback", "StepPassed"]
    assert only_steps == ["StepStarted", "StepPassed"]


def test_a_failing_subscriber_never_breaks_the_run(caplog: pytest.LogCaptureFixture) -> None:
    b = EventBus()
    received: list[Event] = []

    def broken(_: Event) -> None:
        raise RuntimeError("reporter crashed")

    b.subscribe(broken)
    b.subscribe(received.append)
    with caplog.at_level(logging.ERROR, logger="sgauto.core.events"):
        b.publish(StepStarted(run_id="r"))  # must not raise
    assert len(received) == 1
    assert b.errors == 1
    assert "run continues" in caplog.text


def test_unsubscribe_stops_delivery() -> None:
    b = EventBus()
    got: list[Event] = []
    stop = b.subscribe(got.append)
    b.publish(StepStarted(run_id="r"))
    stop()
    stop()  # twice is harmless
    b.publish(StepStarted(run_id="r"))
    assert len(got) == 1


def test_there_is_one_bus_per_process() -> None:
    assert bus() is bus()
