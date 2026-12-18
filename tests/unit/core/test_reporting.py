"""Reporting: the failure classifier, exit codes and the files every run writes."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest
from playwright.sync_api import Browser
from playwright.sync_api import expect as pw_expect  # noqa: TID251 - the case under test

from sgauto.core import (
    ErrorCategory,
    ExitCode,
    ResultStatus,
    RunReport,
    TestOutcome,
    bug_report,
    classify,
    outcome,
)
from sgauto.core.config.loader import init_settings
from sgauto.core.errors import (
    AppBehaviourError,
    ConfigError,
    LocatorNotFoundError,
    ResultNotMetError,
    SafetyViolationError,
    StepSkippedByHuman,
)


def _failed(message: str) -> BaseException:
    try:
        pytest.fail(message)
    except BaseException as exc:  # pytest's Failed is a BaseException
        return exc
    raise AssertionError("pytest.fail did not raise")


@pytest.fixture(autouse=True)
def _secrets(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    init_settings(env_file("ADMIN_PASSWORD=Sup3r-Secret-Pw\n"), root_dir=repo_copy)


@pytest.mark.parametrize(
    ("error", "kw", "status", "category"),
    [
        (None, {}, ResultStatus.PASSED, None),
        (None, {"heals": 1}, ResultStatus.HEALED, None),
        (AppBehaviourError("status stays Draft"), {}, ResultStatus.FAILED, ErrorCategory.APP_BUG),
        (ResultNotMetError("badge"), {}, ResultStatus.FAILED, ErrorCategory.RESULT),
        (AssertionError("db says 2"), {}, ResultStatus.FAILED, ErrorCategory.RESULT),
        (LocatorNotFoundError("Save"), {}, ResultStatus.BROKEN, ErrorCategory.INFRA),
        (LocatorNotFoundError("Save"), {"heals": 2}, ResultStatus.BROKEN, ErrorCategory.INFRA),
        (ConfigError("no URL"), {}, ResultStatus.BROKEN, ErrorCategory.CONFIG),
        (RuntimeError("bug in our code"), {}, ResultStatus.BROKEN, ErrorCategory.INFRA),
        (SafetyViolationError("left staging"), {}, ResultStatus.BROKEN, ErrorCategory.SAFETY),
        (StepSkippedByHuman("feature off"), {}, ResultStatus.SKIPPED, ErrorCategory.SKIPPED),
        (None, {"skipped": True}, ResultStatus.SKIPPED, ErrorCategory.SKIPPED),
        (
            AssertionError("still wrong"),
            {"known_bug": "BUG-12"},
            ResultStatus.KNOWN_BUG,
            ErrorCategory.APP_BUG,
        ),
        (None, {"known_bug": "BUG-12"}, ResultStatus.FAILED, ErrorCategory.RESULT),  # strict xfail
        (SafetyViolationError("x"), {"known_bug": "BUG-12"}, ResultStatus.BROKEN, ErrorCategory.SAFETY),
        # a known-bug test that broke for another reason never reached the bug: broken, not green
        (
            LocatorNotFoundError("Save gone"),
            {"known_bug": "BUG-12"},
            ResultStatus.BROKEN,
            ErrorCategory.INFRA,
        ),
        (ConfigError("bad"), {"known_bug": "BUG-12"}, ResultStatus.BROKEN, ErrorCategory.CONFIG),
        (RuntimeError("our bug"), {"known_bug": "BUG-12"}, ResultStatus.BROKEN, ErrorCategory.INFRA),
        (ResultNotMetError("x"), {"known_bug": "BUG-12"}, ResultStatus.KNOWN_BUG, ErrorCategory.APP_BUG),
        (AppBehaviourError("x"), {"known_bug": "BUG-12"}, ResultStatus.KNOWN_BUG, ErrorCategory.APP_BUG),
        # pytest.fail("total is wrong") is a failed check, like an assert
        (_failed("total is wrong"), {}, ResultStatus.FAILED, ErrorCategory.RESULT),
        (_failed("total is wrong"), {"known_bug": "BUG-12"}, ResultStatus.KNOWN_BUG, ErrorCategory.APP_BUG),
    ],
)
def test_the_classifier_says_what_an_ending_means(
    error: BaseException | None, kw: dict[str, object], status: ResultStatus, category: ErrorCategory | None
) -> None:
    assert classify(error, **kw) == (status, category)  # type: ignore[arg-type]


def test_exit_codes_follow_the_orchestrator_rules() -> None:
    ok = RunReport("r1", [outcome("t::a", "a"), outcome("t::b", "b", heals=1)])
    ok.add(outcome("t::c", "c", AssertionError("x"), known_bug="BUG-1"))
    assert ok.exit_code() is ExitCode.OK  # passed + healed + known_bug count as pass (D-41)
    ok.add(outcome("t::d", "d", skipped=True))
    assert ok.exit_code() is ExitCode.TEST_FAILURES  # skipped is not a pass
    ok.add(outcome("t::e", "e", SafetyViolationError("left staging")))
    assert ok.exit_code() is ExitCode.SAFETY_VIOLATION  # safety wins


def test_a_known_bug_that_no_longer_fails_is_reported() -> None:
    result = outcome("t::kb", "kb", known_bug="BUG-7")
    assert result.status is ResultStatus.FAILED and "BUG-7 did not reproduce" in result.message


def test_every_run_file_is_written_and_has_no_secrets(tmp_path: Path) -> None:
    report = RunReport("run-42")
    report.add(
        outcome("tests/ui/admin/test_x.py::test_ok", "Admin sees the list", duration_s=1.5, module="demo")
    )
    report.add(
        outcome(
            "tests/ui/admin/test_x.py::test_bug",
            "Status goes Live",
            AppBehaviourError("login with Sup3r-Secret-Pw shows <b>Draft</b>"),
            module="demo",
            evidence=("troubles/test_bug-1.png",),
        )
    )
    report.add(outcome("tests/ui/admin/test_x.py::test_broke", "Save works", LocatorNotFoundError("Save")))
    files = report.write(tmp_path)
    everything = "".join(p.read_text(encoding="utf-8") for p in files.values())
    assert "Sup3r-Secret-Pw" not in everything
    assert "<b>Draft</b>" not in files["html"].read_text(encoding="utf-8")  # escaped, never live HTML
    suite = ET.fromstring(files["junit"].read_bytes())
    assert (suite.get("tests"), suite.get("failures"), suite.get("errors")) == ("3", "1", "1")
    assert json.loads(files["json"].read_text(encoding="utf-8"))["exit_code"] == 1
    summary = files["summary"].read_text(encoding="utf-8")
    assert "Needs attention" in summary and "test_bug" in summary and "test_broke" in summary


def test_bug_reports_only_for_app_bugs() -> None:
    bug = outcome(
        "t::live",
        "Service goes live",
        AppBehaviourError("status stays Draft"),
        module="services",
        tcms_id="TC-9",
    )
    text = bug_report(
        bug, steps=["Open service 7", "Click Make live"], expected="Status Live", environment="staging"
    )
    assert "1. Open service 7" in text and "status stays Draft" in text and "TC-9" in text
    with pytest.raises(ValueError, match="app bugs"):
        bug_report(
            outcome("t::b", "b", LocatorNotFoundError("x")), steps=[], expected="", environment="staging"
        )


def test_a_run_where_nothing_ran_is_never_green(tmp_path: Path) -> None:
    empty = RunReport("r-empty")
    assert empty.exit_code() is ExitCode.STAGE_FAILURE  # a selection typo must not pass in Jenkins
    assert "No tests ran" in empty.summary()


def test_junit_is_valid_xml_with_colour_codes_and_control_characters() -> None:
    report = RunReport("r-xml")
    message = "locator not found\n\x1b[2mcall log:\x1b[22m waiting for \x00 \x0b button"
    report.add(outcome("t::broke\x1b[31m", "broke", LocatorNotFoundError(message)))
    xml = report.junit()
    case = ET.fromstring(xml).find("testcase")  # Jenkins' parser fails on 0x1b, 0x00, 0x0b
    assert case is not None and case.get("name") == "broke"
    error = case.find("error")
    assert error is not None and error.text is not None
    assert "call log: waiting for" in error.text and "\n" in error.text  # newlines kept


def test_no_bug_report_for_a_known_bug_that_no_longer_reproduces() -> None:
    fixed = outcome("t::kb", "kb", known_bug="SG-42")
    with pytest.raises(ValueError, match="no longer reproduces"):
        bug_report(fixed, steps=[], expected="", environment="staging")
    still = outcome("t::kb", "kb", AssertionError("total wrong"), known_bug="SG-42")
    assert "SG-42" in bug_report(still, steps=["open"], expected="ok", environment="staging")


def test_every_report_file_is_redacted(
    tmp_path: Path, repo_copy: Path, env_file: Callable[[str], Path]
) -> None:
    """A vendor account in a parametrized test id, a name or an evidence path never reaches a
    report, also for an outcome built without outcome()."""
    init_settings(
        env_file("ALLOWED_HOSTS=127.0.0.1\nVENDOR_USERS=vendor.one@acme-test.com\n"), root_dir=repo_copy
    )
    report = RunReport("r-redact")
    report.add(outcome("t::test_login[vendor.one@acme-test.com]", "login vendor.one@acme-test.com"))
    report.add(
        TestOutcome(
            test_id="t::x[vendor.one@acme-test.com]",
            name="x",
            status=ResultStatus.FAILED,
            message="vendor.one@acme-test.com saw 500",
            evidence=("shots/vendor.one@acme-test.com.png",),
        )
    )
    secret = "vendor.one@acme-test.com"
    report.add(  # every text field, not only the ones known today
        TestOutcome(
            test_id="t::y",
            name="y",
            status=ResultStatus.BROKEN,
            module=secret,
            panel=secret,
            tcms_id=secret,
            error_code=secret,
            known_bug=secret,
        )
    )
    report.add(  # a list given where a tuple is typed (outcome(**details) is untyped): any container
        TestOutcome(test_id="t::z", name="z", status=ResultStatus.BROKEN, evidence=[f"shots/{secret}.png"])  # type: ignore[arg-type]
    )
    for path in report.write(tmp_path).values():
        assert "vendor.one@acme-test.com" not in path.read_text(encoding="utf-8"), path.name


def _plain_assert() -> AssertionError:
    status = "Draft"
    try:
        assert status == "Live", "status"
    except AssertionError as exc:
        return exc
    raise RuntimeError("assert did not raise")


def test_a_playwright_expect_on_a_missing_element_is_broken_not_the_app(shared_browser: Browser) -> None:
    """Playwright's expect() raises a plain AssertionError when the LOCATOR matches nothing: that
    is our test breaking, never 'the app is wrong', and never a green known bug."""
    page = shared_browser.new_page()
    try:
        page.set_content("<p>new layout</p>")
        try:
            pw_expect(page.locator("#old-id")).to_have_text("x", timeout=200)
        except AssertionError as exc:
            missing = exc
        else:
            raise RuntimeError("expect did not raise")
    finally:
        page.close()
    assert classify(missing) == (ResultStatus.BROKEN, ErrorCategory.INFRA)
    assert classify(missing, known_bug="BUG-7") == (ResultStatus.BROKEN, ErrorCategory.INFRA)
    # a plain assert in the test is still the app's result
    assert classify(_plain_assert()) == (ResultStatus.FAILED, ErrorCategory.RESULT)
    assert classify(_plain_assert(), known_bug="BUG-7") == (ResultStatus.KNOWN_BUG, ErrorCategory.APP_BUG)


def test_pytest_xfail_is_not_judged_never_a_failure_or_known_bug() -> None:
    """pytest.xfail() is pytest's Failed underneath: it must still mean 'not run to a verdict'."""
    try:
        pytest.xfail("environment not ready")
    except BaseException as exc:
        xfailed = exc
    assert classify(xfailed) == (ResultStatus.SKIPPED, ErrorCategory.SKIPPED)
    assert classify(xfailed, known_bug="BUG-7") == (ResultStatus.SKIPPED, ErrorCategory.SKIPPED)
    assert classify(_failed("boom")) == (ResultStatus.FAILED, ErrorCategory.RESULT)  # fail() unchanged


