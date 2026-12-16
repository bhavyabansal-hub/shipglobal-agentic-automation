# Database access (read-only)

> Status: Final (v5) · Applies to every test, model, provisioner and the agent

The database is used **only to verify** what the UI did. We never change data through the DB.

## 1. The 7 safety layers

| # | Layer | Where | Stops |
|---|---|---|---|
| 1 | DB user has SELECT-only grants | MySQL server | Any write, even if all code fails |
| 2 | Each pool connection runs `SET SESSION TRANSACTION READ ONLY`; one statement per call | `core/db` pool | Writes and stacked queries |
| 3 | SQL guard: one `SELECT` / `WITH … SELECT` only; rejects `;`, comments, `INTO`, `FOR UPDATE`, `LOCK`, `SLEEP`, `BENCHMARK`, all write/DDL keywords | `core/guards` | Wrong or dangerous statements |
| 4 | Static SQL with `%s` parameters only; no f-strings or `+` in SQL | models + review/lint | SQL injection, string-building typos |
| 5 | Only `core` imports `pymysql`; only models call the query runner | import-linter | Raw SQL in tests or pages |
| 6 | Methods are scoped (`WHERE id = %s`); lists need `LIMIT`; every query has a timeout | `core/db` query runner | Huge scans, reading other tests' data |
| 7 | Typed rows; status columns mapped to enums | models + `domain/constants` | Comparing against wrong values |

Database: `qa_1` (`DB_NAME`). Credentials only in `.env` (`DB_*`).

## 2. Connection design

- Singleton pool per worker process (pytest-xdist workers are separate processes); small pool,
  idle timeout. Created lazily, closed at worker teardown.
- The preflight stage checks the connection is read-only before any test runs.

## 3. How a model looks (contract)

```python
# src/sgauto/domain/db/models/services/service_model.py  (illustrative)
class ServiceModel(BaseModel):
    _BY_ID = "SELECT id, name, status FROM service WHERE id = %s LIMIT 1"

    def by_id(self, service_id: int) -> ServiceRow | None:
        return self.fetch_one(self._BY_ID, (service_id,), row=ServiceRow)
```

## 4. Adding a query

1. Find the table's model in `domain/db/models/<module>/` (shared tables: `common/`). New table → new `<table>_model.py`.
2. Add a class-level SQL constant with `%s` params and a scope.
3. Add a typed method; map status columns to enums from `domain/constants/<module>/`.
4. Use it from the test through the `db` fixture.

## 5. Caching

Never cache data a test asserts on. Static reference data (country list) may use the TTL cache.

## 6. If a write ever seems needed

Stop and ask the owner. Create data through the UI (or later the API) with a provisioner instead
(`data-setup.md`).
