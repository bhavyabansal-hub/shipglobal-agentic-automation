"""Browser lifecycle for one worker process (actors-and-sessions.md, ARCHITECTURE.md §3).

- one Playwright + one browser per worker; one isolated BrowserContext per actor;
- logins saved as Playwright storage state in .auth/<env>/ and reused until they expire;
- modes: fresh (clean contexts), persistent (a saved profile per account), attach (connect to a
  Chrome on this machine started with --remote-debugging-port);
- every context gets the host guard and the observer (H4).
"""

from __future__ import annotations

import atexit
import itertools
import json
import logging
import os
import threading
import time
from collections.abc import Callable
from enum import Enum, auto
from pathlib import Path
from typing import Any

from playwright.sync_api import Browser as PwBrowser
from playwright.sync_api import BrowserContext, BrowserType, Error, Page, Playwright, sync_playwright

from sgauto.core.browser.accounts import Account, AccountPool, accounts_for
from sgauto.core.browser.navigator import Navigator
from sgauto.core.config.loader import Settings, settings
from sgauto.core.constants import S_PER_H, Browser, BrowserMode, seconds
from sgauto.core.errors import (
    ConfigError,
    LocatorNotFoundError,
    NotUniqueError,
    SessionExpiredError,
    WaitTimeoutError,
)
from sgauto.core.observe import Observer
from sgauto.core.state import worker_id
from sgauto.core.utils.file_lock import replace_file
from sgauto.core.wait import poll_until

log = logging.getLogger("sgauto.core.browser")

LoginFn = Callable[[Page, Account], None]  # fills the login form (given by the ui layer)
CheckFn = Callable[[Page], bool]  # True when the page shows it (a logged-in user / the login page)


# while the app moves (a redirect, a re-render) a sign may fail to look: "not yet", never an answer
_NOT_YET = (Error, LocatorNotFoundError, NotUniqueError)


class _LoginState(Enum):
    IN = auto()
    OUT = auto()


class ActorSession:
    """What one actor got: its context, page, account, observer and navigator."""

    def __init__(  # noqa: PLR0917 - built in one place only (SessionManager.open)
        self,
        name: str,
        account: Account,
        context: BrowserContext,
        page: Page,
        observer: Observer,
        navigator: Navigator,
        release: Callable[[], None],
    ):
        self.name = name
        self.account = account
        self.context = context
        self.page = page
        self.observer = observer
        self.navigator = navigator
        self._release = release
        self.closed = False
        self.profile: Path | None = None  # persistent mode: the profile folder in use

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            self.context.close()
        except Error:
            log.debug("context of %s was already closed", self.name)
        finally:
            self._release()


