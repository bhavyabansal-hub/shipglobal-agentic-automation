"""Browser sessions, logins, leases, navigator and observer, tested with a REAL browser against a
tiny fake web app on 127.0.0.1 (no staging needed)."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from playwright.sync_api import Browser as PwBrowser
from playwright.sync_api import Error, Page

from sgauto.core.actors import BaseActor
from sgauto.core.browser import Account, AccountPool, SessionManager, accounts_for, close_sessions
from sgauto.core.browser import session as session_module
from sgauto.core.config.loader import init_settings, read_yaml
from sgauto.core.errors import (
    ConfigError,
    LocatorNotFoundError,
    NotUniqueError,
    PreconditionError,
    SafetyViolationError,
    SessionExpiredError,
    WaitTimeoutError,
)
from sgauto.core.events import SafetyViolation, bus
from sgauto.core.observe import redact, stays_on_staging

HOME = """<h1>Home</h1><p id=who></p><a id=away href="http://localhost:{port}/outside">away</a>
<script>
  const sid = document.cookie.split('; ').find(c => c.startsWith('sid='));
  setTimeout(() => {{ document.getElementById('who').textContent =  // drawn late, like staging
    sid ? 'Welcome ' + decodeURIComponent(sid.slice(4)) : 'Please log in'; }}, 300);
</script>"""
LOGIN = """<h1>Login</h1><input id=user aria-label=User><input id=pass type=password aria-label=Password>
<button onclick="document.cookie='sid='+encodeURIComponent(user.value)+'; path=/';
  location.href='./'">Sign in</button>"""
BROKEN = """<h1>Orders</h1><div role=alert>Something went wrong</div>
<script>console.error('boom in console'); fetch('/missing');
  setTimeout(() => { throw new Error('page crashed'); });</script>"""
DIALOG = """<h1>Delete</h1><p id=answer>none</p>
<button onclick="answer.textContent = 'confirmed: ' + confirm('Delete it?')">Delete</button>"""


LOCAL_NAVIGATION_MS = 5000  # the fake app is local: a failed login is known in 5 s, not 30


class App(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        port = self.server.server_address[1]  # type: ignore[attr-defined]
        path = self.path.split("?")[0]
        pages = {"login": LOGIN, "broken": BROKEN, "dialog": DIALOG, "outside": "<h1>Production!</h1>"}
        name = path.rstrip("/").rsplit("/", 1)[-1]
        if path == "/missing":
            self.send_response(404)
            self.end_headers()
            return
        body = pages.get(name, HOME.format(port=port)).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        return None


@pytest.fixture(scope="module")
def app() -> Iterator[int]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), App)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1]
    server.shutdown()


@pytest.fixture
def manager(  # noqa: PLR0917 (pytest fixtures)
    app: int,
    repo_copy: Path,
    env_file: Callable[[str], Path],
    stage: Callable[..., Path],
    actors: Callable[..., Path],
    shared_browser: PwBrowser,
) -> Iterator[SessionManager]:
    base = f"http://127.0.0.1:{app}"
    stage(panels={"admin": f"{base}/admin/", "vendor": f"{base}/vendor/"})
    actors(
        admin=[("admin.person@example.com", "admin-pw-123")],
        approver=[("approver.person@example.com", "appr-pw-123")],
        vendor=[("vendor.one@example.com", "vend-pw-123"), ("vendor.two@example.com", "vend-pw-123")],
    )
    root = repo_copy / "config" / "root.yaml"
    data = read_yaml(root)
    data["defaults"]["timeouts_ms"]["navigation"] = LOCAL_NAVIGATION_MS
    root.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    init_settings(env_file("SG_RUN_ID=test-run-001\n"), root_dir=repo_copy)
    m = SessionManager(browser=shared_browser)
    yield m
    m.close()


logins: list[str] = []


login_pages: list[str] = []


def login(page: Page, account: Account) -> None:
    logins.append(account.user)
    login_pages.append(page.url)
    page.get_by_label("User").fill(account.user)
    page.get_by_label("Password").fill(account.password.get_secret_value())
    page.get_by_role("button", name="Sign in").click()
    page.wait_for_url("**/")


def is_logged_in(page: Page) -> bool:
    who = page.locator("#who")
    return who.count() == 1 and (who.text_content() or "").startswith("Welcome")


def is_logged_out(page: Page) -> bool:
    """The app says so: 'Please log in', or its login form is shown."""
    who = page.locator("#who")
    return (who.count() == 1 and who.text_content() == "Please log in") or page.locator("#user").count() == 1


