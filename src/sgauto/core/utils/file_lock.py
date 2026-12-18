"""An OS lock on a file, shared by everything that must not run at the same time across processes
(vendor account leases, the bug register). Released by the OS when a process ends, even after a
crash: no stale locks."""

from __future__ import annotations

import contextlib
import os
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

from sgauto.core.config.loader import settings
from sgauto.core.constants import OWNER_ONLY, seconds
from sgauto.core.errors import WaitTimeoutError
from sgauto.core.wait import poll_until


class FileLock:
    """An OS lock on a file, held while the file stays open. The OS releases it when the process
    ends, even after a crash, so there are no stale locks and no clean-up races. The lock files
    themselves are never deleted."""

    def __init__(self, path: Path):
        self.path = path
        self._fd: int | None = None

    def try_acquire(self) -> bool:
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, OWNER_ONLY)
        try:
            if sys.platform == "win32":
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:  # held by another process (or another lease in this one)
            os.close(fd)
            return False
        self._fd = fd
        return True

    def release(self) -> None:
        fd, self._fd = self._fd, None
        if fd is None:
            return
        try:
            if sys.platform == "win32":
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


@contextlib.contextmanager
def held(path: Path, *, wait_s: float, what: str) -> Iterator[None]:
    """Hold the lock on `path` for the block, waiting up to `wait_s` for another holder."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = FileLock(path)
    poll_s = seconds(settings().timing.file_poll)
    try:
        poll_until(lock.try_acquire, timeout_s=wait_s, interval_s=poll_s, message=f"{what} is locked")
    except WaitTimeoutError as exc:
        raise WaitTimeoutError(f"{what} stayed locked for {wait_s}s (another run writing?)") from exc
    try:
        yield
    finally:
        lock.release()


def while_busy[T](action: Callable[[], T], *, what: str) -> T:
    """Windows refuses to replace or open a file another process (a worker, OneDrive, an
    antivirus, a previewer) holds at that instant (PermissionError): try again for a moment
    (`timing_ms.file_busy`) instead of failing."""

    def attempt() -> tuple[T]:
        return (action(),)

    return poll_until(
        attempt,
        timeout_s=seconds(settings().timing.file_busy),
        interval_s=seconds(settings().timing.file_poll),
        message=f"{what} busy",
        retry_on=(PermissionError,),
    )[0]


def replace_file(tmp: Path, target: Path) -> None:
    """Atomic: `tmp` (fully written) replaces `target`, so no reader ever sees half a file."""
    while_busy(lambda: tmp.replace(target), what=target.name)