class SessionManager:
    """One per worker process. Start lazily, `close()` at worker teardown (also run at exit)."""

    def __init__(self, s: Settings | None = None, *, browser: PwBrowser | None = None):
        """`browser`: an already started browser to use (and NOT close), e.g. shared by tests."""
        self.s = s or settings()
        self._pw: Playwright | None = None
        self._browser: PwBrowser | None = browser
        self._owns_browser = browser is None
        self._pools: dict[str, AccountPool] = {}
        self._sessions: list[ActorSession] = []
        self._lock = threading.Lock()

    # --- browser --------------------------------------------------------------------------
    def _launch_kwargs(self) -> dict[str, Any]:
        return {"headless": self.s.headless}

    def browser(self) -> PwBrowser:
        """The worker's browser (not used in persistent mode, where each account has a profile)."""
        if self._browser is None:
            self._pw = self._pw or sync_playwright().start()
            if self.s.browser_mode is BrowserMode.ATTACH:
                if self.s.cdp_url is None:
                    raise ConfigError("BROWSER_MODE=attach needs CDP_URL (e.g. http://127.0.0.1:9222)")
                self._browser = self._pw.chromium.connect_over_cdp(self.s.cdp_url)
            else:
                self._browser = self._launch(self._pw)
        return self._browser

    def _engine(self, pw: Playwright) -> tuple[BrowserType, str | None]:
        """(browser type, channel) for the configured browser."""
        channel = self.s.root.defaults.session.chromium_channel
        match self.s.browser:
            case Browser.CHROMIUM:
                return pw.chromium, channel
            case Browser.MSEDGE:
                return pw.chromium, Browser.MSEDGE.value
            case Browser.FIREFOX:
                return pw.firefox, None
            case Browser.WEBKIT:
                return pw.webkit, None

    def _launch(self, pw: Playwright) -> PwBrowser:
        engine, channel = self._engine(pw)
        try:
            return engine.launch(channel=channel, **self._launch_kwargs())
        except Error:
            if channel is None or self.s.browser is Browser.MSEDGE:
                raise
            log.warning("installed %s not found; using Playwright's own Chromium", channel)
            return engine.launch(**self._launch_kwargs())

    def check_browser(self) -> str:
        """Preflight / doctor: start the configured browser once (headless, or connect in attach
        mode), say which one ran, and close it. Raises playwright Error when none can start."""
        with sync_playwright() as pw:
            if self.s.browser_mode is BrowserMode.ATTACH:
                if self.s.cdp_url is None:
                    raise ConfigError("BROWSER_MODE=attach needs CDP_URL (e.g. http://127.0.0.1:9222)")
                # never .close() it: on a CDP connection that may close the person's contexts.
                # Leaving sync_playwright() drops the connection; their Chrome stays as it was.
                version = pw.chromium.connect_over_cdp(self.s.cdp_url).version
                return f"attached Chrome {version}"
            engine, channel = self._engine(pw)
            try:
                browser = engine.launch(channel=channel, headless=True)
                what = f"{self.s.browser.value} ({channel or 'bundled'})"
            except Error:
                # persistent mode launches the channel itself, with no fallback: say so here too
                if (
                    channel is None
                    or self.s.browser is Browser.MSEDGE
                    or self.s.browser_mode is BrowserMode.PERSISTENT
                ):
                    raise
                browser = engine.launch(headless=True)
                what = f"{self.s.browser.value} (Playwright's own; installed {channel} not found)"
            version = browser.version
            browser.close()
            return f"{what} {version}"

    # --- accounts -------------------------------------------------------------------------
    def _account(self, actor: str) -> tuple[Account, Callable[[], None]]:
        cfg = self.s.actors.actors.get(actor)
        if cfg is None:
            raise ConfigError(f"unknown actor '{actor}' (see config/root.yaml)")
        accounts = accounts_for(actor, self.s)
        if not cfg.lease:
            return accounts[0], lambda: None
        limits = self.s.root.defaults.session
        with self._lock:
            pool = self._pools.get(actor) or AccountPool(
                accounts,
                self.s.root_dir / ".locks" / actor,
                wait_s=limits.lease_wait_s,
                poll_s=seconds(self.s.timing.lease_poll),
            )
            self._pools[actor] = pool
        account = pool.acquire()
        return account, lambda: pool.release(account)

    def _auth_file(self, account: Account) -> Path:
        return self.s.root_dir / ".auth" / self.s.environment / f"{account.key}.json"

    def _saved_login(self, account: Account) -> str | None:
        path = self._auth_file(account)
        if not path.is_file():
            return None
        age_h = (time.time() - path.stat().st_mtime) / S_PER_H
        return str(path) if age_h <= self.s.root.defaults.session.auth_max_age_h else None

    # --- contexts -------------------------------------------------------------------------
    def _context(self, account: Account, base_url: str) -> tuple[BrowserContext, Path | None]:
        """The actor's context, and its profile folder in persistent mode."""
        viewport = self.s.root.defaults.viewport
        options: dict[str, Any] = {
            "base_url": base_url,
            "viewport": {"width": viewport.width, "height": viewport.height},
        }
        if self.s.browser_mode is BrowserMode.PERSISTENT:
            self._pw = self._pw or sync_playwright().start()
            engine, channel = self._engine(self._pw)
            profile = self._profile(account)
            context = engine.launch_persistent_context(
                str(profile), channel=channel, **self._launch_kwargs(), **options
            )
            return context, profile
        saved = self._saved_login(account)
        if saved is not None:
            try:
                return self.browser().new_context(storage_state=saved, **options), None
            except Error:  # damaged file: forget it and log in again
                log.warning("saved login for %s could not be read; logging in again", account.key)
                self.forget_login(account)
        return self.browser().new_context(**options), None

    def _profile(self, account: Account) -> Path:
        """Persistent mode: a profile folder per account AND worker, and a second one when the same
        account is open twice at once (Chrome cannot share a profile folder)."""
        base = self.s.root_dir / ".browser-profiles" / self.s.environment
        with self._lock:
            used = {s.profile for s in self._sessions if not s.closed}
            return next(
                folder
                for n in itertools.count(1)
                if (folder := base / f"{account.key}-{worker_id()}-{n}") not in used
            )

    def _save_login(self, context: BrowserContext, account: Account) -> None:
        """Atomic: write a temp file, then replace, so another worker never reads half a file."""
        path = self._auth_file(account)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.stem}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(context.storage_state()), encoding="utf-8")
        replace_file(tmp, path)

    def open(
        self,
        actor: str,
        *,
        login: LoginFn,
        is_logged_in: CheckFn,
        is_logged_out: CheckFn,
        login_path: str,
        start_path: str = "/",
        ready: CheckFn | None = None,
    ) -> ActorSession:
        """An actor with its own context, logged in (saved login reused when still valid).
        `login_path`: the panel's login page, from the module's routes (domain/routes, D-56).
        `is_logged_in` / `is_logged_out`: the panel's signs (a user shown / its login form). The
        panels draw after the page loads, so the core waits for one clear sign, never a guess (D-64)."""
        cfg = self.s.actors.actors.get(actor)
        if cfg is None:
            raise ConfigError(f"unknown actor '{actor}' (see config/root.yaml)")
        base_url = self.s.panel_url(cfg.panel)  # ConfigError when its URL is not set
        account, release = self._account(actor)
        context: BrowserContext | None = None
        profile: Path | None = None
        try:
            context, profile = self._context(account, base_url)
            timeouts = self.s.root.defaults.timeouts_ms
            context.set_default_timeout(timeouts.action)
            context.set_default_navigation_timeout(timeouts.navigation)
            observer = Observer(
                context,
                actor,
                keep=self.s.root.defaults.session.observer_events,
                allowed_hosts=self.s.allowed_hosts,
            )
            navigator = Navigator(base_url, observer, self.s.allowed_hosts, seconds(timeouts.navigation))
            page = context.pages[0] if context.pages else context.new_page()
            navigator.goto(page, start_path)
            wait_s = seconds(timeouts.navigation)
            if _login_state(page, is_logged_in, is_logged_out, wait_s, actor) is _LoginState.OUT:
                navigator.goto(page, login_path)
                login(page, account)
                try:
                    poll_until(
                        lambda: is_logged_in(page),
                        timeout_s=wait_s,
                        interval_s=seconds(self.s.timing.poll),
                        message=f"actor '{actor}' is logged in",
                        retry_on=_NOT_YET,
                    )
                except WaitTimeoutError:
                    raise SessionExpiredError(
                        f"login failed for actor '{actor}' (account {account.key})"
                    ) from None
                if self.s.browser_mode is not BrowserMode.PERSISTENT:
                    self._save_login(context, account)
                navigator.goto(page, start_path)  # back to the start: shown logged in there too
                if _login_state(page, is_logged_in, is_logged_out, wait_s, actor) is _LoginState.OUT:
                    raise SessionExpiredError(
                        f"login for actor '{actor}' (account {account.key}) did not hold on {start_path}"
                    )
            if ready is not None:  # with a fresh OR a reused login
                navigator.wait_ready(page, ready, start_path)
        except BaseException:
            if context is not None:
                try:
                    context.close()
                except Error:
                    log.debug("context already closed")
            release()
            raise
        session = ActorSession(actor, account, context, page, observer, navigator, release)
        session.profile = profile
        with self._lock:
            self._sessions.append(session)
        return session

    def forget_login(self, account: Account) -> None:
        """Drop a saved login (after it stopped working)."""
        self._auth_file(account).unlink(missing_ok=True)

    def close(self) -> None:
        with self._lock:
            sessions, self._sessions = self._sessions, []
            pools = list(self._pools.values())
        for session in sessions:
            session.close()
        for pool in pools:
            pool.release_all()
        try:
            closable = self._owns_browser and self.s.browser_mode is not BrowserMode.ATTACH
            if self._browser is not None and closable:
                self._browser.close()  # never the user's own Chrome (attach) or a borrowed one
        except Error:
            log.debug("browser already closed")
        finally:
            self._browser = None
            if self._pw is not None:
                self._pw.stop()
                self._pw = None


