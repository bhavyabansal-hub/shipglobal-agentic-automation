"""Read-only database access: `Database` (runs checked queries), `Row` (typed result) and `DbModel`
(base class of every table model in domain/db/models). One `Database` per worker process.
"""

from __future__ import annotations

import atexit
import logging
import os
import re
import threading
import time
from typing import Any, TypeVar

import pymysql
from pydantic import BaseModel, ConfigDict, ValidationError

from sgauto.core.config.loader import settings
from sgauto.core.config.models import DbLimits, DbSettings
from sgauto.core.constants import ms
from sgauto.core.db.pool import Factory, Pool, mysql_factory
from sgauto.core.db.query import check_query, short
from sgauto.core.errors import ConfigError, DbError, SafetyViolationError

log = logging.getLogger("sgauto.core.db")

# MySQL "max_execution_time exceeded" / MariaDB "max_statement_time exceeded"
_TIMEOUT_CODES = {3024, 1969}


class Row(BaseModel):
    """A typed result row. Fields = the SELECTed columns (status columns typed as enums)."""

    model_config = ConfigDict(extra="forbid", frozen=True)


R = TypeVar("R", bound=Row)


_SHOW_GRANTS = "SHOW GRANTS"
_GRANT = re.compile(r"^GRANT (?P<rights>.+?) ON .*?(?P<option>WITH GRANT OPTION)?\s*$", re.IGNORECASE)
_COLUMNS = re.compile(r"\s*\([^)]*\)")  # column-level rights: SELECT (`id`, `name`)
_SELECT_ONLY = frozenset({"SELECT", "USAGE"})  # USAGE = no right at all
_ROLE = "a role (its rights unknown)"
_GRANT_OPTION = "GRANT OPTION"


def _privileges(rights: str) -> list[str]:
    return [p.strip().upper() for p in _COLUMNS.sub("", rights).split(",") if p.strip()]


class Database:
    def __init__(self, cfg: DbSettings, limits: DbLimits, factory: Factory | None = None):
        self.cfg = cfg
        self.limits = limits
        self.pool = Pool(factory or mysql_factory(cfg, limits), limits)

    def _run(self, sql: str, params: tuple[Any, ...]) -> list[dict[str, Any]]:
        check_query(sql, params, self.limits.max_rows)
        started = time.monotonic()
        try:
            with self.pool.connection() as conn, conn.cursor() as cur:
                cur.execute(sql, params)  # always a tuple: %% means % in every query
                rows = list(cur.fetchall())
        except pymysql.err.Error as exc:
            code = exc.args[0] if exc.args else None
            if code in _TIMEOUT_CODES:
                raise DbError(f"query stopped after {self.limits.query_timeout_s}s: {short(sql)}") from exc
            raise DbError(f"database error {code}: {short(sql)}") from exc
        log.debug("db %d row(s) in %.0f ms: %s", len(rows), ms(time.monotonic() - started), short(sql))
        return rows

    @staticmethod
    def _typed(data: dict[str, Any], row: type[R], sql: str) -> R:
        try:
            return row(**data)
        except ValidationError as exc:
            reason = exc.errors()[0]["msg"]
            raise DbError(f"row does not match {row.__name__}: {reason} ({short(sql)})") from exc

    def fetch_one(self, sql: str, params: tuple[Any, ...] = (), *, row: type[R]) -> R | None:
        rows = self._run(sql, params)
        return self._typed(rows[0], row, sql) if rows else None

    def fetch_all(self, sql: str, params: tuple[Any, ...] = (), *, row: type[R]) -> list[R]:
        return [self._typed(r, row, sql) for r in self._run(sql, params)]

    def fetch_value(self, sql: str, params: tuple[Any, ...] = ()) -> Any:
        """First column of the first row (e.g. a COUNT), or None."""
        rows = self._run(sql, params)
        return next(iter(rows[0].values()), None) if rows else None

    def check_read_only(self) -> None:
        """Preflight: connects (every connection is proven read-only) and checks the schema name."""
        name = self.fetch_value("SELECT DATABASE() LIMIT 1")
        if name != self.cfg.name:
            raise SafetyViolationError(f"connected to schema '{name}', expected '{self.cfg.name}'")

    def extra_grants(self) -> list[str]:
        """Doctor: the DB user's rights beyond SELECT (from SHOW GRANTS), as privilege names only:
        a grant line is never returned or logged (MariaDB prints the password hash in it). A role
        or other grant with no `ON` cannot be told and is named as such, never taken as safe."""
        try:
            with self.pool.connection() as conn, conn.cursor() as cur:
                cur.execute(_SHOW_GRANTS)
                lines = [str(next(iter(row.values()), "")) for row in cur.fetchall()]
        except pymysql.err.Error as exc:
            code = exc.args[0] if exc.args else None
            raise DbError(f"the DB user's grants could not be read (error {code})") from exc
        extra: list[str] = []
        for line in lines:
            found = _GRANT.match(line)
            rights = _privileges(found["rights"]) if found else [_ROLE]
            if found and found["option"]:
                rights.append(_GRANT_OPTION)
            extra += [r for r in rights if r not in _SELECT_ONLY and r not in extra]
        return extra

    def close(self) -> None:
        self.pool.close()


class DbModel:
    """Base of every table model. SQL lives in class constants with %s params (db-access.md §3)."""

    def __init__(self, db: Database | None = None):
        self._db = db or database()

    def fetch_one(self, sql: str, params: tuple[Any, ...] = (), *, row: type[R]) -> R | None:
        return self._db.fetch_one(sql, params, row=row)

    def fetch_all(self, sql: str, params: tuple[Any, ...] = (), *, row: type[R]) -> list[R]:
        return self._db.fetch_all(sql, params, row=row)

    def fetch_value(self, sql: str, params: tuple[Any, ...] = ()) -> Any:
        return self._db.fetch_value(sql, params)


_lock = threading.Lock()
_current: tuple[int, Database] | None = None
_exit_hook = [False]


def database() -> Database:
    """The worker's ONE Database (singleton per process), created on first use from settings().

    Lazy: a worker that never asks the DB opens no connection. At most `defaults.db.pool_size`
    connections per worker, so the whole run uses at most workers x pool_size. Closed by
    `close_database()` at the end of every pytest session (tests/conftest.py, each xdist worker)
    and, as a safety net, automatically at process exit.
    """
    global _current  # noqa: PLW0603 - one instance per process by design
    with _lock:
        if _current is None or _current[0] != os.getpid():
            s = settings()
            if s.db is None:
                raise ConfigError("database is not configured: set DB_HOST, DB_USER and DB_PASSWORD in .env")
            _current = (os.getpid(), Database(s.db, s.root.defaults.db))
            if not _exit_hook[0]:  # safety net: connections close when the process ends
                atexit.register(close_database)
                _exit_hook[0] = True
        return _current[1]


def close_database() -> None:
    """Close this worker's connections (worker teardown)."""
    global _current  # noqa: PLW0603
    with _lock:
        if _current is not None and _current[0] == os.getpid():
            _current[1].close()
        _current = None
