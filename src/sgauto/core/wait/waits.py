"""The ONLY place that waits (ruff bans time.sleep everywhere else).

`poll_until()`: ask again and again until the answer is there or the time is up.
`wait_for_cron()`: the one long wait, until the app's cron has run (every 5 minutes on staging).
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sgauto.core.constants import S_PER_MIN
from sgauto.core.errors import WaitTimeoutError

_MAX_CRON_MINUTES = 60


def poll_until[T](
    check: Callable[[], T | None],
    *,
    timeout_s: float,
    interval_s: float = 0.5,
    message: str,
    retry_on: tuple[type[Exception], ...] = (),
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Call `check` until it returns something TRUTHY; return that value.

    None, False, 0, "" and empty lists all mean "not yet". To wait for a zero or an empty result,
    make the check say so: `poll_until(lambda: model.pending_count(v) == 0, ...)`.

    `message` says what we waited for ("service 7 is live in the DB"); it is in the error.
    Exceptions listed in `retry_on` count as "not yet"; any other exception stops at once.
    """
    if timeout_s <= 0 or interval_s <= 0:
        raise ValueError("timeout_s and interval_s must be positive")
    deadline = clock() + timeout_s
    tries = 0
    last_error: Exception | None = None
    while True:
        tries += 1
        try:
            value = check()
            if value:
                return value
            last_error = None
        except retry_on as exc:
            last_error = exc
        remaining = deadline - clock()
        if remaining <= 0:
            detail = f"; last error: {last_error!r}" if last_error else ""
            raise WaitTimeoutError(f"timed out after {timeout_s:g}s ({tries} tries): {message}{detail}")
        sleep(min(interval_s, remaining))


def next_cron_slot(now: datetime, every_min: int = 5) -> datetime:
    """The next moment the cron runs (:00, :05, :10 ... for every_min=5), strictly after `now`."""
    if not 1 <= every_min <= _MAX_CRON_MINUTES or _MAX_CRON_MINUTES % every_min:
        raise ValueError("every_min must divide 60 (1, 2, 3, 4, 5, 6, 10, 12, 15, 20, 30, 60)")
    step = every_min * S_PER_MIN
    epoch = now.astimezone(UTC).timestamp()
    slot = math.floor(epoch / step) * step + step
    return datetime.fromtimestamp(slot, UTC)


def wait_for_cron(
    *,
    every_min: int = 5,
    buffer_s: float = 30,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    sleep: Callable[[float], None] = time.sleep,
) -> datetime:
    """Wait until the next cron slot + `buffer_s` (time for the job to finish). Returns the slot."""
    slot = next_cron_slot(now(), every_min)
    until = slot + timedelta(seconds=buffer_s)
    remaining = (until - now()).total_seconds()
    if remaining > 0:
        sleep(remaining)
    return slot
