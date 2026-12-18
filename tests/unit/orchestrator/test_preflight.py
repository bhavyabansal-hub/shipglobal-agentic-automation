"""Preflight / `doctor`: every finding is named, values never shown, unsafe setups exit 3."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from sgauto.cli import main
from sgauto.core import ExitCode
from sgauto.orchestrator.stages.preflight import Level, exit_code, preflight

SECRET = "Sup3r-Secret-Pw"
GOOD = f"""ALLOWED_HOSTS=127.0.0.1
ADMIN_URL=http://127.0.0.1:9/admin
VENDOR_URL=http://127.0.0.1:9/vendor
ADMIN_USER=admin.person@example.com
ADMIN_PASSWORD={SECRET}
APPROVER_USER=approver.person@example.com
APPROVER_PASSWORD={SECRET}
VENDOR_USERS=v1@example.com,v2@example.com
VENDOR_PASSWORD={SECRET}
"""


def levels(findings: list) -> dict[str, Level]:  # type: ignore[type-arg]
    return {f.check: f.level for f in findings}


def test_a_complete_setup_is_all_good(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    findings = preflight(env_file(GOOD), root_dir=repo_copy, browser=False, db=False)
    assert exit_code(findings) is ExitCode.OK, [f.line() for f in findings]
    assert levels(findings)["admin panel"] is Level.OK


def test_missing_keys_are_named_and_values_are_never_shown(
    repo_copy: Path, env_file: Callable[[str], Path]
) -> None:
    text = GOOD.replace("VENDOR_URL=http://127.0.0.1:9/vendor\n", "").replace(
        "APPROVER_USER=approver.person@example.com\n", ""
    )
    findings = preflight(env_file(text), root_dir=repo_copy, browser=False, db=False)
    lines = "\n".join(f.line() for f in findings)
    assert "VENDOR_URL (vendor panel URL)" in lines and "APPROVER_USER" in lines
    assert SECRET not in lines and "admin.person@example.com" not in lines
    assert levels(findings)["actor approver"] is Level.WARN  # an unused actor does not block
    assert exit_code(findings) is ExitCode.STAGE_FAILURE


def test_a_panel_outside_the_allowed_hosts_is_a_safety_stop(
    repo_copy: Path, env_file: Callable[[str], Path]
) -> None:
    findings = preflight(
        env_file(
            GOOD.replace("VENDOR_URL=http://127.0.0.1:9/vendor", "VENDOR_URL=https://vendor.live.example.com")
        ),
        root_dir=repo_copy,
        browser=False,
        db=False,
    )
    assert levels(findings)["vendor panel"] is Level.FAIL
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


def test_the_schema_named_in_env_is_the_product_db_too(
    repo_copy: Path, env_file: Callable[[str], Path]
) -> None:
    """DB_NAME in .env changes the schema the run really opens: that one is protected as well."""
    text = GOOD + (
        "DB_HOST=db.example.com\nDB_USER=reader\nDB_PASSWORD=x\nDB_NAME=qa_2\n"
        "ANTHROPIC_API_KEY=sk-test\nAGENT_MEMORY_DSN=mysql://u:p@db.example.com/qa_2\n"
    )
    findings = preflight(env_file(text), root_dir=repo_copy, browser=False, db=False, agent=True)
    assert levels(findings)["agent memory"] is Level.FAIL
    assert exit_code(findings) is ExitCode.SAFETY_VIOLATION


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