def open_actor(m: SessionManager, name: str, **kw: object) -> BaseActor:
    kw.setdefault("login_path", "/login")
    return BaseActor(m.open(name, login=login, is_logged_in=is_logged_in, is_logged_out=is_logged_out, **kw))  # type: ignore[arg-type]


# --- sessions and logins -----------------------------------------------------------------------


def test_each_actor_has_its_own_logged_in_browser(manager: SessionManager) -> None:
    admin, vendor = open_actor(manager, "admin"), open_actor(manager, "vendor")
    assert admin.page.locator("#who").text_content() == "Welcome admin.person@example.com"
    assert vendor.page.locator("#who").text_content().startswith("Welcome vendor.")  # type: ignore[union-attr]
    assert admin.context is not vendor.context  # no shared cookies, no logout to switch users


def test_saved_login_is_reused_until_it_is_too_old(manager: SessionManager, repo_copy: Path) -> None:
    logins.clear()
    open_actor(manager, "admin").close()
    open_actor(manager, "admin").close()
    assert len(logins) == 1  # second time: saved login reused, no login form
    saved = next((repo_copy / ".auth" / "staging").glob("*.json"))
    old = time.time() - 9 * 3600  # older than auth_max_age_h (8)
    os.utime(saved, (old, old))
    open_actor(manager, "admin").close()
    assert len(logins) == 2  # too old: logged in again


def test_the_login_page_comes_from_the_module_not_from_config(manager: SessionManager) -> None:
    """D-56: no login_route in root.yaml; the module's code says where its login page is
    (domain/routes/<module>.py), so every panel and its routes live in one place."""
    login_pages.clear()
    open_actor(manager, "vendor", login_path="/auth/login").close()
    assert login_pages and login_pages[0].endswith("/vendor/auth/login")


def test_saved_login_file_name_has_no_personal_data(manager: SessionManager, repo_copy: Path) -> None:
    open_actor(manager, "admin").close()
    names = [p.name for p in (repo_copy / ".auth").rglob("*.json")]
    assert names and not any("admin" in n or "@" in n for n in names)


def test_a_login_that_does_not_work_fails_clearly(manager: SessionManager) -> None:
    with pytest.raises(SessionExpiredError, match="login failed for actor 'admin'"):
        manager.open(
            "admin",
            login=lambda page, account: None,
            is_logged_in=is_logged_in,
            is_logged_out=is_logged_out,
            login_path="/login",
        )


def test_a_login_that_lands_late_is_waited_for(manager: SessionManager) -> None:
    """login() may return right after its click: the core waits for the logged-in sign (up to
    the navigation timeout), never judging the half-loaded page."""

    def quick_login(page: Page, account: Account) -> None:
        page.get_by_label("User").fill(account.user)
        page.get_by_label("Password").fill(account.password.get_secret_value())
        page.get_by_role("button", name="Sign in").click()  # no wait: the app is still moving

    admin = BaseActor(
        manager.open(
            "admin",
            login=quick_login,
            is_logged_in=is_logged_in,
            is_logged_out=is_logged_out,
            login_path="/login",
        )
    )
    assert is_logged_in(admin.page)


def test_a_sign_built_on_core_locators_may_say_not_found_while_the_app_moves(
    manager: SessionManager,
) -> None:
    """A panel's sign may use the core locators, which raise "not found" / "not unique" while the
    page redirects: that means "not yet", never a failed login."""
    calls = {"in": 0, "out": 0}

    def flaky(sign: Callable[[Page], bool], name: str) -> Callable[[Page], bool]:
        def check(page: Page) -> bool:
            calls[name] += 1
            if calls[name] <= 2:
                raise (
                    LocatorNotFoundError("dashboard title not found")
                    if name == "in"
                    else NotUniqueError("2 forms")
                )
            return sign(page)

        return check

    admin = BaseActor(
        manager.open(
            "admin",
            login=login,
            is_logged_in=flaky(is_logged_in, "in"),
            is_logged_out=flaky(is_logged_out, "out"),
            login_path="/login",
        )
    )
    assert is_logged_in(admin.page)


def test_a_start_page_that_shows_neither_sign_fails_clearly(manager: SessionManager) -> None:
    """Neither a logged-in user nor the login page: never guessed as either; a clear error."""
    with pytest.raises(WaitTimeoutError, match=r"admin.*a logged-in user or the login page"):
        open_actor(manager, "admin", start_path="/broken")


def test_the_session_manager_starts_its_own_browser_when_none_is_given(manager: SessionManager) -> None:
    result: list[bool] = []

    def run() -> None:  # Playwright allows one instance per thread: use a fresh thread
        own = SessionManager(manager.s)
        try:
            result.append(own.browser().is_connected())
        finally:
            own.close()
        result.append(own._browser is None)  # closed and forgotten

    worker = threading.Thread(target=run)
    worker.start()
    worker.join(timeout=60)
    assert result == [True, True]


