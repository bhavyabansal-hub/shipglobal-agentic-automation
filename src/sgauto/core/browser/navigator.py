"""Navigator: host guard -> goto -> host guard again (after redirects) -> wait for the ready signal.

The observer also watches every main-frame navigation (a click that leaves staging); the next
action stops with SafetyViolationError (`Observer.raise_if_unsafe()`).
"""

from __future__ import annotations

from collections.abc import Callable
from urllib.parse import urljoin

from playwright.sync_api import Error, Page

from sgauto.core.guards import assert_allowed_host
from sgauto.core.observe import Observer
from sgauto.core.wait import poll_until


class Navigator:
    def __init__(self, base_url: str, observer: Observer, allowed_hosts: tuple[str, ...], timeout_s: float):
        self.base_url = base_url.rstrip("/") + "/"
        self.observer = observer
        self.allowed_hosts = allowed_hosts
        self.timeout_s = timeout_s

    def url(self, path: str) -> str:
        return urljoin(self.base_url, path.lstrip("/"))

    def goto(self, page: Page, path: str, *, ready: Callable[[Page], bool] | None = None) -> None:
        """Open `path` of this panel. Refuses any host that is not staging, before and after."""
        self.observer.raise_if_unsafe()
        url = self.url(path)
        assert_allowed_host(url, list(self.allowed_hosts))
        page.goto(url, wait_until="domcontentloaded")
        assert_allowed_host(page.url, list(self.allowed_hosts))  # a redirect may leave staging
        if ready is not None:
            self.wait_ready(page, ready, path)

    def wait_ready(self, page: Page, ready: Callable[[Page], bool], label: str) -> None:
        """Poll the ready check; page errors during a redirect or re-render mean "not yet"."""
        poll_until(
            lambda: ready(page),
            timeout_s=self.timeout_s,
            message=f"page {label} is ready",
            retry_on=(Error,),
        )
