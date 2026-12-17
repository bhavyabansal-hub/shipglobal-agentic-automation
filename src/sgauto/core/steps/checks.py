"""Checks (H1): small objects that look at the page NOW and say ok / not ok, with what they saw.

`needs` and `result` of a step are checks; the step runner polls them. Modules combine these
building blocks with `&`, `|`, `~`, never add core code.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Protocol

from playwright.sync_api import Error, Locator, Page

from sgauto.core.locators import UNKNOWN, Fingerprint, count, probe
from sgauto.core.observe import redact

_MAX_SEEN = 120


@dataclass(frozen=True)
class CheckResult:
    ok: bool
    observed: str
    expected: str
    # could not tell (page changing, several matches, or the element a condition is about is
    # missing): never counts as ok, not even under `~`
    unknown: bool = False


class Check(ABC):
    @abstractmethod
    def evaluate(self, page: Page) -> CheckResult: ...

    @abstractmethod
    def describe(self) -> str: ...

    def __and__(self, other: Check) -> Check:
        return AllOf((self, other))

    def __or__(self, other: Check) -> Check:
        return AnyOf((self, other))

    def __invert__(self) -> Check:
        return Not(self)

    def __repr__(self) -> str:
        return f"<check {self.describe()}>"


def _seen(text: str) -> str:
    return redact(" ".join(text.split()))[:_MAX_SEEN]


class _Simple(Check):
    def __init__(self, words: str):
        self._words = words

    def describe(self) -> str:
        return self._words


class AllOf(Check):
    def __init__(self, parts: tuple[Check, ...]):
        self.parts: tuple[Check, ...] = tuple(
            p for c in parts for p in (c.parts if isinstance(c, AllOf) else (c,))
        )

    def evaluate(self, page: Page) -> CheckResult:
        for part in self.parts:
            result = part.evaluate(page)
            if not result.ok:
                return CheckResult(False, result.observed, self.describe(), unknown=result.unknown)
        return CheckResult(True, "all true", self.describe())

    def describe(self) -> str:
        return " and ".join(p.describe() for p in self.parts)


class AnyOf(Check):
    def __init__(self, parts: tuple[Check, ...]):
        self.parts: tuple[Check, ...] = tuple(
            p for c in parts for p in (c.parts if isinstance(c, AnyOf) else (c,))
        )

    def evaluate(self, page: Page) -> CheckResult:
        seen, unknown = [], False
        for part in self.parts:
            result = part.evaluate(page)
            if result.ok:
                return CheckResult(True, result.observed, self.describe())
            seen.append(result.observed)
            unknown = unknown or result.unknown
        return CheckResult(False, "; ".join(seen), self.describe(), unknown=unknown)

    def describe(self) -> str:
        return "(" + " or ".join(p.describe() for p in self.parts) + ")"


class Not(Check):
    def __init__(self, inner: Check):
        self.inner = inner

    def evaluate(self, page: Page) -> CheckResult:
        result = self.inner.evaluate(page)
        ok = not result.ok and not result.unknown  # "not visible" must be sure, not a guess
        return CheckResult(ok, result.observed, self.describe(), unknown=result.unknown)

    def describe(self) -> str:
        return f"not {self.inner.describe()}"


class _Element(_Simple):
    """A check about one element (exactly one visible match).

    Plain `_Element` asks "is it there?": surely absent is a clear "no", so `~` may pass. A
    subclass with a CONDITION (text, value, enabled) cannot judge a missing element: that is
    "unknown", so `~has_text(BADGE, "Draft")` fails on an error page with no badge at all."""

    has_condition = False

    def __init__(self, fp: Fingerprint, words: str):
        super().__init__(words)
        self.fp = fp

    def evaluate(self, page: Page) -> CheckResult:
        found, absent = probe(page, self.fp)
        if found is None:
            why = "not found" if absent else "not exactly one match (or page changing)"
            seen = f"{self.fp.key or 'element'} {why}"
            return CheckResult(False, seen, self.describe(), unknown=self.has_condition or not absent)
        try:
            return self.check_element(found.locator)
        except Error as exc:  # re-rendered while reading: not ok now, polled again
            changed = f"page changed: {str(exc).splitlines()[0]}"
            return CheckResult(False, changed, self.describe(), unknown=True)

    def check_element(self, locator: Locator) -> CheckResult:
        return CheckResult(True, "visible", self.describe())


def _name(fp: Fingerprint) -> str:
    return fp.key.rsplit(".", 1)[-1] if fp.key else fp.describe()


def visible(fp: Fingerprint) -> Check:
    return _Element(fp, f"{_name(fp)} is visible")


def hidden(fp: Fingerprint) -> Check:
    class _Hidden(_Simple):
        def evaluate(self, page: Page) -> CheckResult:
            n = count(page, fp)
            seen = "unknown (page changing or region not unique)" if n == UNKNOWN else f"{n} visible"
            return CheckResult(n == 0, seen, self.describe(), unknown=n == UNKNOWN)

    return _Hidden(f"{_name(fp)} is not visible")


def enabled(fp: Fingerprint) -> Check:
    class _Enabled(_Element):
        has_condition = True

        def check_element(self, locator: Locator) -> CheckResult:
            ok = locator.is_enabled(timeout=1000)
            return CheckResult(ok, "enabled" if ok else "disabled", self.describe())

    return _Enabled(fp, f"{_name(fp)} is enabled")


def has_text(fp: Fingerprint, text: str, *, exact: bool = False) -> Check:
    """The element's text contains `text` (or equals it with exact=True); spaces normalised."""
    want = " ".join(text.split())

    class _HasText(_Element):
        has_condition = True

        def check_element(self, locator: Locator) -> CheckResult:
            got = " ".join((locator.inner_text(timeout=1000) or "").split())
            ok = got == want if exact else want in got
            return CheckResult(ok, _seen(got), self.describe())

    return _HasText(fp, f"{_name(fp)} {'is' if exact else 'shows'} '{text}'")


