"""Accounts per actor and the leased account pool (actors-and-sessions.md §4, D-42).

A pooled account (vendors) is LEASED: one test at a time. Lease = an OS lock on a file
(`.locks/<actor>/<key>.lock`), safe across pytest-xdist workers on one machine and released by the
OS when a process ends, even after a crash. Jenkins shards on
different machines get separate slices of the pool (SG_SHARD), so they never share an account.
"""

from __future__ import annotations

import contextlib
import hashlib
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from pydantic import SecretStr

from sgauto.core.config.loader import Settings
from sgauto.core.errors import ConfigError, PreconditionError, WaitTimeoutError
from sgauto.core.utils.file_lock import FileLock
from sgauto.core.wait import poll_until

_KEY_LEN = 12  # hex digits of an account's hashed key (lock and saved-login file names)


@dataclass(frozen=True)
class Account:
    user: str
    password: SecretStr

    def __repr__(self) -> str:  # the user name is personal data: never printed whole
        return f"Account({self.key})"

    @property
    def key(self) -> str:
        """A stable, non-personal id for file names and logs."""
        return hashlib.sha256(self.user.encode()).hexdigest()[:_KEY_LEN]


def accounts_for(actor: str, s: Settings) -> list[Account]:
    """The account(s) of an actor from config/root.yaml (D-56), sliced for this shard when
    pooled. An account not filled in yet -> ConfigError naming the actor (never the email)."""
    if actor not in s.actors.actors:
        raise ConfigError(f"unknown actor '{actor}' (see config/root.yaml)")
    cfg = s.actors.actors[actor]
    if any(not a.email.strip() or not a.password.get_secret_value() for a in cfg.accounts):
        raise ConfigError(f"actor '{actor}': an account email or password is not filled in config/root.yaml")
    users = [Account(a.email.strip(), SecretStr(a.password.get_secret_value())) for a in cfg.accounts]
    if not cfg.lease:
        return users
    index, count = s.shard
    mine = users[index - 1 :: count]
    if not mine:
        raise ConfigError(f"actor '{actor}' has no account for shard {index}/{count} (add more to its pool)")
    return mine


class AccountPool:
    def __init__(self, accounts: list[Account], lock_dir: Path, *, wait_s: float, poll_s: float):
        if not accounts:
            raise ConfigError("an account pool needs at least one account")
        self._accounts = accounts
        self._dir = lock_dir
        self._wait_s = wait_s
        self._poll_s = poll_s
        self._held: dict[str, FileLock] = {}
        self._lock = threading.Lock()

    def _try(self, account: Account) -> bool:
        with self._lock:
            if account.key in self._held:
                return False
        lock = FileLock(self._dir / f"{account.key}.lock")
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
            return poll_until(free, timeout_s=self._wait_s, interval_s=self._poll_s, message="a free account")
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
