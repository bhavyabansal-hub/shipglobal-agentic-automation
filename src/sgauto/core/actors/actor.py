"""BaseActor: one actor (admin_primary, vendor_secondary ...) with its own logged-in browser context.

Module flow groups attach in sgauto.ui.actors (admin.services.*); this class stays small.
"""

from __future__ import annotations

from collections.abc import Callable

from playwright.sync_api import BrowserContext, Page

from sgauto.core.browser.accounts import Account
from sgauto.core.browser.session import ActorSession
from sgauto.core.observe import Observation, Observer


class BaseActor:
    def __init__(self, session: ActorSession):
        self._session = session

    @property
    def name(self) -> str:
        return self._session.name

    @property
    def page(self) -> Page:
        return self._session.page

    @property
    def context(self) -> BrowserContext:
        return self._session.context

    @property
    def account(self) -> Account:
        return self._session.account

    @property
    def observer(self) -> Observer:
        return self._session.observer

    def goto(self, path: str, *, ready: Callable[[Page], bool] | None = None) -> None:
        self._session.navigator.goto(self.page, path, ready=ready)

    def observe(self, *, scope: str | None = None) -> Observation:
        return self.observer.observe(self.page, scope=scope)

    def close(self) -> None:
        self._session.close()

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.name}, {self.account!r})"
