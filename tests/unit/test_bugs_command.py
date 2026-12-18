"""`python -m sgauto bugs`: the open bugs, per module, and running them again (D-58, D-59)."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from sgauto.cli import main
from sgauto.core import BugRegister, ExitCode, RunReport, TestLayer, add_secret, outcome, settings
from sgauto.core.config.loader import init_settings
from sgauto.core.errors import AppBehaviourError

ORDERS_BUG = "tests/ui/vendor/orders/test_pay.py::test_paid_order_shows_paid"
WALLET_BUG = "tests/api/admin/wallet/test_raise.py::test_raise_needs_approval"
KYC_TEST = "tests/ui/vendor/kyc/test_kyc.py::test_kyc"
MODULES = ("orders", "wallet", "kyc")

Ran = list[tuple[list[str], object]]


def _write_test(root: Path, node: str) -> None:
    """A real test file holding the node's function, so pytest (and the stale check) can find it."""
    file, function = node.split("::")
    path = root / file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"def {function.split('[')[0]}():\n    pass\n", encoding="utf-8")


@pytest.fixture
def register(
    repo_copy: Path, env_file: Callable[[str], Path], monkeypatch: pytest.MonkeyPatch
) -> BugRegister:
    monkeypatch.setenv("SG_ROOT", str(repo_copy))
    template = (repo_copy / "config" / "modules" / "services.yaml").read_text(encoding="utf-8")
    for module in MODULES:  # modules the config knows (a typo is refused)
        text = template.replace("module: services", f"module: {module}")
        (repo_copy / "config" / "modules" / f"{module}.yaml").write_text(text, encoding="utf-8")
    for node in (ORDERS_BUG, WALLET_BUG, KYC_TEST):
        _write_test(repo_copy, node)
    init_settings(env_file(""), root_dir=repo_copy)
    found = BugRegister(repo_copy / settings().root.defaults.reporting.bugs_dir)
    report = RunReport("run-1")
    for test_id, module, panel in ((ORDERS_BUG, "orders", "vendor"), (WALLET_BUG, "wallet", "admin")):
        report.add(
            outcome(test_id, "x", AppBehaviourError("wrong"), module=module, panel=panel, layer=TestLayer.UI)
        )
    found.record(report)
    return found


@pytest.fixture
def ran(monkeypatch: pytest.MonkeyPatch) -> Ran:
    """pytest is not really started: the command it would run, and where."""
    calls: Ran = []

    def fake_run(cmd: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
        calls.append((cmd, kw.get("cwd")))
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    return calls


def test_lists_the_open_bugs_of_one_module(register: BugRegister, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["bugs", "--module", "orders"]) == 0
    out = capsys.readouterr().out
    assert ORDERS_BUG in out and WALLET_BUG not in out
    assert "BUGS.md" in out  # where the full list for developers is


def test_runs_the_open_bugs_of_one_module_again(
    register: BugRegister, ran: Ran, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(register.folder)  # run from anywhere: node ids are relative to the repo root
    assert main(["bugs", "--module", "orders", "--rerun"]) == 0  # pytest's own exit code
    assert ran == [([sys.executable, "-m", "pytest", ORDERS_BUG], settings().root_dir)]


def test_nothing_to_run_is_said_clearly(register: BugRegister, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["bugs", "--module", "kyc", "--rerun"]) == int(ExitCode.OK)
    assert "no open bugs" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("args", "named"),
    [(["--module", "ordrs"], "module 'ordrs'"), (["--panel", "vendr"], "panel 'vendr'")],
)
def test_a_typo_in_a_module_or_panel_is_refused_never_no_open_bugs(
    args: list[str], named: str, register: BugRegister, ran: Ran, capsys: pytest.CaptureFixture[str]
) -> None:
    """A typo must not look like a clean result ("no open bugs", exit 0) to a person or Jenkins."""
    assert main(["bugs", *args, "--rerun"]) == int(ExitCode.STAGE_FAILURE)
    out = capsys.readouterr().out
    assert named in out and "no open bugs" not in out and not ran


def test_a_bug_whose_test_is_gone_is_named_and_the_others_still_run(
    register: BugRegister, ran: Ran, capsys: pytest.CaptureFixture[str]
) -> None:
    """A renamed or deleted test would make pytest stop before running any: it is named (the
    bug stays open for a person to check), the rest run, and the result is never green."""
    test_file = register.folder.parents[1] / ORDERS_BUG.split("::", maxsplit=1)[0]
    test_file.write_text("def test_renamed():\n    pass\n", encoding="utf-8")
    assert main(["bugs", "--rerun"]) == int(ExitCode.STAGE_FAILURE)  # pytest passed the rest: still red
    assert ran == [([sys.executable, "-m", "pytest", WALLET_BUG], settings().root_dir)]
    assert f"cannot run {ORDERS_BUG}" in capsys.readouterr().out


def test_a_function_with_several_bugs_runs_once(register: BugRegister, ran: Ran) -> None:
    secret_cases = RunReport("run-2")
    for account in ("vendor.one@acme-test.com", "vendor.two@acme-test.com"):
        add_secret(account)
        case = f"{KYC_TEST}[{account}]"
        secret_cases.add(outcome(case, "kyc", AppBehaviourError("wrong"), module="kyc"))
    register.record(secret_cases)
    assert main(["bugs", "--module", "kyc", "--rerun"]) == 0
    assert ran == [([sys.executable, "-m", "pytest", KYC_TEST], settings().root_dir)]
