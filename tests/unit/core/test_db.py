"""Read-only DB engine, tested with a fake MySQL connection (no real database needed)."""

from __future__ import annotations

import enum
import importlib
import logging
import ssl
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pymysql
import pytest
from pydantic import SecretStr

from sgauto.core.config.loader import init_settings
from sgauto.core.config.models import DbLimits, DbSettings
from sgauto.core.db import Database, DbModel, Row, close_database, database
from sgauto.core.db import pool as pool_mod
from sgauto.core.errors import ConfigError, DbError, SafetyViolationError

db_mod = importlib.import_module("sgauto.core.db.database")  # the module, not the function
LIMITS = DbLimits(pool_size=2, connect_timeout_s=5, query_timeout_s=7, max_rows=100, idle_s=60)
CFG = DbSettings(host="db.staging", port=3306, name="qa_1", user="reader", password=SecretStr("pw"), ssl=True)


class FakeCursor:
    def __init__(self, conn: FakeConn):
        self.conn = conn
        self._rows: list[dict[str, Any]] = []

    def __enter__(self) -> FakeCursor:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def execute(self, query: str, args: tuple[Any, ...] | None = None) -> int:
        self.conn.executed.append((query, args))
        if self.conn.fail_on and self.conn.fail_on in query:
            raise self.conn.fail_with
        if "transaction_read_only" in query:
            self._rows = [{"flag": self.conn.read_only}]
        elif query.startswith("SELECT DATABASE()"):
            self._rows = [{"name": self.conn.schema}]
        else:
            self._rows = list(self.conn.rows)
        return len(self._rows)

    def fetchone(self) -> dict[str, Any] | None:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list[dict[str, Any]]:
        return self._rows


class FakeConn:
    def __init__(self, rows: list[dict[str, Any]] | None = None, read_only: int = 1, schema: str = "qa_1"):
        self.rows = rows or []
        self.read_only = read_only
        self.schema = schema
        self.executed: list[tuple[str, tuple[Any, ...] | None]] = []
        self.fail_on = ""
        self.fail_with: Exception = pymysql.err.OperationalError(2013, "lost connection")
        self.closed = False
        self.pings = 0
        self.ping_fails = False

    def cursor(self) -> FakeCursor:
        return FakeCursor(self)

    def ping(self, reconnect: bool = False) -> None:
        self.pings += 1
        if self.ping_fails:
            raise pymysql.err.OperationalError(2006, "gone away")

    def close(self) -> None:
        self.closed = True


class Factory:
    def __init__(self, make: Callable[[], FakeConn] = FakeConn):
        self.make = make
        self.made: list[FakeConn] = []

    def __call__(self) -> FakeConn:
        conn = self.make()
        self.made.append(conn)
        return conn


class Status(enum.StrEnum):
    LIVE = "live"
    DRAFT = "draft"


class ServiceRow(Row):
    id: int
    name: str
    status: Status


def make_db(rows: list[dict[str, Any]] | None = None, **conn: Any) -> tuple[Database, Factory]:
    factory = Factory(lambda: FakeConn(rows, **conn))
    return Database(CFG, LIMITS, factory=factory), factory


SQL_ONE = "SELECT id, name, status FROM service WHERE id = %s LIMIT 1"


# --- layer 2: every connection is read-only, with a time limit, and checked ------------------------


def test_new_connection_is_made_read_only_with_a_time_limit_and_checked() -> None:
    db, factory = make_db([{"id": 1, "name": "x", "status": "live"}])
    db.fetch_one(SQL_ONE, (1,), row=ServiceRow)
    sent = [q for q, _ in factory.made[0].executed]
    assert sent[:3] == [
        "SET SESSION TRANSACTION READ ONLY",
        "SET SESSION MAX_EXECUTION_TIME = 7000",
        "SELECT @@SESSION.transaction_read_only",
    ]


def test_connection_that_is_not_read_only_is_refused_and_closed() -> None:
    db, factory = make_db(read_only=0)
    with pytest.raises(SafetyViolationError, match="not read-only"):
        db.fetch_value("SELECT 1 LIMIT 1")
    assert factory.made[0].closed


