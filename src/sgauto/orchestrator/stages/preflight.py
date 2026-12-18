"""Stage 1, preflight (orchestrator.md §2), also behind `python -m sgauto doctor`.

Checks, in order: config + .env load, panel URLs (root.yaml), actor accounts (counted, never
shown), panel URLs are on allowed hosts, the product DB is read-only, the browser starts, and
(with the agent) the agent keys. `doctor` shows every finding; a run stops at the first `fail`.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from urllib.parse import unquote, urlsplit

from sgauto.core import (
    DbError,
    ExitCode,
    SafetyViolationError,
    SessionManager,
    Settings,
    SgautoError,
    assert_allowed_host,
    close_database,
    database,
    init_settings,
    redact,
)

AGENT_KEY = "ANTHROPIC_API_KEY"


class Level(StrEnum):
    OK = "ok"
    WARN = "warn"  # fine for now, needed later (e.g. no DB user before Phase 2)
    FAIL = "fail"


@dataclass(frozen=True)
class Finding:
    level: Level
    check: str
    detail: str
    safety: bool = False  # a fail that means "unsafe" (exit 3), not just "missing"

    def line(self) -> str:
        return f"{self.level.value.upper():<5} {self.check}: {self.detail}"


def preflight(
    env_file: Path | None = None,
    *,
    root_dir: Path | None = None,
    browser: bool = True,
    db: bool = True,
    agent: bool = False,
) -> list[Finding]:
    """Every check's finding. Config that cannot load is the only early stop."""
    try:
        s = init_settings(env_file, root_dir=root_dir)
    except SgautoError as exc:
        return [Finding(Level.FAIL, "config", redact(str(exc)), safety=isinstance(exc, SafetyViolationError))]
    findings = [Finding(Level.OK, "config", f"environment '{s.environment}', panels {', '.join(s.panels)}")]
    findings += _panels(s)
    findings += _actor_keys(s)
    findings += _hosts(s)
    if db:
        findings.append(_guarded("database", lambda: _database(s)))
    if browser:
        findings.append(_guarded("browser", lambda: SessionManager(s).check_browser()))
    if agent:
        findings += _agent(s)
    return findings


def exit_code(findings: list[Finding]) -> ExitCode:
    if any(f.level is Level.FAIL and f.safety for f in findings):
        return ExitCode.SAFETY_VIOLATION
    if any(f.level is Level.FAIL for f in findings):
        return ExitCode.STAGE_FAILURE
    return ExitCode.OK


# --- checks -------------------------------------------------------------------------------------


def _panels(s: Settings) -> list[Finding]:
    """Panel URLs from root.yaml. A panel without a URL only warns (franchise not known yet must
    not block admin and vendor, nor an API-only run; a test on it fails clearly); no panel AND no
    API URL at all fails."""
    missing = [p for p, url in s.panel_urls.items() if url is None]
    if len(missing) == len(s.panel_urls) and not any(s.api_urls.values()):
        return [Finding(Level.FAIL, "urls", "no panel or API URL in config/root.yaml: nothing to test")]
    return [
        Finding(Level.WARN, f"{panel} panel", "no URL yet (config/root.yaml): its tests cannot run")
        for panel in missing
    ]


def _actor_keys(s: Settings) -> list[Finding]:
    """Actor accounts in config/root.yaml, counted (emails never shown). Unfilled ones only
    warn: an actor nobody uses yet (e.g. approver) must not block the others."""
    findings: list[Finding] = []
    for actor, a in s.actors.actors.items():
        empty = sum(
            1 for login in a.accounts if not login.email.strip() or not login.password.get_secret_value()
        )
        if empty:
            detail = f"{empty} of {len(a.accounts)} account(s) not filled in config/root.yaml"
            findings.append(Finding(Level.WARN, f"actor {actor}", detail))
        else:
            findings.append(Finding(Level.OK, f"actor {actor}", f"{len(a.accounts)} account(s) set"))
    return findings


def _hosts(s: Settings) -> list[Finding]:
    if not s.allowed_hosts:
        return [Finding(Level.FAIL, "hosts", "no allowed hosts (config/root.yaml): nothing may be opened")]
    findings = []
    for panel, url in s.panel_urls.items():
        if url is None:
            continue  # reported by _panels
        try:
            host = assert_allowed_host(url, s.allowed_hosts)
            findings.append(Finding(Level.OK, f"{panel} panel", f"{host} is allowed"))
        except SafetyViolationError as exc:
            host = urlsplit(url).hostname or "?"
            findings.append(Finding(Level.FAIL, f"{panel} panel", f"{host}: {exc}", safety=True))
    return findings


