"""Preflight / `doctor`: every finding is named, values never shown, unsafe setups exit 3."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

from sgauto.cli import main
from sgauto.core import DbError, ExitCode, read_yaml, settings
from sgauto.orchestrator.stages import preflight as preflight_mod
from sgauto.orchestrator.stages.preflight import Level, exit_code, preflight

SECRET = "Sup3r-Secret-Pw"
PANELS = {
    "admin": "http://127.0.0.1:9/admin",
    "vendor": "http://127.0.0.1:9/vendor",
    "franchise": "http://127.0.0.1:9/franchise",
}
GOOD = "SG_RUN_ID=test-run-doctor\n"  # .env holds only DB credentials now (D-56)


def levels(findings: list) -> dict[str, Level]:  # type: ignore[type-arg]
    return {f.check: f.level for f in findings}


@pytest.fixture(autouse=True)
def _panels(stage: Callable[..., Path], actors: Callable[..., Path]) -> None:
    """Every panel URL (root.yaml) and every account (root.yaml `actors:`) set in the test copy (D-56)."""
    stage(panels=PANELS)
    actors(
        admin=[("admin.person@example.com", SECRET)],
        approver=[("approver.person@example.com", SECRET)],
        vendor=[("v1@example.com", SECRET), ("v2@example.com", SECRET)],
    )


def test_a_complete_setup_is_all_good(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    findings = preflight(env_file(GOOD), root_dir=repo_copy, browser=False, db=False)
    assert exit_code(findings) is ExitCode.OK, [f.line() for f in findings]
    hosts = next(f for f in findings if f.check == "allowed hosts")  # facts, not a check that cannot fail
    assert hosts.level is Level.OK and all(h in hosts.detail for h in settings().allowed_hosts)
    assert "panel" not in "".join(f.check for f in findings)  # no "is allowed" line per panel


def test_missing_panels_and_accounts_are_named_and_values_are_never_shown(
    repo_copy: Path, env_file: Callable[[str], Path], stage: Callable[..., Path], actors: Callable[..., Path]
) -> None:
    stage(panels={"franchise": ""})  # not known yet
    actors(approver=[("", "")])  # not filled yet
    findings = preflight(env_file(GOOD), root_dir=repo_copy, browser=False, db=False)
    lines = "\n".join(f.line() for f in findings)
    assert "franchise panel: no URL yet" in lines
    assert "actor approver: 1 of 1 account(s) not filled in config/root.yaml" in lines
    assert SECRET not in lines and "admin.person@example.com" not in lines
    assert levels(findings)["franchise panel"] is Level.WARN  # admin and vendor still run
    assert levels(findings)["actor approver"] is Level.WARN  # an unused actor does not block
    assert exit_code(findings) is ExitCode.OK
    stage(panels=dict.fromkeys(PANELS, ""), apis={"admin": "http://127.0.0.1:9"})  # API-only
    api_only = preflight(env_file(GOOD), root_dir=repo_copy, browser=False, db=False)
    assert "panels" not in levels(api_only) and exit_code(api_only) is ExitCode.OK  # API runs go on
    assert levels(api_only)["admin panel"] is Level.WARN
    stage(apis=dict.fromkeys(("admin", "vendor", "franchise"), ""))  # no panel and no API at all
    none = preflight(env_file(GOOD), root_dir=repo_copy, browser=False, db=False)
    assert levels(none)["urls"] is Level.FAIL and exit_code(none) is ExitCode.STAGE_FAILURE


@pytest.mark.parametrize(
    "change",
    [
        {"panels": {"vendor": "https://vendor.shipglobal.in"}},  # production
        {"panels": {"vendor": "https://vendor.stg.shipgl.in.evil.com"}},  # looks like staging
        {"apis": {"vendor": "https://api.shipglobal.in"}},  # production API
        {"apis": {"franchise": "https://api.shipgl.in"}},  # outside staging
        {"domain": "shipgl.in"},  # a whole site as "staging"
    ],
)
def test_anything_off_staging_in_root_yaml_is_a_safety_stop(
    repo_copy: Path, env_file: Callable[[str], Path], stage: Callable[..., Path], change: dict[str, object]
) -> None:
    stage(**change)
    findings = preflight(env_file(GOOD), root_dir=repo_copy, browser=False, db=False)
    assert levels(findings)["config"] is Level.FAIL, [f.line() for f in findings]
    assert exit_code(findings) is ExitCode.SAFETY_VIOLATION


def test_database_is_skipped_until_configured_and_fails_when_unreachable(
    repo_copy: Path, env_file: Callable[[str], Path]
) -> None:
    skipped = preflight(env_file(GOOD), root_dir=repo_copy, browser=False)
    assert levels(skipped)["database"] is Level.WARN
    db = GOOD + f"DB_HOST=127.0.0.1\nDB_PORT=9\nDB_USER=reader\nDB_PASSWORD={SECRET}\nDB_SSL=false\n"
    failed = preflight(env_file(db), root_dir=repo_copy, browser=False)
    database = next(f for f in failed if f.check == "database")
    assert database.level is Level.FAIL and SECRET not in database.detail


def test_the_browser_really_starts(
    repo_copy: Path, env_file: Callable[[str], Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Run as the real command, in its own process (as doctor always runs): Playwright allows one
    sync session per thread, and the browser tests of this suite already hold one."""
    monkeypatch.setenv("SG_ROOT", str(repo_copy))  # the child process inherits it
    done = subprocess.run(
        [sys.executable, "-m", "sgauto", "doctor", "--env-file", str(env_file(GOOD)), "--no-db"],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    browser = next(line for line in done.stdout.splitlines() if " browser:" in line)
    assert browser.startswith("OK") and "chromium" in browser, done.stdout + done.stderr
    assert done.returncode == 0 and SECRET not in done.stdout


def test_agent_keys_and_memory_never_on_the_product_db(
    repo_copy: Path, env_file: Callable[[str], Path]
) -> None:
    missing = preflight(env_file(GOOD), root_dir=repo_copy, browser=False, db=False, agent=True)
    assert levels(missing)["agent key"] is Level.FAIL
    unsafe = GOOD + "ANTHROPIC_API_KEY=sk-test\nAGENT_MEMORY_DSN=mysql://u:p@db.example.com/qa_1\n"
    findings = preflight(env_file(unsafe), root_dir=repo_copy, browser=False, db=False, agent=True)
    assert levels(findings)["agent memory"] is Level.FAIL
    assert exit_code(findings) is ExitCode.SAFETY_VIOLATION
    assert "sk-test" not in "\n".join(f.line() for f in findings)


def test_broken_config_is_reported_not_crashed(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    root = repo_copy / "config" / "root.yaml"
    root.write_text(root.read_text(encoding="utf-8") + "\nsurprise: true\n", encoding="utf-8")
    findings = preflight(env_file(GOOD), root_dir=repo_copy, browser=False, db=False)
    assert [f.check for f in findings] == ["config"] and findings[0].level is Level.FAIL


def test_doctor_command_prints_findings_and_exits_with_their_code(
    repo_copy: Path,
    env_file: Callable[[str], Path],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SG_ROOT", str(repo_copy))
    code = main(["doctor", "--env-file", str(env_file(GOOD)), "--no-browser", "--no-db"])
    out = capsys.readouterr().out
    assert code == 0 and "all good" in out and SECRET not in out


@pytest.mark.parametrize(
    "dsn",
    [
        "mysql://u:p@db.example.com/qa_1_agent_memory",
        "mysql://u:p@db.example.com/qa_10",
        "sqlite:///qa_1_memory.db",
    ],
)
def test_a_memory_db_with_a_similar_name_is_fine(
    repo_copy: Path, env_file: Callable[[str], Path], dsn: str
) -> None:
    """Only the product schema itself (exactly 'qa_1') is unsafe, never a name containing it."""
    text = GOOD + f"ANTHROPIC_API_KEY=sk-test\nAGENT_MEMORY_DSN={dsn}\n"
    findings = preflight(env_file(text), root_dir=repo_copy, browser=False, db=False, agent=True)
    assert levels(findings)["agent memory"] is Level.OK


@pytest.mark.parametrize(
    "dsn",
    ["mariadb+pymysql://u:p@db/qa_1", "mysql://u:p@db/QA_1", "mysql+pymysql://u:p@db/qa_1?charset=utf8mb4"],
)
def test_the_product_db_is_caught_in_any_spelling(
    repo_copy: Path, env_file: Callable[[str], Path], dsn: str
) -> None:
    text = GOOD + f"ANTHROPIC_API_KEY=sk-test\nAGENT_MEMORY_DSN={dsn}\n"
    findings = preflight(env_file(text), root_dir=repo_copy, browser=False, db=False, agent=True)
    assert levels(findings)["agent memory"] is Level.FAIL
    assert exit_code(findings) is ExitCode.SAFETY_VIOLATION


def test_a_schema_in_env_other_than_root_yaml_stops_the_run(
    repo_copy: Path, env_file: Callable[[str], Path]
) -> None:
    """The schema comes from root.yaml only (one place): a different DB_NAME in .env is a config
    failure, never a second product schema the agent memory guard might miss."""
    text = GOOD + "DB_HOST=db.example.com\nDB_USER=reader\nDB_PASSWORD=x\nDB_NAME=qa_2\n"
    findings = preflight(env_file(text), root_dir=repo_copy, browser=False, db=False)
    assert [f.check for f in findings] == ["config"] and findings[0].level is Level.FAIL
    assert "DB_NAME" in findings[0].line()


@pytest.mark.parametrize(
    ("dsn", "level"),
    [
        ("host=stg-db;database=qa_1;user=u", Level.FAIL),  # key=value DSN naming the product schema
        ("host=stg-db;user=u", Level.FAIL),  # cannot tell which schema: never wave it through
        ("mysql://u:p/w@stg-db/qa_1", Level.FAIL),  # '/' in the password confuses URL parsing
        ("qa_1", Level.FAIL),
        ("C:\\sgauto\\memory\\qa_1.db", Level.OK),  # a SQLite file on Windows
        ("/var/sgauto/memory.sqlite3", Level.OK),
        ("host=stg-db;database=agent_memory", Level.OK),
        ("mysql://u:p@stg-db", Level.FAIL),  # no schema: the user's default one, maybe qa_1
        ("mysql://u:p@stg-db/", Level.FAIL),
        ("mysql://u:p@stg-db/qa%5F1", Level.FAIL),  # URL-encoded 'qa_1'
        ("host=stg-db;database='qa_1'", Level.FAIL),  # quoted value
        ("mysql://u:p@stg-db/agent%5Fmemory", Level.OK),
        ("jdbc:mysql://stg-db/qa_1", Level.FAIL),  # unknown scheme: never assumed safe
        ("mysqlx://u:p@stg-db/qa_1", Level.FAIL),
        ("msql://u:p@stg-db/qa_1", Level.FAIL),  # a typo
        ("postgresql://u:p@stg-db/qa_1", Level.OK),  # a different database engine
    ],
)
def test_dsns_that_cannot_be_read_count_as_unsafe(
    repo_copy: Path, env_file: Callable[[str], Path], dsn: str, level: Level
) -> None:
    text = GOOD + f"ANTHROPIC_API_KEY=sk-test\nAGENT_MEMORY_DSN={dsn}\n"
    findings = preflight(env_file(text), root_dir=repo_copy, browser=False, db=False, agent=True)
    assert levels(findings)["agent memory"] is level


class _Db:
    def __init__(self, extra: list[str] | Exception):
        self.extra = extra

    def check_read_only(self) -> None:
        return None

    def extra_grants(self) -> list[str]:
        if isinstance(self.extra, Exception):
            raise self.extra
        return self.extra


@pytest.mark.parametrize(
    "case",
    [
        ([], Level.OK, "SELECT only"),
        (["INSERT", "UPDATE"], Level.WARN, "INSERT, UPDATE"),
        (DbError("grants could not be read (error 1142)"), Level.WARN, "could not read"),
    ],
)
def test_doctor_warns_when_the_db_user_can_do_more_than_select(
    case: tuple[list[str] | Exception, Level, str],
    repo_copy: Path,
    env_file: Callable[[str], Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every connection is proven read-only anyway; rights beyond SELECT are a risk to fix (use a
    SELECT-only user), so doctor warns, never says OK, never fails the run."""
    extra, level, said = case
    monkeypatch.setattr(preflight_mod, "database", lambda: _Db(extra))
    db = GOOD + f"DB_HOST=127.0.0.1\nDB_PORT=9\nDB_USER=reader\nDB_PASSWORD={SECRET}\nDB_SSL=false\n"
    found = next(
        f for f in preflight(env_file(db), root_dir=repo_copy, browser=False) if f.check == "database"
    )
    assert found.level is level and said in found.detail, found


@pytest.mark.parametrize(("verify", "said"), [(True, False), (False, True)])
def test_doctor_says_when_the_db_certificate_is_not_checked(
    verify: bool,
    said: bool,
    repo_copy: Path,
    env_file: Callable[[str], Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D-60: the staging DB's own certificate may be left unchecked: doctor says so every time."""
    root = repo_copy / "config" / "root.yaml"
    data = read_yaml(root)
    data["environments"]["staging"]["db_verify_certificate"] = verify
    root.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    monkeypatch.setattr(preflight_mod, "database", lambda: _Db([]))
    db = GOOD + f"DB_HOST=127.0.0.1\nDB_PORT=9\nDB_USER=reader\nDB_PASSWORD={SECRET}\n"
    found = next(
        f for f in preflight(env_file(db), root_dir=repo_copy, browser=False) if f.check == "database"
    )
    assert ("certificate not checked (D-60)" in found.detail) is said, found
