"""Bug register (D-58): every app bug a run finds is kept, per module, for developers, and can be
run again on its own. No known bugs: a bug stays open until its test passes."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from pathlib import Path

import pytest

from sgauto.core import (
    BugRegister,
    BugStatus,
    ResultStatus,
    RunReport,
    TestLayer,
    TestOutcome,
    outcome,
)
from sgauto.core.config.loader import init_settings
from sgauto.core.errors import AppBehaviourError, LocatorNotFoundError, WaitTimeoutError
from sgauto.core.observe import add_secret

ORDERS_BUG = "tests/ui/vendor/orders/test_pay.py::test_paid_order_shows_paid"
WALLET_BUG = "tests/api/admin/wallet/test_raise.py::test_raise_needs_approval"


@pytest.fixture(autouse=True)
def _secrets(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    init_settings(env_file("ADMIN_PASSWORD=Sup3r-Secret-Pw\n"), root_dir=repo_copy)


def _run(run_id: str, *results: tuple[str, BaseException | None, str]) -> RunReport:
    """A run: (test id, how it ended, module)."""
    report = RunReport(run_id)
    for test_id, error, module in results:
        layer = TestLayer.API if "/api/" in test_id else TestLayer.UI
        report.add(
            outcome(
                test_id,
                test_id.rsplit("::", 1)[-1],
                error,
                module=module,
                panel="vendor" if "/vendor/" in test_id else "admin",
                layer=layer,
                tcms_id="TC-7",
            )
        )
    return report


def test_a_run_s_app_bugs_are_kept_by_module_and_only_app_bugs(tmp_path: Path) -> None:
    register = BugRegister(tmp_path / "bugs")
    register.record(
        _run(
            "run-1",
            (ORDERS_BUG, AppBehaviourError("status stays Unpaid"), "orders"),
            (WALLET_BUG, AssertionError("200 != 403"), "wallet"),
            ("tests/ui/admin/orders/test_list.py::test_broke", LocatorNotFoundError("Save"), "orders"),
            ("tests/ui/admin/orders/test_list.py::test_ok", None, "orders"),
        )
    )
    bugs = {b.test_id: b for b in register.bugs()}
    assert set(bugs) == {ORDERS_BUG, WALLET_BUG}  # a broken test is OUR problem, not an app bug
    assert bugs[ORDERS_BUG].status is BugStatus.OPEN and bugs[ORDERS_BUG].layer is TestLayer.UI
    assert bugs[WALLET_BUG].layer is TestLayer.API and bugs[WALLET_BUG].panel == "admin"
    assert "status stays Unpaid" in bugs[ORDERS_BUG].message and bugs[ORDERS_BUG].first_seen_run == "run-1"
    page = (tmp_path / "bugs" / "BUGS.md").read_text(encoding="utf-8")
    assert page.index("## orders") < page.index("## wallet")  # one section per module
    assert ORDERS_BUG in page and "TC-7" in page and "status stays Unpaid" in page
    saved = json.loads((tmp_path / "bugs" / "register.json").read_text(encoding="utf-8"))
    assert {b["test_id"] for b in saved["bugs"]} == {ORDERS_BUG, WALLET_BUG}


def test_a_bug_stays_open_until_its_test_passes_and_reopens_when_it_fails_again(tmp_path: Path) -> None:
    register = BugRegister(tmp_path / "bugs")
    register.record(_run("run-1", (ORDERS_BUG, AppBehaviourError("status stays Unpaid"), "orders")))
    register.record(_run("run-2", (ORDERS_BUG, AppBehaviourError("status stays Unpaid"), "orders")))
    (bug,) = register.bugs()
    assert (bug.first_seen_run, bug.last_seen_run, bug.runs_seen) == ("run-1", "run-2", 2)
    register.record(_run("run-3", (ORDERS_BUG, WaitTimeoutError("page slow"), "orders")))
    assert register.bugs()[0].status is BugStatus.OPEN  # broke for another reason: still unknown, open
    register.record(_run("run-4", (ORDERS_BUG, None, "orders")))
    (fixed,) = register.bugs()
    assert fixed.status is BugStatus.FIXED and fixed.fixed_in_run == "run-4"
    assert "## Fixed" in (tmp_path / "bugs" / "BUGS.md").read_text(encoding="utf-8")
    register.record(_run("run-5", (ORDERS_BUG, AppBehaviourError("status stays Unpaid"), "orders")))
    (again,) = register.bugs()
    assert again.status is BugStatus.OPEN and again.fixed_in_run == "" and again.runs_seen == 3


def test_open_bugs_can_be_picked_by_module_panel_and_layer(tmp_path: Path) -> None:
    register = BugRegister(tmp_path / "bugs")
    register.record(
        _run(
            "run-1",
            (ORDERS_BUG, AppBehaviourError("unpaid"), "orders"),
            (WALLET_BUG, AssertionError("200 != 403"), "wallet"),
        )
    )
    assert [b.test_id for b in register.open(module="orders")] == [ORDERS_BUG]
    assert [b.test_id for b in register.open(layer=TestLayer.API)] == [WALLET_BUG]
    assert [b.test_id for b in register.open(panel="vendor")] == [ORDERS_BUG]
    assert register.open(module="kyc") == []


def test_the_register_never_holds_a_secret(tmp_path: Path) -> None:
    """Also for an outcome built without outcome() (which redacts on its own): the run report
    redacts every field it is given, and the register is built only from it."""
    secret = "Sup3r-Secret-Pw"
    report = RunReport("run-1")
    report.add(
        TestOutcome(
            test_id=f"t::login[{secret}]",
            name=f"login {secret}",
            status=ResultStatus.FAILED,
            module="orders",
            message=f"login {secret} shows 500",
        )
    )
    given = TestOutcome(test_id=f"t::x[{secret}]", name="x", status=ResultStatus.FAILED, module="kyc")
    register = BugRegister(tmp_path / "bugs")
    register.record(report)
    register.record(RunReport("run-2", [given]))  # outcomes given to the constructor, not add()
    for path in (tmp_path / "bugs").iterdir():
        assert secret not in path.read_text(encoding="utf-8"), path.name
    assert len(register.bugs()) == 2  # both recorded, only redacted


def test_two_runs_writing_at_once_never_lose_a_bug(tmp_path: Path) -> None:
    """Two Jenkins jobs on one machine may finish together: the register is read, changed and
    written under an OS lock, so the second waits instead of overwriting the first."""
    folder = tmp_path / "bugs"
    first = BugRegister(folder)
    second = BugRegister(folder)
    first.record(_run("run-1", (ORDERS_BUG, AppBehaviourError("unpaid"), "orders")))
    with first.locked():  # job 1 is in the middle of writing
        done = threading.Event()
        worker = threading.Thread(
            target=lambda: (
                second.record(_run("run-2", (WALLET_BUG, AssertionError("200 != 403"), "wallet"))),
                done.set(),
            )
        )
        worker.start()
        assert not done.wait(0.5)  # job 2 waits for the lock
    worker.join(timeout=10)
    assert done.is_set()
    assert {b.test_id for b in BugRegister(folder).bugs()} == {ORDERS_BUG, WALLET_BUG}


def test_each_run_also_writes_its_own_bug_list(tmp_path: Path) -> None:
    files = _run(
        "run-9",
        (ORDERS_BUG, AppBehaviourError("unpaid"), "orders"),
        ("tests/ui/admin/orders/test_list.py::test_broke", LocatorNotFoundError("Save"), "orders"),
    ).write(tmp_path / "run-9")
    page = files["bugs"].read_text(encoding="utf-8")
    assert ORDERS_BUG in page and "test_broke" not in page  # app bugs only
    empty = RunReport("run-10", [outcome("t::ok", "ok")]).write(tmp_path / "run-10")
    assert "No app bugs" in empty["bugs"].read_text(encoding="utf-8")


def test_reading_the_register_waits_for_a_writer(tmp_path: Path) -> None:
    """Windows refuses to replace a file another process has open: `sgauto bugs` reading while a
    run writes would break that run. Reads take the same lock."""
    folder = tmp_path / "bugs"
    writer, reader = BugRegister(folder), BugRegister(folder)
    writer.record(_run("run-1", (ORDERS_BUG, AppBehaviourError("unpaid"), "orders")))
    seen: list[int] = []
    with writer.locked():
        worker = threading.Thread(target=lambda: seen.append(len(reader.open())))
        worker.start()
        worker.join(timeout=0.5)
        assert not seen  # still waiting for the lock
    worker.join(timeout=10)
    assert seen == [1]


def test_tests_that_differ_only_by_a_secret_stay_separate_bugs(tmp_path: Path) -> None:
    """Redacted ids collide (`test_pay[[secret]]`): the register keys on the REAL id (hashed, never
    shown), so account B passing never marks account A's bug fixed."""
    secret, other = "Sup3r-Secret-Pw", "vendor.two@acme-test.com"
    add_secret(other)
    failing = f"tests/ui/vendor/orders/test_pay.py::test_pay[{secret}]"
    passing = f"tests/ui/vendor/orders/test_pay.py::test_pay[{other}]"
    register = BugRegister(tmp_path / "bugs")
    register.record(
        _run("run-1", (failing, AppBehaviourError("unpaid"), "orders"), (passing, None, "orders"))
    )
    assert [b.status for b in register.bugs()] == [BugStatus.OPEN]  # merged with the pass: fixed
    register.record(_run("run-2", (failing, AppBehaviourError("unpaid"), "orders")))
    (bug,) = register.bugs()
    assert bug.status is BugStatus.OPEN and bug.runs_seen == 2  # the same bug in the next run
    assert bug.test_id.endswith("[[secret]]")  # both cases are shown alike: only the key tells them apart
    assert secret not in bug.test_id and secret not in bug.key and secret not in bug.node