def test_unknown_actor_or_missing_url(manager: SessionManager) -> None:
    with pytest.raises(ConfigError, match="unknown actor 'boss'"):
        manager.open(
            "boss", login=login, is_logged_in=is_logged_in, is_logged_out=is_logged_out, login_path="/login"
        )


# --- vendor account pool ------------------------------------------------------------------------


def test_vendors_get_different_accounts_and_give_them_back(manager: SessionManager) -> None:
    one, two = open_actor(manager, "vendor"), open_actor(manager, "vendor")
    assert one.account != two.account
    one.close()
    three = open_actor(manager, "vendor")
    assert three.account == one.account  # the returned account is leased again


def test_pool_waits_then_fails_clearly_when_all_accounts_are_busy(tmp_path: Path) -> None:
    pool = AccountPool([Account("a@x.com", "pw")], tmp_path, wait_s=0.6, poll_s=0.05)  # type: ignore[arg-type]
    with pool.lease(), pytest.raises(PreconditionError, match="no free account among 1"):
        pool.acquire()


def test_lock_of_a_crashed_process_is_free_again(tmp_path: Path) -> None:
    """Another process takes the account and dies without giving it back: the OS frees the lock."""
    account = Account("a@x.com", "pw")  # type: ignore[arg-type]
    crash = (
        "import os, sys; from pathlib import Path; from pydantic import SecretStr;"
        "from sgauto.core.browser.accounts import Account, AccountPool;"
        f"p = AccountPool([Account('a@x.com', SecretStr('pw'))], Path(r'{tmp_path}'), wait_s=1, poll_s=0.05);"
        "p.acquire(); print('held', flush=True); sys.stdin.readline(); os._exit(1)"
    )
    holder = subprocess.Popen(
        [sys.executable, "-c", crash], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    )
    try:
        assert holder.stdout is not None and holder.stdout.readline().strip() == "held"
        pool = AccountPool([account], tmp_path, wait_s=0.6, poll_s=0.05)
        with pytest.raises(PreconditionError):
            pool.acquire()  # really held by the other process
        holder.stdin.close()  # type: ignore[union-attr]  # the other process "crashes"
        holder.wait(timeout=30)
        pool2 = AccountPool([account], tmp_path, wait_s=5, poll_s=0.05)
        assert pool2.acquire() == account
        pool2.release_all()
    finally:
        holder.kill()


def test_two_pools_on_the_same_folder_never_share_an_account(tmp_path: Path) -> None:
    accounts = [Account("a@x.com", "pw"), Account("b@x.com", "pw")]  # type: ignore[arg-type]
    first, second = (
        AccountPool(accounts, tmp_path, wait_s=0.6, poll_s=0.05),
        AccountPool(accounts, tmp_path, wait_s=0.6, poll_s=0.05),
    )
    taken = {first.acquire(), second.acquire()}
    assert len(taken) == 2
    with pytest.raises(PreconditionError):
        first.acquire()
    first.release_all()
    assert second.acquire() in accounts


