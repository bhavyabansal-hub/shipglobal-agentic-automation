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


def test_every_event_text_is_redacted_before_any_subscriber_sees_it() -> None:
    """Events go to jsonl files, reports and the TCMS live publisher: no producer can leak a
    secret by forgetting to redact (an `expect=` text may name an account)."""
    from sgauto.core.events import ActionUnverified  # noqa: PLC0415
    from sgauto.core.observe import add_secret  # noqa: PLC0415

    account = "ops.lead@acme-test.com"
    assert add_secret(account)
    b = EventBus()
    seen: list[Event] = []
    b.subscribe(seen.append)
    b.publish(
        ActionUnverified(run_id="r1", step=f"Log in {account}", element="#who", expected=f"Welcome {account}")
    )
    data = json.dumps(seen[0].to_dict())
    assert account not in data
    assert "Welcome [secret]" in data and "#who" in data  # everything else is kept
    assert isinstance(seen[0], ActionUnverified)


def test_fixed_event_values_are_enums_and_a_run_end_needs_its_exit_code() -> None:
    """Checklist 10: a status, level, confidence or exit code is never a bare string / number, and
    a RunFinished built without its exit code can never say "success" by default."""
    from sgauto.core.constants import Confidence, ExitCode, Level, ResultStatus  # noqa: PLC0415
    from sgauto.core.events import RunFinished, StepHealed, TestFinished  # noqa: PLC0415

    with pytest.raises(TypeError):
        RunFinished(run_id="r1")  # type: ignore[call-arg]
    assert RunFinished(run_id="r1", exit_code=ExitCode.SAFETY_VIOLATION).to_dict()["exit_code"] == 3
    hints = {
        (cls.__name__, name): str(hint)
        for cls in (RunFinished, TestFinished, StepHealed)
        for name, hint in cls.__annotations__.items()
    }
    assert hints[("RunFinished", "exit_code")] == "ExitCode"
    assert hints[("TestFinished", "status")] == "ResultStatus | None"
    assert hints[("StepHealed", "level")] == "Level | None"
    assert hints[("StepHealed", "confidence")] == "Confidence | None"
    assert {Confidence, Level, ResultStatus}  # the enums the hints name


def test_redaction_never_touches_ids_or_enum_values() -> None:
    """Ids join events, run folders and TCMS: never rewritten, even when a secret happens to be a
    piece of them (a 6-digit password inside a run id's time). Enum fields stay enums."""
    from sgauto.core.constants import Level, ResultStatus  # noqa: PLC0415
    from sgauto.core.events import StepHealed, TestFinished  # noqa: PLC0415
    from sgauto.core.observe import add_secret  # noqa: PLC0415

    assert add_secret("123456")
    b = EventBus()
    seen: list[Event] = []
    b.subscribe(seen.append)
    run, test = "20261221-123456-ab12", "tests/ui/test_x.py::test_y[123456]"
    b.publish(TestFinished(run_id=run, test_id=test, actor="admin_primary", status=ResultStatus.FAILED))
    b.publish(StepHealed(run_id=run, step="code 123456", level=Level.L1, element="x"))
    finished, healed = seen
    assert (finished.run_id, finished.test_id, finished.actor) == (run, test, "admin_primary")
    assert finished.status is ResultStatus.FAILED  # type: ignore[attr-defined]
    assert healed.level is Level.L1 and healed.step == "code [secret]"  # type: ignore[attr-defined]