def _assert_raised_in(module: str, filename: str) -> AssertionError:
    code = compile("def check():\n    assert False, 'internal'\n", filename, "exec")
    scope: dict[str, object] = {"__name__": module}
    exec(code, scope)
    try:
        scope["check"]()  # type: ignore[operator]
    except AssertionError as exc:
        return exc
    raise RuntimeError("no assert")


def test_an_assert_inside_our_core_or_a_library_is_broken_not_the_app() -> None:
    import sysconfig  # noqa: PLC0415

    library = str(Path(sysconfig.get_paths()["purelib"]) / "somelib" / "x.py")
    for error in (
        _assert_raised_in("sgauto.core.browser.accounts", "accounts.py"),
        _assert_raised_in("somelib.x", library),
    ):
        assert classify(error) == (ResultStatus.BROKEN, ErrorCategory.INFRA)
        assert classify(error, known_bug="BUG-7") == (ResultStatus.BROKEN, ErrorCategory.INFRA)
    in_test = _assert_raised_in("tests.ui.admin.test_orders", "tests/ui/admin/test_orders.py")
    assert classify(in_test) == (ResultStatus.FAILED, ErrorCategory.RESULT)
    installed_ui = str(Path(sysconfig.get_paths()["purelib"]) / "sgauto" / "ui" / "orders_page.py")
    in_ui = _assert_raised_in("sgauto.ui.admin.orders_page", installed_ui)  # Docker: pip-installed
    assert classify(in_ui) == (ResultStatus.FAILED, ErrorCategory.RESULT)