def _login_state(
    page: Page, is_logged_in: CheckFn, is_logged_out: CheckFn, wait_s: float, actor: str
) -> _LoginState:
    """Wait for one clear sign: a logged-in user, or the login page. Page errors while the app
    moves (a redirect) mean "not yet"; neither sign in time = WaitTimeoutError, never a guess."""

    def state() -> _LoginState | None:
        if is_logged_in(page):
            return _LoginState.IN
        return _LoginState.OUT if is_logged_out(page) else None

    return poll_until(
        state,
        timeout_s=wait_s,
        interval_s=seconds(settings().timing.poll),
        message=f"actor '{actor}': the start page shows a logged-in user or the login page",
        retry_on=_NOT_YET,
    )


_current: tuple[int, SessionManager] | None = None
_current_lock = threading.Lock()


def sessions() -> SessionManager:
    """This worker's SessionManager (one per process); closed automatically at exit."""
    global _current  # noqa: PLW0603 - one per process by design
    with _current_lock:
        if _current is None or _current[0] != os.getpid():
            _current = (os.getpid(), SessionManager())
            atexit.register(_current[1].close)
        return _current[1]


def close_sessions() -> None:
    """Close this worker's browsers (pytest session end, like `close_database`). Never starts
    one; a manager inherited from a parent process is forgotten, not closed (it is not ours)."""
    global _current
    with _current_lock:
        current, _current = _current, None
    if current is not None and current[0] == os.getpid():
        current[1].close()