def test_jenkins_shards_get_separate_vendor_accounts(
    manager: SessionManager,
    repo_copy: Path,
    env_file: Callable[[str], Path],
    actors: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SG_SHARD", "2/2")
    actors(vendor=[(f"v{i}@x.com", "pw12") for i in range(1, 5)])
    s = init_settings(env_file(""), root_dir=repo_copy)
    assert [a.user for a in accounts_for("vendor", s)] == ["v2@x.com", "v4@x.com"]
    monkeypatch.setenv("SG_SHARD", "3/3")
    actors(vendor=[("v1@x.com", "pw12"), ("v2@x.com", "pw12")])
    with pytest.raises(ConfigError, match="no account for shard 3/3"):
        accounts_for("vendor", init_settings(env_file(""), root_dir=repo_copy))


def test_account_name_is_never_printed(manager: SessionManager) -> None:
    vendor = open_actor(manager, "vendor")
    assert "@" not in repr(vendor) and "vendor." not in repr(vendor.account)


# --- navigator: host guard ---------------------------------------------------------------------


def test_navigator_refuses_a_non_staging_host_before_opening_it(manager: SessionManager, app: int) -> None:
    admin = open_actor(manager, "admin")
    with pytest.raises(SafetyViolationError):
        admin.goto(f"http://localhost:{app}/outside")
    assert "127.0.0.1" in admin.page.url  # never left


def test_a_click_that_leaves_staging_stops_the_next_step(manager: SessionManager) -> None:
    seen: list[SafetyViolation] = []
    bus().subscribe(seen.append, SafetyViolation)
    admin = open_actor(manager, "admin")
    admin.page.locator("#away").click()
    admin.page.wait_for_url("**/outside")
    with pytest.raises(SafetyViolationError, match="admin left staging"):
        admin.goto("/")
    assert seen and seen[0].actor == "admin"


def test_leaving_staging_on_the_last_click_fails_the_test(manager: SessionManager) -> None:
    """No next action to stop it: the test's end checks every actor (exit 3, never a pass)."""
    admin = open_actor(manager, "admin")
    with pytest.raises(SafetyViolationError, match="admin left staging"), stays_on_staging():
        admin.page.locator("#away").click()
        admin.page.wait_for_url("**/outside")


def test_a_failing_test_that_also_left_staging_is_a_safety_stop(manager: SessionManager) -> None:
    admin = open_actor(manager, "admin")
    with pytest.raises(SafetyViolationError), stays_on_staging():
        admin.page.locator("#away").click()
        admin.page.wait_for_url("**/outside")
        raise AssertionError("the test's own failure")


def test_leaving_staging_is_caught_even_when_the_actor_was_closed_first(manager: SessionManager) -> None:
    """Real actor fixtures close their browser before the test's end check runs."""
    admin = open_actor(manager, "admin")
    with pytest.raises(SafetyViolationError, match="admin left staging"), stays_on_staging():
        admin.page.locator("#away").click()
        admin.page.wait_for_url("**/outside")
        admin.close()


def test_only_the_test_that_left_staging_is_blamed(manager: SessionManager) -> None:
    """An actor that left staging in an earlier test does not fail the next one's end check (its
    next action still stops), and a test that stays on staging passes."""
    admin, vendor = open_actor(manager, "admin"), open_actor(manager, "vendor")
    admin.page.locator("#away").click()
    admin.page.wait_for_url("**/outside")
    with stays_on_staging():
        vendor.goto("/")


# --- observer ----------------------------------------------------------------------------------


def test_observer_sees_errors_failed_requests_and_messages(manager: SessionManager) -> None:
    admin = open_actor(manager, "admin")
    admin.goto("broken")
    admin.page.wait_for_timeout(300)  # let the page's own timer throw
    seen = admin.observe()
    assert "Something went wrong" in seen.visible_text
    assert any("boom in console" in e for e in seen.console_errors)
    assert any("page crashed" in e for e in seen.console_errors)
    assert any(r.endswith("/missing 404") for r in seen.failed_requests)
    assert 'heading "Orders"' in seen.aria


def test_observation_never_contains_account_names_or_passwords(manager: SessionManager) -> None:
    admin = open_actor(manager, "admin")
    seen = admin.observe()
    everything = repr(seen)
    assert "admin.person@example.com" not in everything
    assert "admin-pw-123" not in everything
    assert "Welcome [secret]" in seen.aria


def test_dialogs_are_dismissed_unless_an_answer_was_planned(manager: SessionManager) -> None:
    admin = open_actor(manager, "admin")
    admin.goto("dialog")
    admin.page.get_by_role("button", name="Delete").click()
    assert admin.page.locator("#answer").text_content() == "confirmed: false"
    admin.observer.expect_dialog(accept=True)
    admin.page.get_by_role("button", name="Delete").click()
    assert admin.page.locator("#answer").text_content() == "confirmed: true"
    assert admin.observe().dialogs == ["confirm: Delete it?", "confirm: Delete it?"]


# --- review fixes: ready check, damaged saved login, redaction, persistent profiles ------------


def test_ready_check_runs_also_when_the_saved_login_is_reused(manager: SessionManager) -> None:
    calls: list[str] = []

    def ready(page: Page) -> bool:
        calls.append(page.url)
        return True

    manager.open(
        "admin",
        login=login,
        is_logged_in=is_logged_in,
        is_logged_out=is_logged_out,
        login_path="/login",
        ready=ready,
    ).close()
    manager.open(
        "admin",
        login=login,
        is_logged_in=is_logged_in,
        is_logged_out=is_logged_out,
        login_path="/login",
        ready=ready,
    ).close()  # reused login
    assert len(calls) == 2


def test_a_page_error_during_the_ready_check_means_not_yet(manager: SessionManager) -> None:
    answers = [Error("Execution context was destroyed"), True]

    def ready(_: Page) -> bool:
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    manager.open(
        "admin",
        login=login,
        is_logged_in=is_logged_in,
        is_logged_out=is_logged_out,
        login_path="/login",
        ready=ready,
    ).close()
    assert answers == []


def test_a_damaged_saved_login_is_replaced_by_a_fresh_login(manager: SessionManager, repo_copy: Path) -> None:
    open_actor(manager, "admin").close()
    saved = next((repo_copy / ".auth" / "staging").glob("*.json"))
    saved.write_text("{ half a fi", encoding="utf-8")
    admin = open_actor(manager, "admin")
    assert is_logged_in(admin.page)
    assert not list((repo_copy / ".auth").rglob("*.tmp"))


def test_redaction_catches_encoded_and_other_case_forms(manager: SessionManager) -> None:
    text = (
        "user=admin.person%40example.com ADMIN.PERSON@EXAMPLE.COM admin.person%40example.com "
        "https://x/y?email=someone@else.com&page=2"
    )
    out = redact(text)
    assert "admin.person" not in out.lower()
    assert "someone@else.com" not in out
    assert "page=2" in out


def test_persistent_mode_gives_each_open_session_its_own_profile(
    manager: SessionManager, repo_copy: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BROWSER_MODE", "persistent")
    settings_now = init_settings(tmp_path / "test.env", root_dir=repo_copy)  # same .env as `manager`
    result: list[object] = []

    def run() -> None:  # persistent mode starts its own Playwright: use a fresh thread
        m = SessionManager(settings_now)
        try:
            one, two = (
                m.open(
                    "admin",
                    login=login,
                    is_logged_in=is_logged_in,
                    is_logged_out=is_logged_out,
                    login_path="/login",
                )
                for _ in range(2)
            )
            result.extend([one.profile, two.profile, is_logged_in(two.page)])
        finally:
            m.close()

    worker = threading.Thread(target=run)
    worker.start()
    worker.join(timeout=120)
    assert len(result) == 3 and result[0] != result[1] and result[2] is True


def test_doctor_in_attach_mode_never_closes_the_persons_chrome(
    repo_copy: Path, env_file: Callable[[str], Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    closed: list[str] = []

    class FakeChrome:
        version = "158.0"

        def close(self) -> None:
            closed.append("chrome")

    class FakePw:
        chromium = SimpleNamespace(connect_over_cdp=lambda _url: FakeChrome())

        def __enter__(self) -> FakePw:
            return self

        def __exit__(self, *_: object) -> None:
            return None

    monkeypatch.setattr(session_module, "sync_playwright", FakePw)
    init_settings(
        env_file("BROWSER_MODE=attach\nCDP_URL=http://127.0.0.1:9222\n"),
        root_dir=repo_copy,
    )
    assert "158.0" in SessionManager().check_browser()
    assert closed == []  # Browser.close() on a CDP connection may close the person's contexts


def test_doctor_in_persistent_mode_never_falls_back_to_another_browser(
    monkeypatch: pytest.MonkeyPatch, repo_copy: Path, env_file: Callable[[str], Path]
) -> None:
    """The run launches the installed channel with no fallback: doctor must not say OK on one."""

    def launch(channel: str | None = None, **_: object) -> object:
        if channel:
            raise Error(f"chromium distribution '{channel}' is not found")
        return SimpleNamespace(version="bundled", close=lambda: None)

    class FakePw:
        chromium = SimpleNamespace(launch=launch)

        def __enter__(self) -> FakePw:
            return self

        def __exit__(self, *_: object) -> None:
            return None

    monkeypatch.setattr(session_module, "sync_playwright", FakePw)
    init_settings(env_file("BROWSER_MODE=persistent\n"), root_dir=repo_copy)
    with pytest.raises(Error, match="not found"):
        SessionManager().check_browser()
    init_settings(env_file(""), root_dir=repo_copy)
    assert "Playwright's own" in SessionManager().check_browser()  # normal mode: the run falls back too


def test_close_sessions_closes_this_process_browsers_and_never_starts_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """pytest closes the worker's browsers when its session ends, like the DB (not only at exit,
    where stopping Playwright is fragile). Nothing started: nothing is started just to close it."""
    closed: list[str] = []
    mine = SimpleNamespace(close=lambda: closed.append("mine"))
    monkeypatch.setattr(session_module, "_current", None)
    close_sessions()
    assert session_module._current is None and closed == []
    monkeypatch.setattr(session_module, "_current", (os.getpid(), mine))
    close_sessions()
    assert closed == ["mine"] and session_module._current is None
    monkeypatch.setattr(session_module, "_current", (os.getpid() + 1, mine))  # a parent's, inherited
    close_sessions()
    assert closed == ["mine"] and session_module._current is None
