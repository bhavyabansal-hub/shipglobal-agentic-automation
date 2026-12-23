"""AGENT HOOK H4. Per actor context: console errors, failed requests, dialogs, tabs, navigations
(ring buffer) and observe() = accessibility snapshot + visible text + errors. Everything redacted
(passwords, auth headers, cookies, tokens, account names). Also the second host guard.
"""

from sgauto.core.observe.observer import (
    BrowserEvent,
    Observation,
    Observer,
    add_secret,
    observer_for,
    redact,
    set_route_namer,
    stays_on_staging,
)

__all__ = [
    "BrowserEvent",
    "Observation",
    "Observer",
    "add_secret",
    "observer_for",
    "redact",
    "set_route_namer",
    "stays_on_staging",
]
