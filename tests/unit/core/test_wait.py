"""poll_until() and wait_for_cron(), with a fake clock (the tests never really sleep)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest

from sgauto.core.errors import WaitTimeoutError
from sgauto.core.wait import next_cron_slot, poll_until, wait_for_cron


class FakeTime:
    def __init__(self) -> None:
        self.now = 0.0
        self.slept: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def test_returns_the_value_as_soon_as_it_is_there() -> None:
    t = FakeTime()
    answers = iter([None, None, {"status": "live"}])
    value = poll_until(lambda: next(answers), timeout_s=10, message="live", clock=t.clock, sleep=t.sleep)
    assert value == {"status": "live"}
    assert t.slept == [0.5, 0.5]


def test_times_out_with_a_clear_message() -> None:
    t = FakeTime()
    with pytest.raises(WaitTimeoutError, match=r"timed out after 2s \(5 tries\): service 7 is live"):
        poll_until(lambda: None, timeout_s=2, message="service 7 is live", clock=t.clock, sleep=t.sleep)
    assert t.now == pytest.approx(2.0)  # never waits past the timeout


def test_listed_errors_mean_not_yet_others_stop_at_once() -> None:
    t = FakeTime()
    calls = iter([LookupError("row not there yet"), "ok"])

    def check() -> str:
        item = next(calls)
        if isinstance(item, Exception):
            raise item
        return item

    assert (
        poll_until(check, timeout_s=5, message="x", retry_on=(LookupError,), clock=t.clock, sleep=t.sleep)
        == "ok"
    )

    def broken() -> None:
        raise RuntimeError("bug")

    with pytest.raises(RuntimeError, match="bug"):
        poll_until(broken, timeout_s=5, message="x", retry_on=(LookupError,), clock=t.clock, sleep=t.sleep)


def test_timeout_mentions_the_last_error() -> None:
    t = FakeTime()

    def check() -> None:
        raise LookupError("no row")

    with pytest.raises(WaitTimeoutError, match="last error: LookupError"):
        poll_until(check, timeout_s=1, message="x", retry_on=(LookupError,), clock=t.clock, sleep=t.sleep)


def test_zero_means_not_yet_so_ask_for_the_condition_instead() -> None:
    t = FakeTime()
    counts = iter([2, 1, 0])
    assert poll_until(
        lambda: next(counts) == 0, timeout_s=5, message="no pending", clock=t.clock, sleep=t.sleep
    )


@pytest.mark.parametrize(("timeout", "interval"), [(0, 1), (5, 0), (-1, 1)])
def test_bad_wait_settings_are_refused(timeout: float, interval: float) -> None:
    with pytest.raises(ValueError, match="positive"):
        poll_until(lambda: 1, timeout_s=timeout, interval_s=interval, message="x")


@pytest.mark.parametrize(
    ("now", "slot"),
    [
        (datetime(2026, 12, 16, 10, 2, 13, tzinfo=UTC), datetime(2026, 12, 16, 10, 5, tzinfo=UTC)),
        (datetime(2026, 12, 16, 10, 5, 0, tzinfo=UTC), datetime(2026, 12, 16, 10, 10, tzinfo=UTC)),
        (datetime(2026, 12, 16, 23, 58, tzinfo=UTC), datetime(2026, 12, 17, 0, 0, tzinfo=UTC)),
    ],
)
def test_next_cron_slot(now: datetime, slot: datetime) -> None:
    assert next_cron_slot(now) == slot


def test_cron_slots_line_up_in_india_time_too() -> None:
    ist = timezone(timedelta(hours=5, minutes=30))
    slot = next_cron_slot(datetime(2026, 12, 16, 15, 31, tzinfo=ist))
    assert slot.astimezone(ist).minute == 35  # IST :35, the app's own 5-minute slot


def test_wait_for_cron_sleeps_until_slot_plus_buffer() -> None:
    slept: list[float] = []
    now = datetime(2026, 12, 16, 10, 2, 0, tzinfo=UTC)
    slot = wait_for_cron(buffer_s=30, now=lambda: now, sleep=slept.append)
    assert slot == datetime(2026, 12, 16, 10, 5, tzinfo=UTC)
    assert slept == [210.0]  # 3 min to the slot + 30 s buffer


def test_cron_interval_must_divide_an_hour() -> None:
    with pytest.raises(ValueError, match="divide 60"):
        next_cron_slot(datetime.now(UTC), every_min=7)
