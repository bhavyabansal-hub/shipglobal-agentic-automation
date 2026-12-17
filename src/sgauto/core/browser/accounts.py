"""Accounts per actor and the leased account pool (actors-and-sessions.md §4, D-42).

A pooled account (vendors) is LEASED: one test at a time. Lease = an OS lock on a file
(`.locks/<actor>/<key>.lock`), safe across pytest-xdist workers on one machine and released by the
OS when a process ends, even after a crash. Jenkins shards on
different machines get separate slices of the pool (SG_SHARD), so they never share an account.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import sys
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from pydantic import SecretStr

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

from sgauto.core.config import env
from sgauto.core.config.loader import Settings
from sgauto.core.errors import ConfigError, PreconditionError, WaitTimeoutError
from sgauto.core.wait import poll_until


@dataclass(frozen=True)
class Account:
    user: str
    password: SecretStr

    def __repr__(self) -> str:  # the user name is personal data: never printed whole
        return f"Account({self.key})"

    @property
    def key(self) -> str:
        """A stable, non-personal id for file names and logs."""
        return hashlib.sha256(self.user.encode()).hexdigest()[:12]


def accounts_for(actor: str, s: Settings) -> list[Account]:
    """The account(s) of an actor from .env, sliced for this shard when pooled."""
    if actor not in s.actors.actors:
        raise ConfigError(f"unknown actor '{actor}' (see config/actors.yaml)")
    cfg = s.actors.actors[actor]
    password = SecretStr(env.require(cfg.password_env))
    if cfg.user_env is not None:
        return [Account(env.require(cfg.user_env), password)]
    assert cfg.pool_env is not None
    users = [u.strip() for u in env.require(cfg.pool_env).split(",") if u.strip()]
    index, count = s.shard
    mine = users[index - 1 :: count]
    if not mine:
        raise ConfigError(f"{cfg.pool_env} has no account for shard {index}/{count}")
    return [Account(u, password) for u in mine]


class _FileLock:
    """An OS lock on a file, held while the file stays open. The OS releases it when the process
    ends, even after a crash, so there are no stale locks and no clean-up races. The lock files
    themselves are never deleted."""

    def __init__(self, path: Path):
        self.path = path
        self._fd: int | None = None

    def try_acquire(self) -> bool:
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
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


class AccountPool:
    def __init__(self, accounts: list[Account], lock_dir: Path, *, wait_s: float):
        if not accounts:
            raise ConfigError("an account pool needs at least one account")
        self._accounts = accounts
        self._dir = lock_dir
        self._wait_s = wait_s
        self._held: dict[str, _FileLock] = {}
        self._lock = threading.Lock()

    def _try(self, account: Account) -> bool:
        with self._lock:
            if account.key in self._held:
                return False
        lock = _FileLock(self._dir / f"{account.key}.lock")
        if not lock.try_acquire():
            return False
        with self._lock:
            self._held[account.key] = lock
        return True

    def acquire(self) -> Account:
        """Take a free account, waiting up to lease_wait_s."""
        self._dir.mkdir(parents=True, exist_ok=True)

        def free() -> Account | None:
            return next((a for a in self._accounts if self._try(a)), None)

        try:
            return poll_until(free, timeout_s=self._wait_s, interval_s=0.5, message="a free account")
        except WaitTimeoutError as exc:
            raise PreconditionError(
                f"no free account among {len(self._accounts)} within {self._wait_s:g}s "
                "(add more accounts or run fewer workers)"
            ) from exc

    def release(self, account: Account) -> None:
        with self._lock:
            lock = self._held.pop(account.key, None)
        if lock is not None:
            lock.release()

    def release_all(self) -> None:
        with self._lock:
            held, self._held = list(self._held.values()), {}
        for lock in held:
            lock.release()

    @contextlib.contextmanager
    def lease(self) -> Iterator[Account]:
        account = self.acquire()
        try:
            yield account
        finally:
            self.release(account)
