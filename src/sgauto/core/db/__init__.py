"""READ-ONLY database engine (db-access.md): a pool per worker whose connections are proven
read-only, a query check (safe SELECT, %s params only, LIMIT, timeout), typed rows (`Row`) and
`DbModel`, the base of every table model in domain/db/models.
"""

from sgauto.core.db.database import Database, DbModel, Row, close_database, database

__all__ = ["Database", "DbModel", "Row", "close_database", "database"]