def test_each_bug_keeps_a_node_pytest_can_run(tmp_path: Path) -> None:
    """A redacted id cannot be run: a bug keeps its full node id when it holds no secret, else
    its test function (all its cases run again; never `[[secret]]`)."""
    secret_case = "tests/ui/vendor/orders/test_pay.py::test_pay[Sup3r-Secret-Pw]"
    plain_case = "tests/api/admin/wallet/test_raise.py::test_raise[2]"
    register = BugRegister(tmp_path / "bugs")
    register.record(
        _run(
            "run-1",
            (secret_case, AppBehaviourError("unpaid"), "orders"),
            (plain_case, AssertionError("200 != 403"), "wallet"),
        )
    )
    nodes = {b.module: b.node for b in register.bugs()}
    assert nodes == {
        "orders": "tests/ui/vendor/orders/test_pay.py::test_pay",
        "wallet": "tests/api/admin/wallet/test_raise.py::test_raise[2]",
    }


def test_a_register_file_busy_for_a_moment_is_written_anyway(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows: OneDrive, an antivirus or a previewer holding BUGS.md makes a replace fail with
    PermissionError for a moment. The write tries again instead of losing the run's bugs."""
    real_replace = Path.replace
    refused: list[str] = []

    def busy_twice(self: Path, target: Path) -> Path:
        if len(refused) < 2:
            refused.append(self.name)
            raise PermissionError(13, "file in use")
        return real_replace(self, target)

    monkeypatch.setattr(Path, "replace", busy_twice)
    register = BugRegister(tmp_path / "bugs")
    register.record(_run("run-1", (ORDERS_BUG, AppBehaviourError("unpaid"), "orders")))
    assert len(refused) == 2 and [b.test_id for b in register.bugs()] == [ORDERS_BUG]


def test_the_bug_key_is_never_redacted(tmp_path: Path) -> None:
    """The key is a hash (no secret in it): redacting a piece of it would merge or lose bugs."""
    report = RunReport("run-1", [outcome(ORDERS_BUG, "pay", AppBehaviourError("unpaid"), module="orders")])
    key = report.outcomes[0].key
    add_secret(key[:6])  # a secret that happens to match a piece of the hash
    again = RunReport("run-2", [outcome(ORDERS_BUG, "pay", AppBehaviourError("unpaid"), module="orders")])
    assert again.outcomes[0].key == key
