"""BasePage (one screen) and BaseComponent (a region used on several screens).

    class ServiceDetailsPage(BasePage):
        route = routes.ADMIN_SERVICE_DETAILS

        @step(does="Make the service live", needs=..., result=has_text(L.STATUS, msg.LIVE))
        def make_live(self) -> None:
            self.click(L.GO_LIVE)

Pages hold no assertions and no test data; every action is a verified action.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any, ClassVar, Self

from playwright.sync_api import Page

from sgauto.core.actions import verified
from sgauto.core.actors import BaseActor
from sgauto.core.base.route import Route
from sgauto.core.config.loader import settings
from sgauto.core.errors import ConfigError
from sgauto.core.locators import Fingerprint, Scope, find, locate
from sgauto.core.steps.checks import Check, on_page


class _Actions:
    """Verified actions on the owner's page; fingerprints pass through `_fp` (scoping)."""

    page: Page

    def _fp(self, fp: Fingerprint, params: dict[str, Any]) -> Fingerprint:
        return fp.with_params(**params)

    def click(self, fp: Fingerprint, *, expect: Check | None = None, **params: Any) -> None:
        verified.click(self.page, self._fp(fp, params), expect=expect)

    def fill(self, fp: Fingerprint, value: str, *, expect_value: str | None = None, **params: Any) -> None:
        verified.fill(self.page, self._fp(fp, params), value, expect_value=expect_value)

    def select(self, fp: Fingerprint, option: str, **params: Any) -> None:
        verified.select(self.page, self._fp(fp, params), option)

    def check(self, fp: Fingerprint, checked: bool = True, **params: Any) -> None:
        verified.check(self.page, self._fp(fp, params), checked)

    def upload(self, fp: Fingerprint, files: Path | Sequence[Path], **params: Any) -> None:
        verified.upload(self.page, self._fp(fp, params), files)

    def text_of(self, fp: Fingerprint, **params: Any) -> str:
        """The element's visible text (whitespace normalised)."""
        loc = locate(self.page, self._fp(fp, params), enabled=False).locator
        return " ".join(loc.inner_text().split())

    def is_visible(self, fp: Fingerprint, **params: Any) -> bool:
        return find(self.page, self._fp(fp, params)) is not None


class BasePage(_Actions):
    route: ClassVar[Route]

    def __init__(self, actor: BaseActor):
        if not isinstance(getattr(type(self), "route", None), Route):
            raise ConfigError(f"{type(self).__name__} needs a class attribute route = Route(...)")
        self.actor = actor

    @property
    def page(self) -> Page:  # type: ignore[override]
        return self.actor.page

    @property
    def actor_name(self) -> str:
        return self.actor.name

    def open(self, **params: Any) -> Self:
        """Go to this page (host-guarded) and prove it is there: the URL is this route on its own
        panel, and the ready check holds (also without one: a redirect to /login is not this page).
        An actor only opens pages of its own panel (the path is joined to the actor's panel URL)."""
        actor_cfg = settings().actors.actors.get(self.actor.name)
        if actor_cfg is not None and actor_cfg.panel != self.route.panel:
            raise ConfigError(
                f"{type(self).__name__} is a '{self.route.panel}' panel page; actor "
                f"'{self.actor.name}' is logged in to the '{actor_cfg.panel}' panel"
            )
        here = on_page(self.route)  # URL on the route's panel (a panel typo: ConfigError) + ready
        self.actor.goto(self.route.url(**params), ready=lambda p: here.evaluate(p).ok)
        return self

    def is_ready(self) -> bool:
        return on_page(self.route).evaluate(self.page).ok


class BaseComponent(_Actions):
    """A region (table, form, dialog) inside a page; its locators are looked for inside `scope`."""

    def __init__(self, owner: BasePage | BaseComponent, scope: Scope):
        self.owner = owner
        self.scope = scope

    @property
    def page(self) -> Page:  # type: ignore[override]
        return self.owner.page

    @property
    def actor_name(self) -> str:
        return self.owner.actor_name

    def _fp(self, fp: Fingerprint, params: dict[str, Any]) -> Fingerprint:
        """Inside this component's scope, inside the owner's (nested components work)."""
        return self.owner._fp(fp.within(self.scope), params)
