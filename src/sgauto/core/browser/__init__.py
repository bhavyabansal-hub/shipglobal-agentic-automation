"""Playwright lifecycle: browser per worker, one isolated BrowserContext per actor, cached login
(storage state), account pool leases, navigator (host guard -> goto -> wait for ready signal),
browser modes (fresh / persistent / attach, headed or headless).
"""

from sgauto.core.browser.accounts import Account, AccountPool, accounts_for
from sgauto.core.browser.navigator import Navigator
from sgauto.core.browser.session import (
    ActorSession,
    CheckFn,
    LoginFn,
    SessionManager,
    close_sessions,
    sessions,
)

__all__ = [
    "Account",
    "AccountPool",
    "ActorSession",
    "CheckFn",
    "LoginFn",
    "Navigator",
    "SessionManager",
    "accounts_for",
    "close_sessions",
    "sessions",
]