def _database(s: Settings) -> str:
    if s.db is None:
        raise _Warn("DB_HOST not set: DB checks skipped (needed from Phase 2)")
    where = f"schema '{s.db.name}' on {s.db.host}: connected, every connection read-only"
    try:
        db = database()
        db.check_read_only()
        try:
            extra = db.extra_grants()
        except DbError:
            raise _Warn(
                f"{where}, but could not read the DB user's grants: make sure it is SELECT-only"
            ) from None
    finally:
        close_database()
    if extra:
        raise _Warn(f"{where}, but the DB user can also {', '.join(extra)}: use a SELECT-only user")
    return f"{where}, DB user SELECT only"


def _agent(s: Settings) -> list[Finding]:
    findings = [
        Finding(Level.OK, "agent key", f"{AGENT_KEY} set")
        if s.is_set(AGENT_KEY)
        else Finding(Level.FAIL, "agent key", f"{AGENT_KEY} not set")
    ]
    dsn = s.env_value(s.agent.memory.dsn_env)
    # the schema root.yaml names AND the one the run really opens (DB_NAME in .env may change it)
    products = {s.root.environments[s.environment].db_name} | ({s.db.name} if s.db else set())
    product = "' / '".join(sorted(products))
    if not dsn:
        findings.append(
            Finding(Level.WARN, "agent memory", f"{s.agent.memory.dsn_env} not set: SQLite default")
        )
    elif any(_same_database(dsn, name) for name in products):
        findings.append(
            Finding(Level.FAIL, "agent memory", f"points at the product DB '{product}'", safety=True)
        )
    else:
        findings.append(Finding(Level.OK, "agent memory", f"{s.agent.memory.dsn_env} set (not '{product}')"))
    return findings


_FILE_DB = re.compile(r"(^[A-Za-z]:[\\/]|^[\\/]|^\.{1,2}[\\/]|\.(db|sqlite3?)$)")
_DB_KEYS = ("database", "dbname", "db", "schema")  # anything else: cannot tell = unsafe


_OTHER_ENGINES = frozenset({"sqlite", "postgres", "postgresql"})


def _same_database(dsn: str, product: str) -> bool:
    """True when the DSN may be the product schema. Unsafe unless proven otherwise:
    - a file path (C:\\x\\memory.db, /var/x.sqlite3) or sqlite:// / postgres:// ... : a different DB;
    - mysql:// / mariadb+pymysql:// ...: its database compared with `product` (any case);
    - key=value (`host=x;database=qa_1`): its database key compared; no database key = unsafe;
    - anything that cannot be read for sure (no scheme, a '/' or '@' in the password, no database:
      the user's default schema) = unsafe. Names are compared unquoted (%5F, 'qa_1')."""
    want = product.strip().lower()
    text = dsn.strip()
    if "://" not in text:
        if "=" in text:
            pairs = dict(
                (k.strip().lower(), v.strip())
                for k, _, v in (part.partition("=") for part in re.split(r"[;\s]+", text))
                if v
            )
            name = next((pairs[k] for k in _DB_KEYS if k in pairs), None)
            return name is None or _plain(name) == want
        return not _FILE_DB.search(text)  # a bare word like 'qa_1' may well be the schema
    try:
        parts = urlsplit(text)
        host = parts.hostname
    except ValueError:
        return True
    scheme = parts.scheme.lower().split("+")[0]
    if scheme not in ("mysql", "mariadb"):
        # a different engine (sqlite, postgres) is never the product DB (MySQL); an unknown or
        # misspelled scheme (jdbc:mysql, mysqlx, msql) cannot be told apart: unsafe
        return scheme not in _OTHER_ENGINES
    database = parts.path.strip("/")
    if not host or not database or "@" in database or "/" in database:
        return True  # no schema (the default one), or the password moved the host: cannot tell
    return _plain(database) == want


def _plain(name: str) -> str:
    """A database name as the server sees it: URL-decoded, quotes off, any case."""
    return unquote(name).strip().strip("'\"`").lower()


class _Warn(Exception):  # noqa: N818 - a reason, not an error
    """A check that does not apply yet, or a risk to fix: a warning, not a failure."""


def _guarded(check: str, run: Callable[[], str]) -> Finding:
    """Run one check; any error becomes a finding (redacted), never a crash of the doctor."""
    try:
        return Finding(Level.OK, check, run())
    except _Warn as skip:
        return Finding(Level.WARN, check, str(skip))
    except SafetyViolationError as exc:
        return Finding(Level.FAIL, check, redact(str(exc)), safety=True)
    except SgautoError as exc:
        return Finding(Level.FAIL, check, redact(str(exc)))
    except Exception as exc:  # e.g. playwright: no browser installed
        first = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
        return Finding(Level.FAIL, check, redact(first))
