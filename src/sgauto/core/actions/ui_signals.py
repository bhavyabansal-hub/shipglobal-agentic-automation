"""UI signals: page busy (loaders), toasts. No fixed sleeps: everything polls a real signal.

Waiting for a toast is `verified.click(..., expect=toast_shown(text))` or a step's `result=`:
they look before the action, so an old toast never counts (a wait after the action cannot).

Loader selectors are product-specific: the ui layer registers them with `set_loaders()`.
"""

from __future__ import annotations

from playwright.sync_api import Error, Page

from sgauto.core.config.loader import settings
from sgauto.core.constants import seconds
from sgauto.core.errors import BlockedError, WaitTimeoutError
from sgauto.core.steps.checks import TOASTS
from sgauto.core.wait import poll_until

_loaders: tuple[str, ...] = ('[aria-busy="true"]',)


def set_loaders(*selectors: str) -> None:
    """CSS selectors of spinners / overlays that mean "page busy, wait" (added to aria-busy)."""
    global _loaders  # noqa: PLW0603 - set once at start-up by the ui layer
    _loaders = ('[aria-busy="true"]', *selectors)


def busy(page: Page) -> bool:
    try:
        return page.locator(", ".join(_loaders)).filter(visible=True).count() > 0
    except Error:
        return True  # navigating: busy


def wait_until_idle(page: Page, *, timeout_s: float | None = None) -> None:
    """Wait until no loader is visible. Raises BlockedError (healable) if the page stays busy."""
    if not busy(page):
        return
    timeout = timeout_s if timeout_s is not None else seconds(settings().root.defaults.timeouts_ms.navigation)
    try:
        poll_until(
            lambda: not busy(page),
            timeout_s=timeout,
            interval_s=seconds(settings().timing.poll),
            message="page idle",
        )
    except WaitTimeoutError as exc:
        raise BlockedError(f"page still busy (loader visible) after {timeout:g}s") from exc


def toasts(page: Page) -> list[str]:
    """Texts of visible toasts / alerts / status messages right now."""
    try:
        texts = page.locator(TOASTS).filter(visible=True).all_inner_texts()
    except Error:
        return []
    return [" ".join(t.split()) for t in texts if t.strip()]
