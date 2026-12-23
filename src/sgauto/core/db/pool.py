"""Connection pool, one per worker process (db-access.md §2, layer 2).

Every new connection is made read-only (`SET SESSION TRANSACTION READ ONLY`), gets a server-side
query time limit, and is then CHECKED to really be read-only before it is used. pymysql never has
multi-statements enabled, so one call = one statement.
"""

from __future__ import annotations

import logging
import os
import ssl
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from typing import Any, Literal, Protocol

import pymysql
import pymysql.cursors
from pymysql.constants import CLIENT

from sgauto.core.config.models import DbLimits, DbSettings
from sgauto.core.constants import ms
from sgauto.core.errors import DbError, SafetyViolationError

log = logging.getLogger("sgauto.core.db")

# MySQL 5.7+ / 8 (milliseconds) first, MariaDB (seconds) as fallback.
_HARD_STOP_S = 5  # the client stops a query this long after the server's own limit
_TIME_LIMITS = (
    "SET SESSION MAX_EXECUTION_TIME = {ms}",
    "SET SESSION max_statement_time = {s}",
)
_READ_ONLY_FLAGS = ("SELECT @@SESSION.transaction_read_only", "SELECT @@SESSION.tx_read_only")
# Errors after which a connection cannot be trusted any more.
BROKEN = (pymysql.err.OperationalError, pymysql.err.InterfaceError)


class Cursor(Protocol):
    def __enter__(self) -> Cursor: ...
    def __exit__(self, *exc: object) -> None: ...
    def execute(self, query: str, args: tuple[Any, ...] | None = None) -> int: ...
    def fetchone(self) -> dict[str, Any] | None: ...
    def fetchall(self) -> list[dict[str, Any]] | tuple[dict[str, Any], ...]: ...


class Connection(Protocol):
    def cursor(self) -> Cursor: ...
    def ping(self, reconnect: Literal[False]) -> object: ...
    def close(self) -> None: ...


Factory = Callable[[], Connection]


def tls_context(cfg: DbSettings) -> ssl.SSLContext | None:
    """DB_SSL=true means TLS is REQUIRED and the server certificate + host name are verified
    (system CAs, or DB_SSL_CA for a private CA). No silent fallback to plain text.
    root.yaml `db_verify_certificate: false` (D-60): still encrypted, the certificate not checked."""
    if not cfg.ssl:
        return None
    ctx = ssl.create_default_context(cafile=cfg.ssl_ca)
    ctx.check_hostname = cfg.ssl_verify  # first: CERT_NONE is refused while it is on
    ctx.verify_mode = ssl.CERT_REQUIRED if cfg.ssl_verify else ssl.CERT_NONE
    return ctx


def mysql_factory(cfg: DbSettings, limits: DbLimits) -> Factory:
    """Real pymysql connections. The password leaves its SecretStr only inside this call."""
    tls = tls_context(cfg)

    def connect() -> Connection:
        try:
            conn: Connection = pymysql.connect(
                host=cfg.host,
                port=cfg.port,
                user=cfg.user,
                password=cfg.password.get_secret_value(),
                database=cfg.name,
                charset="utf8mb4",
                cursorclass=pymysql.cursors.DictCursor,
                autocommit=True,
                client_flag=CLIENT.MULTI_RESULTS,  # never MULTI_STATEMENTS
                connect_timeout=limits.connect_timeout_s,
                read_timeout=limits.query_timeout_s + _HARD_STOP_S,  # if the server's own limit fails
                write_timeout=limits.query_timeout_s,
                ssl=tls,  # an SSLContext makes pymysql REQUIRE TLS
                ssl_disabled=tls is None,
            )
        except pymysql.err.Error as exc:
            code = exc.args[0] if exc.args else "?"
            raise DbError(f"cannot connect to the database at {cfg.host}:{cfg.port} (error {code})") from exc
        return conn

    return connect


def prepare(conn: Connection, limits: DbLimits) -> None:
    """Make a new connection read-only with a time limit, then prove it is read-only."""
    with conn.cursor() as cur:
        cur.execute("SET SESSION TRANSACTION READ ONLY")
        for statement in _TIME_LIMITS:
            try:
                cur.execute(statement.format(ms=int(ms(limits.query_timeout_s)), s=limits.query_timeout_s))
                break
            except pymysql.err.Error:
                continue
        else:
            log.warning("server has no query time limit; relying on the client read timeout")
        flag = None
        for query in _READ_ONLY_FLAGS:
            try:
                cur.execute(query)
            except pymysql.err.Error:
                continue
            row = cur.fetchone() or {}
            flag = next(iter(row.values()), None)
            break
    if str(flag) != "1":
        conn.close()
        raise SafetyViolationError("database session is not read-only; refusing to use it")


class Pool:
    """Small pool for ONE process. After a fork (new pid) it starts empty."""

    def __init__(self, factory: Factory, limits: DbLimits, clock: Callable[[], float] = time.monotonic):
        self._factory = factory
        self._limits = limits
        self._clock = clock
        self._lock = threading.Lock()
        self._pid = os.getpid()
        self._idle: list[tuple[Connection, float]] = []
        self._in_use = 0
        self.created = 0

    def _check_pid(self) -> None:
        if os.getpid() != self._pid:  # connections of the parent process are not ours
            self._pid, self._idle, self._in_use = os.getpid(), [], 0

    def _new(self) -> Connection:
        conn = self._factory()
        try:
            prepare(conn, self._limits)
        except BaseException:
            _close_quietly(conn)
            raise
        self.created += 1
        return conn

    def _take(self) -> Connection:
        with self._lock:
            self._check_pid()
            if not self._idle and self._in_use >= self._limits.pool_size:
                raise DbError(f"all {self._limits.pool_size} DB connections are busy (one not released?)")
            self._in_use += 1
            idle = self._idle.pop() if self._idle else None
        try:
            if idle is None:
                return self._new()
            conn, last_used = idle
            if self._clock() - last_used > self._limits.idle_s:
                try:
                    conn.ping(reconnect=False)
                except Exception:  # any failure means: replace it
                    _close_quietly(conn)
                    return self._new()
            return conn
        except BaseException:
            with self._lock:
                self._in_use -= 1
            raise

    def _give_back(self, conn: Connection, broken: bool) -> None:
        with self._lock:
            self._in_use -= 1
            if not broken:
                self._idle.append((conn, self._clock()))
        if broken:
            _close_quietly(conn)

    @contextmanager
    def connection(self) -> Iterator[Connection]:
        conn = self._take()
        broken = False
        try:
            yield conn
        except BROKEN:
            broken = True
            raise
        finally:
            self._give_back(conn, broken)

    def close(self) -> None:
        with self._lock:
            idle, self._idle = self._idle, []
        for conn, _ in idle:
            _close_quietly(conn)


def _close_quietly(conn: Connection) -> None:
    with suppress(Exception):  # closing a dead connection may fail; nothing to do
        conn.close()
