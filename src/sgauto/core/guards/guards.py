"""Safety guards. Each one raises SafetyViolationError, which stops the whole run (exit 3).

- host guard: the framework may open only the allowed hosts (root.yaml panels + allowed_hosts, staging);
- link guard: links typed INTO the app must be staging links too;
- SQL guard: only one plain SELECT (or WITH ... SELECT) per call (db-access.md layer 3).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from urllib.parse import urlsplit

from sgauto.core.config.loader import settings
from sgauto.core.errors.errors import SafetyViolationError

# --- hosts and links ----------------------------------------------------------------------------


def _host_matches(host: str, pattern: str) -> bool:
    """Exact hosts only (D-56): `staging.example.com` matches itself, never a sub- or parent
    domain. A wildcard is refused (assert_allowed_host), never read as "any subdomain"."""
    return host == pattern.lower().strip()


def assert_allowed_host(url: str, allowed_hosts: Iterable[str] | None = None) -> str:
    """Return the lower-case host of `url` if it is allowed; otherwise raise.

    `allowed_hosts` defaults to the settings' allowed hosts (root.yaml).
    """
    if allowed_hosts is None:
        allowed_hosts = settings().allowed_hosts
    allowed = [h for h in allowed_hosts if h.strip()]
    if wild := [h for h in allowed if "*" in h]:
        raise SafetyViolationError(f"allowed hosts are exact hosts, no wildcard: {', '.join(wild)}")
    if not allowed:
        raise SafetyViolationError("no allowed hosts (no panel URL in config/root.yaml): opening nothing")
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https"):
        raise SafetyViolationError(f"only http(s) URLs may be opened, got scheme '{parts.scheme}'")
    host = (parts.hostname or "").lower()
    if not host:
        raise SafetyViolationError("URL has no host")
    if not any(_host_matches(host, pattern) for pattern in allowed):
        raise SafetyViolationError(f"host '{host}' is not an allowed host (config/root.yaml)")
    return host


def assert_safe_link(url: str, allowed_hosts: Iterable[str] | None = None) -> str:
    """A link a test types into the app (e.g. a button URL) must be an absolute https staging link."""
    stripped = url.strip()
    if urlsplit(stripped).scheme != "https":
        raise SafetyViolationError("links typed into the app must be absolute https links")
    return assert_allowed_host(stripped, allowed_hosts)


# --- SQL ----------------------------------------------------------------------------------------

_BANNED_KEYWORDS = (
    "INSERT|UPDATE|DELETE|REPLACE|MERGE|UPSERT|CREATE|ALTER|DROP|TRUNCATE|RENAME|GRANT|REVOKE|"
    "CALL|DO|HANDLER|LOAD|SET|USE|EXECUTE|EXEC|PREPARE|DEALLOCATE|INTO|OUTFILE|DUMPFILE|LOCK|UNLOCK|"
    "SLEEP|BENCHMARK|GET_LOCK|RELEASE_LOCK|LOAD_FILE|KILL|SHUTDOWN|FLUSH|RESET|PURGE|INSTALL|"
    "UNINSTALL|ANALYZE|OPTIMIZE|REPAIR|START|COMMIT|ROLLBACK|SAVEPOINT|BEGIN|XA"
)
_BANNED = re.compile(rf"\b({_BANNED_KEYWORDS})\b", re.IGNORECASE)
_FOR_LOCKING = re.compile(r"\bFOR\s+(UPDATE|SHARE)\b", re.IGNORECASE)
_STARTS = re.compile(r"^\s*(SELECT|WITH)\b", re.IGNORECASE)
_LITERAL = re.compile(r"'(?:[^'\\]|\\.|'')*'|\"(?:[^\"\\]|\\.|\"\")*\"|`[^`]*`")


def _strip_literals(sql: str) -> str:
    stripped = _LITERAL.sub(" ? ", sql)
    if any(q in stripped for q in ("'", '"', "`")):
        raise SafetyViolationError("SQL has an unbalanced quote")
    return stripped


def assert_safe_select(sql: str) -> None:
    """Allow exactly one read-only SELECT / WITH ... SELECT statement; raise otherwise."""
    if not sql or not sql.strip():
        raise SafetyViolationError("empty SQL")
    body = _strip_literals(sql)
    if not _STARTS.match(body):
        raise SafetyViolationError("only SELECT or WITH ... SELECT statements are allowed")
    if ";" in body:
        raise SafetyViolationError("';' is not allowed: one statement per call")
    if "--" in body or "#" in body or "/*" in body or "*/" in body:
        raise SafetyViolationError("SQL comments are not allowed")
    if ":=" in body:
        raise SafetyViolationError("variable assignment is not allowed")
    if _FOR_LOCKING.search(body):
        raise SafetyViolationError("locking reads (FOR UPDATE / FOR SHARE) are not allowed")
    banned = _BANNED.search(body)
    if banned:
        raise SafetyViolationError(f"SQL keyword '{banned.group(1).upper()}' is not allowed")
    if not re.search(r"\bSELECT\b", body, re.IGNORECASE):
        raise SafetyViolationError("WITH must be followed by a SELECT")