def test_mariadb_time_limit_is_used_when_mysql_one_fails() -> None:
    def make() -> FakeConn:
        conn = FakeConn()
        conn.fail_on, conn.fail_with = "MAX_EXECUTION_TIME", pymysql.err.OperationalError(1193, "unknown")
        return conn

    db = Database(CFG, LIMITS, factory=(factory := Factory(make)))
    db.fetch_value("SELECT 1 LIMIT 1")
    assert "SET SESSION max_statement_time = 7" in [q for q, _ in factory.made[0].executed]


def test_real_connection_settings_never_allow_several_statements(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}
    monkeypatch.setattr(pool_mod.pymysql, "connect", lambda **kw: seen.update(kw) or FakeConn())
    pool_mod.mysql_factory(CFG, LIMITS)()
    assert not seen["client_flag"] & pymysql.constants.CLIENT.MULTI_STATEMENTS
    assert seen["autocommit"] is True
    assert seen["database"] == "qa_1"
    assert seen["read_timeout"] > LIMITS.query_timeout_s
    assert seen["ssl_disabled"] is False


def test_ssl_on_means_tls_required_and_verified() -> None:
    ctx = pool_mod.tls_context(CFG)
    assert ctx is not None
    assert ctx.verify_mode is ssl.CERT_REQUIRED
    assert ctx.check_hostname is True
    assert pool_mod.tls_context(CFG.model_copy(update={"ssl": False})) is None