def test_a_test_s_own_pytest_raises_mismatch_judges_the_app() -> None:
    """pytest.raises(match=) raises its AssertionError inside pytest's code: still the test's
    own check, like 'DID NOT RAISE' (pytest's Failed)."""
    try:
        with pytest.raises(ValueError, match="409"):
            raise ValueError("server said 500")
    except AssertionError as exc:
        mismatch = exc
    assert classify(mismatch) == (ResultStatus.FAILED, ErrorCategory.RESULT)


def test_pytest_skip_is_skipped_never_broken() -> None:
    try:
        pytest.skip("feature flag off on staging")
    except BaseException as exc:  # pytest's Skipped is a BaseException
        skipped = exc
    assert classify(skipped) == (ResultStatus.SKIPPED, ErrorCategory.SKIPPED)
    assert classify(skipped, known_bug="BUG-1") == (ResultStatus.SKIPPED, ErrorCategory.SKIPPED)


def test_a_proven_missing_row_judges_the_app() -> None:
    """find_row says 'not there' only once the module's loaded proof holds: a verdict on the app."""
    from sgauto.core.errors import RowNotFoundError  # noqa: PLC0415

    missing = RowNotFoundError("no row with 'ORD-9'")
    assert classify(missing) == (ResultStatus.FAILED, ErrorCategory.RESULT)
    assert classify(missing, known_bug="BUG-3") == (ResultStatus.KNOWN_BUG, ErrorCategory.APP_BUG)
    assert not isinstance(missing, LocatorNotFoundError)


def test_an_assert_in_any_of_our_own_non_test_layers_is_broken() -> None:
    """Only the test layers (ui, domain, api, the tests) judge the app; a builder in
    sgauto.generators (installed editable, so not in a library folder) is our own code."""
    for module in ("sgauto.generators.vendor_data", "sgauto.some_future_layer.x"):
        error = _assert_raised_in(module, "C:/repo/src/sgauto/generators/vendor_data.py")
        assert classify(error) == (ResultStatus.BROKEN, ErrorCategory.INFRA), module
