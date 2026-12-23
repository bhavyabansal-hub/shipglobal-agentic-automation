# Database access (read-only)

> Status: Final (v5) · Applies to every test, model, provisioner and the agent
> · Code: `src/sgauto/core/db/` (built, core 0.2.0) · Limits: `defaults.db` in `config/root.yaml`

The database is used **only to verify** what the UI did. We never change data through the DB.

## 1. The 7 safety layers

| # | Layer | Where | Stops |
|---|---|---|---|
| 1 | DB user has SELECT-only grants; `doctor` reads them (`SHOW GRANTS`, privilege names only, never a line: MariaDB prints the password hash) and warns on any other right or a role | MySQL server + `Database.extra_grants()` | Any write, even if all code fails |
| 2 | Each pool connection runs `SET SESSION TRANSACTION READ ONLY`; one statement per call | `core/db` pool | Writes and stacked queries |
| 3 | SQL guard: one `SELECT` / `WITH … SELECT` only; rejects `;`, comments, `INTO`, `FOR UPDATE`, `LOCK`, `SLEEP`, `BENCHMARK`, all write/DDL keywords | `core/guards` | Wrong or dangerous statements |
| 4 | Static SQL with `%s` parameters only; no f-strings or `+` in SQL | models + review/lint | SQL injection, string-building typos |
| 5 | Only `core` imports `pymysql`; only models call the query runner | import-linter | Raw SQL in tests or pages |
| 6 | Methods are scoped (`WHERE id = %s`); lists need `LIMIT`; every query has a timeout | `core/db` query runner | Huge scans, reading other tests' data |
| 7 | Typed rows; status columns mapped to enums | models + `domain/constants` | Comparing against wrong values |

Database: `qa_1` (root.yaml `db_name`, the one place; a different `DB_NAME` in `.env` is refused). Credentials only in `.env` (`DB_*`).

## 2. Connection design

- Singleton pool per worker process (pytest-xdist workers are separate processes); small pool,
  idle timeout. Created lazily (`database()`), closed at the end of every pytest session, each xdist worker too (`close_database()` in
  `tests/conftest.py` `pytest_sessionfinish`, pass or fail).
  After a fork the pool starts empty (never shares the parent's connections). A worker that never
  asks the DB opens no connection; the whole run uses at most `workers x pool_size` connections.
  `close_database()` also runs automatically at process exit (safety net if teardown is skipped).
- **Every new connection is proven read-only before use:** the pool sends
  `SET SESSION TRANSACTION READ ONLY` and a server time limit (`MAX_EXECUTION_TIME`, or
  `max_statement_time` on MariaDB), then reads `@@SESSION.transaction_read_only`; if it is not 1
  the connection is closed and the run stops (`SafetyViolationError`).
- `DB_SSL=true` (default) means TLS is **required and verified** (certificate + host name; system CAs
  or `DB_SSL_CA` for a private CA). No silent fallback to plain text. `db_verify_certificate: false`
  in `root.yaml` (staging, D-60) keeps the encryption but checks neither certificate nor host name.
- A literal `%` in SQL is written `%%`; params are always passed as a tuple so this is the same in
  every query.
- pymysql is never given `MULTI_STATEMENTS`; autocommit is on; the client read timeout is a hard
  stop if the server limit is missing.
- Query check before anything is sent: SQL guard, params must be a tuple matching the `%s` count,
  no other `%` placeholders, the query must END with `LIMIT <n>` (optionally `OFFSET`) and
  `n <= max_rows`. Breaking a rule = `SafetyViolationError`; DB trouble (connect, timeout, wrong
  row shape) = `DbError`.
- Logs show the SQL (one line, cut) and timing, **never the params** (they may hold personal data).
- The preflight stage calls `database().check_read_only()` (read-only connection + right schema)
  before any test runs.
- Checked by unit tests with a fake connection (`tests/unit/core/test_db.py`) and by the
  architecture test "SQL is static and only in table models".

## 3. How a model looks (contract)

```python
# src/sgauto/domain/db/models/service_model.py  (illustrative)
class ServiceRow(Row):
    id: int
    name: str
    status: ServiceStatus  # enum from domain/constants


class ServiceModel(DbModel):
    TABLE = "service"
    _BY_ID = "SELECT id, name, status FROM service WHERE id = %s LIMIT 1"

    def by_id(self, service_id: int) -> ServiceRow | None:
        return self.fetch_one(self._BY_ID, (service_id,), row=ServiceRow)
```

## 4. Adding a query

**Rule (D-52): one model per table.** Each table has exactly one file,
`domain/db/models/<table>_model.py`, all in that one folder (no module subfolders), with one
`DbModel` class that says `TABLE = "<table>"`, its `Row` classes, and ONLY queries that read
`FROM <table>` (a join is allowed only from its own table). Checked by
`tests/unit/test_architecture.py`.

1. Find the table's model: `domain/db/models/<table>_model.py`. New table → new `<table>_model.py`.
2. Add a class-level SQL constant with `%s` params and a scope.
3. Add a typed method; map status columns to enums from `domain/constants/<module>/`.
4. Use it from the test through the `db` fixture.

## 5. Caching

Never cache data a test asserts on. Static reference data (country list) may use the TTL cache.

## 6. If a write ever seems needed

Stop and ask the owner. Create data through the UI (or later the API) with a provisioner instead
(`data-setup.md`).
