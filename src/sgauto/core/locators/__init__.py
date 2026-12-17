"""Smart locators. Fingerprint = scope + ordered strategies (label -> role -> placeholder -> near
text -> css). Match must be visible + enabled + unique. Last-working-strategy cache, drift log.
AGENT HOOK H5: fingerprint capture on every successful locate (sink).
"""

from sgauto.core.locators.fingerprint import Fingerprint, LocatorSpec, Scope, name_fingerprints
from sgauto.core.locators.resolver import (
    UNKNOWN,
    ElementFingerprint,
    Located,
    capture,
    count,
    find,
    locate,
    probe,
    reset_locator_memory,
    set_fingerprint_sink,
    smart_locator,
)
from sgauto.core.locators.strategies import register_strategy

__all__ = [
    "UNKNOWN",
    "ElementFingerprint",
    "Fingerprint",
    "Located",
    "LocatorSpec",
    "Scope",
    "capture",
    "count",
    "find",
    "locate",
    "name_fingerprints",
    "probe",
    "register_strategy",
    "reset_locator_memory",
    "set_fingerprint_sink",
    "smart_locator",
]
