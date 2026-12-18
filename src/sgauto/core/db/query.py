"""Rules every query must pass BEFORE it reaches the database (db-access.md layers 3, 4, 6)."""

from __future__ import annotations

import re
from typing import Any

from sgauto.core.errors import SafetyViolationError
from sgauto.core.guards import assert_safe_select

_LOG_WIDTH = 120
_CUT = "..."
_STRAY_PERCENT = re.compile(r"%(?!s)")
# The query must END with: LIMIT <n>  or  LIMIT <n> OFFSET <n | %s>
_LIMIT = re.compile(r"\bLIMIT\s+(\d+)(?:\s+OFFSET\s+(?:\d+|%s))?\s*$", re.IGNORECASE)


def check_query(sql: str, params: tuple[Any, ...], max_rows: int) -> None:
    """One safe SELECT, values only as %s params, and a LIMIT no bigger than max_rows."""
    assert_safe_select(sql)
    if not isinstance(params, tuple):
        raise SafetyViolationError("query params must be a tuple of values for the %s placeholders")
    unescaped = sql.replace("%%", "")  # a literal % is written %%; check what is left
    if _STRAY_PERCENT.search(unescaped):
        raise SafetyViolationError("only %s placeholders are allowed in SQL (write a literal % as %%)")
    placeholders = unescaped.count("%s")
    if placeholders != len(params):
        raise SafetyViolationError(f"query has {placeholders} %s placeholders but {len(params)} params")
    match = _LIMIT.search(sql)
    if not match:
        raise SafetyViolationError("every query must end with LIMIT <number> (optionally OFFSET)")
    if int(match.group(1)) > max_rows:
        raise SafetyViolationError(f"LIMIT {match.group(1)} is above the allowed {max_rows} rows")


def short(sql: str) -> str:
    """The query for logs: one line, cut. Params are never logged (they may hold personal data)."""
    line = " ".join(sql.split())
    return line if len(line) <= _LOG_WIDTH else line[: _LOG_WIDTH - len(_CUT)] + _CUT