def test_certificate_check_can_be_off_but_the_connection_stays_encrypted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D-60: staging MySQL has a self-made certificate. Not checked, never plain text."""
    seen: dict[str, Any] = {}

    def connect(**kwargs: Any) -> FakeConn:
        seen.update(kwargs)
        return FakeConn()

    monkeypatch.setattr(pool_mod.pymysql, "connect", connect)
    pool_mod.mysql_factory(CFG.model_copy(update={"ssl_verify": False}), LIMITS)()
    assert seen["ssl"].verify_mode is ssl.CERT_NONE and seen["ssl"].check_hostname is False
    assert seen["ssl_disabled"] is False  # still TLS


def test_connection_is_closed_when_making_it_read_only_fails() -> None:
    def make() -> FakeConn:
        conn = FakeConn()
        conn.fail_on = "TRANSACTION READ ONLY"
        return conn

    factory = Factory(make)
    db = Database(CFG, LIMITS, factory=factory)
    with pytest.raises(DbError, match="database error 2013"):
        db.fetch_value("SELECT 1 LIMIT 1")
    assert factory.made[0].closed


def test_connection_failure_message_has_no_password(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(**_: Any) -> None:
        raise pymysql.err.OperationalError(1045, "Access denied for user 'reader' (using password: YES)")

    monkeypatch.setattr(pool_mod.pymysql, "connect", refuse)
    with pytest.raises(DbError, match="error 1045") as info:
        pool_mod.mysql_factory(CFG, LIMITS)()
    assert "pw" not in str(info.value)


# --- layers 3, 4, 6: checks before anything reaches the database ---------------------------------


@pytest.mark.parametrize(
    ("sql", "params", "message"),
    [
        ("DELETE FROM service WHERE id = %s LIMIT 1", (1,), "SELECT"),
        ("SELECT id FROM service WHERE id = %s", (1,), "LIMIT"),
        ("SELECT id FROM service LIMIT 1000", (), "above the allowed 100"),
        ("SELECT id FROM service WHERE id = %s LIMIT 1", (), "1 %s placeholders but 0"),
        ("SELECT id FROM service WHERE id = %s LIMIT 1", [1], "tuple"),
        ("SELECT id FROM service WHERE name = %(n)s LIMIT 1", (), "only %s placeholders"),
        ("SELECT id FROM service LIMIT 5; DROP TABLE x", (), "one statement per call"),
    ],
)
def test_unsafe_queries_are_refused_before_connecting(sql: str, params: Any, message: str) -> None:
    db, factory = make_db()
    with pytest.raises(SafetyViolationError, match=message):
        db.fetch_value(sql, params)
    assert factory.made == []  # nothing reached the database


@pytest.mark.parametrize("params", [(), ("x",)])
def test_literal_percent_written_as_double_percent_is_allowed(params: tuple[str, ...]) -> None:
    db, factory = make_db([{"n": 1}])
    where = " AND name = %s" if params else ""
    sql = f"SELECT COUNT(*) AS n FROM service WHERE code LIKE 'A%%'{where} LIMIT 1"
    assert db.fetch_value(sql, params) == 1
    sent = factory.made[0].executed[-1]
    assert sent == (sql, params)  # always a tuple, so pymysql turns %% into % the same way


def test_paging_with_offset_is_allowed() -> None:
    db, _ = make_db([{"id": 1, "name": "x", "status": "live"}])
    rows = db.fetch_all("SELECT id, name, status FROM service LIMIT 50 OFFSET %s", (50,), row=ServiceRow)
    assert len(rows) == 1


# --- layer 7: typed rows ---------------------------------------------------------------------------


def test_rows_come_back_typed_with_enums() -> None:
    db, _ = make_db([{"id": 7, "name": "Express", "status": "live"}])
    row = db.fetch_one(SQL_ONE, (7,), row=ServiceRow)
    assert row == ServiceRow(id=7, name="Express", status=Status.LIVE)
    assert row is not None and row.status is Status.LIVE


def test_no_row_gives_none() -> None:
    db, _ = make_db([])
    assert db.fetch_one(SQL_ONE, (7,), row=ServiceRow) is None


@pytest.mark.parametrize(
    "data",
    [
        {"id": 7, "name": "x", "status": "deleted"},
        {"id": 7, "name": "x"},
        {"id": 7, "name": "x", "status": "live", "extra": 1},
    ],
)
def test_row_that_does_not_match_its_type_fails_clearly(data: dict[str, Any]) -> None:
    db, _ = make_db([data])
    with pytest.raises(DbError, match="row does not match ServiceRow"):
        db.fetch_one(SQL_ONE, (7,), row=ServiceRow)


# --- pool behaviour ------------------------------------------------------------------------------


def test_connections_are_reused() -> None:
    db, factory = make_db([{"n": 1}])
    for _ in range(5):
        db.fetch_value("SELECT 1 AS n LIMIT 1")
    assert len(factory.made) == 1


def test_broken_connection_is_thrown_away_and_replaced() -> None:
    db, factory = make_db([{"n": 1}])
    db.fetch_value("SELECT 1 AS n LIMIT 1")
    factory.made[0].fail_on = "FROM service"
    with pytest.raises(DbError, match="database error 2013"):
        db.fetch_value("SELECT id FROM service LIMIT 1")
    assert factory.made[0].closed
    db.fetch_value("SELECT 1 AS n LIMIT 1")
    assert len(factory.made) == 2


def test_timeout_is_reported_as_timeout() -> None:
    db, factory = make_db()
    db.fetch_value("SELECT 1 LIMIT 1")
    factory.made[0].fail_on = "FROM big"
    factory.made[0].fail_with = pymysql.err.OperationalError(3024, "max_execution_time exceeded")
    with pytest.raises(DbError, match="stopped after 7s"):
        db.fetch_value("SELECT id FROM big LIMIT 1")


def test_idle_connection_is_checked_and_replaced_if_dead() -> None:
    now = [0.0]
    factory = Factory()
    pool = pool_mod.Pool(factory, LIMITS, clock=lambda: now[0])
    with pool.connection():
        pass
    now[0] = 30.0
    with pool.connection():
        pass
    assert factory.made[0].pings == 0  # fresh enough: not pinged
    now[0] = 200.0
    factory.made[0].ping_fails = True
    with pool.connection() as conn:
        assert conn is factory.made[1]
    assert factory.made[0].closed


def test_pool_refuses_more_than_its_size() -> None:
    pool = pool_mod.Pool(Factory(), LIMITS)
    with pool.connection(), pool.connection(), pytest.raises(DbError, match="busy"), pool.connection():
        pass


def test_new_worker_process_does_not_reuse_parent_connections(monkeypatch: pytest.MonkeyPatch) -> None:
    factory = Factory()
    pool = pool_mod.Pool(factory, LIMITS)
    with pool.connection():
        pass
    monkeypatch.setattr(pool_mod.os, "getpid", lambda: -1)
    with pool.connection():
        pass
    assert len(factory.made) == 2


def test_params_are_not_logged(caplog: pytest.LogCaptureFixture) -> None:
    db, _ = make_db([{"id": 1, "name": "x", "status": "live"}])
    with caplog.at_level(logging.DEBUG, logger="sgauto.core.db"):
        db.fetch_one(SQL_ONE, ("ABCPAN1234",), row=ServiceRow)
    assert "WHERE id = %s" in caplog.text
    assert "ABCPAN1234" not in caplog.text


# --- preflight, singleton, model base --------------------------------------------------------------


def test_preflight_refuses_a_wrong_schema() -> None:
    db, _ = make_db(schema="production")
    with pytest.raises(SafetyViolationError, match="expected 'qa_1'"):
        db.check_read_only()
    make_db()[0].check_read_only()


def test_database_needs_db_settings(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    init_settings(env_file(""), root_dir=repo_copy)
    with pytest.raises(ConfigError, match="DB_HOST"):
        database()


def test_database_is_one_per_process_and_closes_at_exit(
    repo_copy: Path, env_file: Callable[[str], Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    hooks: list[Callable[[], None]] = []
    monkeypatch.setattr(db_mod.atexit, "register", hooks.append)
    monkeypatch.setattr(db_mod, "_exit_hook", [False])
    init_settings(env_file("DB_HOST=db.staging\nDB_USER=reader\nDB_PASSWORD=pw\n"), root_dir=repo_copy)
    try:
        assert database() is database()
        assert database().limits.max_rows == 500
        assert hooks == [close_database]  # registered once
    finally:
        close_database()


def test_close_closes_every_idle_connection() -> None:
    db, factory = make_db([{"n": 1}])
    db.fetch_value("SELECT 1 AS n LIMIT 1")
    db.close()
    assert factory.made[0].closed


def test_model_uses_the_given_database() -> None:
    class ServiceModel(DbModel):
        _BY_ID = SQL_ONE

        def by_id(self, service_id: int) -> ServiceRow | None:
            return self.fetch_one(self._BY_ID, (service_id,), row=ServiceRow)

    db, _ = make_db([{"id": 3, "name": "x", "status": "draft"}])
    assert ServiceModel(db).by_id(3) == ServiceRow(id=3, name="x", status=Status.DRAFT)


# --- the DB user's grants (doctor): SELECT only, never shown -------------------------------------


def _grants(*lines: str) -> Database:
    db, _ = make_db([{"Grants for reader@%": line} for line in lines])
    return db


@pytest.mark.parametrize(
    ("lines", "extra"),
    [
        (["GRANT USAGE ON *.* TO `reader`@`%`", "GRANT SELECT ON `qa_1`.* TO `reader`@`%`"], []),
        (["GRANT SELECT (`id`, `name`) ON `qa_1`.`vendor` TO `reader`@`%`"], []),  # column-level
        (["GRANT SELECT, INSERT, UPDATE ON `qa_1`.* TO `reader`@`%`"], ["INSERT", "UPDATE"]),
        (
            ["GRANT ALL PRIVILEGES ON *.* TO `reader`@`%` WITH GRANT OPTION"],
            ["ALL PRIVILEGES", "GRANT OPTION"],
        ),
        (["GRANT SELECT, UPDATE (`status`) ON `qa_1`.`orders` TO `reader`@`%`"], ["UPDATE"]),
        (
            ["GRANT SELECT ON `other_db`.* TO `reader`@`%`", "GRANT DELETE ON `x`.* TO `reader`@`%`"],
            ["DELETE"],
        ),
        (["GRANT `writer_role` TO `reader`@`%`"], ["a role (its rights unknown)"]),
        (["GRANT PROXY ON ''@'%' TO 'reader'@'%'"], ["PROXY"]),
    ],
)
def test_extra_grants_names_every_right_beyond_select(lines: list[str], extra: list[str]) -> None:
    assert _grants(*lines).extra_grants() == extra


def test_grants_never_show_a_password_hash() -> None:
    """MariaDB prints the password hash in SHOW GRANTS: only privilege names ever come back."""
    db = _grants("GRANT USAGE ON *.* TO `reader`@`%` IDENTIFIED BY PASSWORD '*A4B6157319038724E3560894F7F9'")
    assert db.extra_grants() == []
    db = _grants(
        "GRANT INSERT ON *.* TO `reader`@`%` IDENTIFIED BY PASSWORD '*A4B6157319038724E3560894F7F932C8'"
    )
    assert "A4B6157" not in " ".join(db.extra_grants())


def test_unreadable_grants_are_a_db_error_never_select_only() -> None:
    db, factory = make_db()
    factory.make = lambda: _failing("SHOW GRANTS")
    with pytest.raises(DbError, match="grants"):
        db.extra_grants()


def _failing(statement: str) -> FakeConn:
    conn = FakeConn()
    conn.fail_on = statement
    conn.fail_with = pymysql.err.OperationalError(1142, "SHOW GRANTS denied")
    return conn