def has_value(fp: Fingerprint, value: str) -> Check:
    class _HasValue(_Element):
        has_condition = True

        def check_element(self, locator: Locator) -> CheckResult:
            got = locator.input_value(timeout=1000)
            return CheckResult(got == value, _seen(got), self.describe())

    return _HasValue(fp, f"{_name(fp)} has value '{value}'")


def count_is(fp: Fingerprint, n: int) -> Check:
    class _Count(_Simple):
        def evaluate(self, page: Page) -> CheckResult:
            got = count(page, fp)
            seen = "unknown (page changing or region not unique)" if got == UNKNOWN else f"{got} visible"
            return CheckResult(got == n, seen, self.describe(), unknown=got == UNKNOWN)

    return _Count(f"{n} x {_name(fp)} visible")


def url_matches(pattern: str) -> Check:
    """A regex searched in the current URL."""
    compiled = re.compile(pattern)

    class _Url(_Simple):
        def evaluate(self, page: Page) -> CheckResult:
            return CheckResult(bool(compiled.search(page.url)), _seen(page.url), self.describe())

    return _Url(f"URL matches '{pattern}'")


TOASTS = (
    '[role="alert"], [role="status"], [class*="toast" i], [class*="snackbar" i], [class*="notification" i]'
)


def toast_shown(text: str) -> Check:
    """A visible toast / alert / status message containing `text`."""

    class _Toast(_Simple):
        def evaluate(self, page: Page) -> CheckResult:
            try:
                shown = page.locator(TOASTS).filter(visible=True).all_inner_texts()
            except Error:
                shown = []
            messages = [" ".join(t.split()) for t in shown if t.strip()]
            ok = any(text in m for m in messages)
            return CheckResult(ok, _seen(" | ".join(messages)) or "no message", self.describe())

    return _Toast(f"message '{text}' shown")


def dialog_open(fp: Fingerprint) -> Check:
    return _Element(fp, f"dialog {_name(fp)} is open")


def dialog_closed(fp: Fingerprint) -> Check:
    closed = hidden(fp)
    closed._words = f"dialog {_name(fp)} is closed"  # type: ignore[attr-defined]
    return closed


class RouteLike(Protocol):
    @property
    def name(self) -> str: ...

    def matches(self, url: str) -> bool: ...

    @property
    def ready(self) -> Check | None: ...


def on_page(route: RouteLike) -> Check:
    """The URL matches the route and its ready check (if any) holds."""

    class _OnPage(_Simple):
        def evaluate(self, page: Page) -> CheckResult:
            if not route.matches(page.url):
                return CheckResult(False, f"on {_seen(page.url)}", self.describe())
            if route.ready is not None:
                ready = route.ready.evaluate(page)
                if not ready.ok:
                    return CheckResult(False, f"page not ready: {ready.observed}", self.describe())
            return CheckResult(True, f"on {route.name}", self.describe())

    return _OnPage(f"on page {route.name}")
