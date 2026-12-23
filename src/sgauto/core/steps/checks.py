"""Checks (H1): small objects that look at the page NOW and say ok / not ok, with what they saw.

`needs` and `result` of a step are checks; the step runner polls them. Modules combine these
building blocks with `&`, `|`, `~`, never add core code.
"""

from __future__ import annotations

import re
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Protocol

from playwright.sync_api import Error, Locator, Page

from sgauto.core.config.loader import settings
from sgauto.core.constants import seconds
from sgauto.core.errors import ConfigError, WaitTimeoutError
from sgauto.core.locators import UNKNOWN, Fingerprint, count, probe
from sgauto.core.observe import redact
from sgauto.core.wait import poll_until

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

    def before_action(self, page: Page) -> None:  # noqa: B027 - optional hook, no-op by default
        """Called just before the action this check must prove (step runner, verified.click).
        Checks about EVENTS (a toast) remember what is already on screen, so only something new
        counts; checks about state need nothing."""

    def after_action(self, page: Page) -> None:  # noqa: B027 - optional hook, no-op by default
        """Called once that action was judged (passed or not): forget what before_action
        remembered, so a check shared by many steps (SAVED = toast_shown(...)) starts clean."""

    def __and__(self, other: Check) -> Check:
        return AllOf((self, other))

    def __or__(self, other: Check) -> Check:
        return AnyOf((self, other))

    def __invert__(self) -> Check:
        return Not(self)

    def __repr__(self) -> str:
        return f"<check {self.describe()}>"


def _action_s() -> float:
    return seconds(settings().root.defaults.timeouts_ms.action)


def _need_text(value: str, what: str) -> None:
    """A blank text is in every text, toast and URL: a check with it could never fail."""
    if not value.strip():
        raise ConfigError(f"{what} is empty: the check would match anything")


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

    def before_action(self, page: Page) -> None:
        for part in self.parts:
            part.before_action(page)

    def after_action(self, page: Page) -> None:
        for part in self.parts:
            part.after_action(page)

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

    def before_action(self, page: Page) -> None:
        for part in self.parts:
            part.before_action(page)

    def after_action(self, page: Page) -> None:
        for part in self.parts:
            part.after_action(page)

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

    def before_action(self, page: Page) -> None:
        self.inner.before_action(page)

    def after_action(self, page: Page) -> None:
        self.inner.after_action(page)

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
        if found.fallback:  # a check is proof: a backup match may be another element (drift)
            seen = f"only the backup locator matched ({found.spec.describe()}): cannot prove it"
            return CheckResult(False, seen, self.describe(), unknown=True)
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
            ok = locator.is_enabled(timeout=settings().timing.quick_look)
            return CheckResult(ok, "enabled" if ok else "disabled", self.describe())

    return _Enabled(fp, f"{_name(fp)} is enabled")


def has_text(fp: Fingerprint, text: str, *, exact: bool = False) -> Check:
    """The element's text contains `text` (or equals it with exact=True); spaces normalised.
    `exact=True` with "" checks that the element shows nothing; a blank "contains" is refused."""
    if not exact:
        _need_text(text, "has_text text")
    want = " ".join(text.split())

    class _HasText(_Element):
        has_condition = True

        def check_element(self, locator: Locator) -> CheckResult:
            got = " ".join((locator.inner_text(timeout=settings().timing.quick_look) or "").split())
            ok = got == want if exact else want in got
            return CheckResult(ok, _seen(got), self.describe())

    return _HasText(fp, f"{_name(fp)} {'is' if exact else 'shows'} '{text}'")


def has_value(fp: Fingerprint, value: str) -> Check:
    class _HasValue(_Element):
        has_condition = True

        def check_element(self, locator: Locator) -> CheckResult:
            got = locator.input_value(timeout=settings().timing.quick_look)
            return CheckResult(got == value, _seen(got), self.describe())

    return _HasValue(fp, f"{_name(fp)} has value '{value}'")


def has_attribute(fp: Fingerprint, name: str, value: str) -> Check:
    """The element's attribute equals `value` (e.g. aria-selected="true" on the open tab)."""

    class _HasAttribute(_Element):
        has_condition = True

        def check_element(self, locator: Locator) -> CheckResult:
            got = locator.get_attribute(name, timeout=settings().timing.quick_look)
            return CheckResult(got == value, _seen(f"{name}={got}"), self.describe())

    return _HasAttribute(fp, f"{_name(fp)} has {name}='{value}'")


def count_is(fp: Fingerprint, n: int) -> Check:
    class _Count(_Simple):
        def evaluate(self, page: Page) -> CheckResult:
            got = count(page, fp)
            seen = "unknown (page changing or region not unique)" if got == UNKNOWN else f"{got} visible"
            return CheckResult(got == n, seen, self.describe(), unknown=got == UNKNOWN)

    return _Count(f"{n} x {_name(fp)} visible")


def url_matches(pattern: str) -> Check:
    """A regex searched in the current URL."""
    _need_text(pattern, "url_matches pattern")
    compiled = re.compile(pattern)

    class _Url(_Simple):
        def evaluate(self, page: Page) -> CheckResult:
            return CheckResult(bool(compiled.search(page.url)), _seen(page.url), self.describe())

    return _Url(f"URL matches '{pattern}'")


TOASTS = (
    '[role="alert"], [role="status"], [class*="toast" i], [class*="snackbar" i], [class*="notification" i]'
)


# Toasts on screen before an action, per check: element -> its text then (a WeakMap, so the page
# is not changed and nothing leaks). Gone after a navigation: then every toast is new.
_REMEMBER_TOASTS_JS = """(els, key) => {
  const seen = new WeakMap();
  for (const el of els) seen.set(el, el.innerText);
  (window.__sgToastsBefore ||= {})[key] = {seen, old: els};
}"""
# Toasts that prove the action (all toasts when nothing was remembered):
# - a box already shown counts only if its earlier text did NOT hold the wanted text (a container
#   gaining another toast, or a countdown ticking, keeps its old "Saved" old);
# - a new box counts only beyond the old wanted toasts that went away (a re-mounted layout draws
#   the same old "Saved" again as a new node). Such a box (`cancelled`) may also be a real new
#   toast replacing the old one (one-at-a-time toast libraries): then the check cannot tell.
_NEW_TOASTS_JS = """(els, [key, want]) => {
  const norm = s => (s || '').replace(/\\s+/g, ' ').trim();
  const has = el => norm(el.innerText).includes(want);
  const mem = key ? (window.__sgToastsBefore || {})[key] : undefined;
  if (!mem) return {texts: els.filter(has).map(el => el.innerText), cancelled: 0};
  const now = new Set(els);
  const wasWanted = el => norm(mem.seen.get(el)).includes(want);
  const changed = els.filter(el => mem.seen.has(el) && !wasWanted(el) && has(el));
  const fresh = els.filter(el => !mem.seen.has(el) && has(el));
  const gone = mem.old.filter(el => wasWanted(el) && !now.has(el)).length;
  return {texts: [...changed, ...fresh.slice(gone)].map(el => el.innerText),
          cancelled: Math.min(fresh.length, gone)};
}"""


def toast_shown(text: str) -> Check:
    """A visible toast / alert / status message containing `text`.

    As the proof of a step or click it must be NEW: toasts already on screen before the action
    (the "Saved" of the last save) do not count: a box already shown counts only if its text
    then did not hold `text` (a reused box going from "Saving failed" to "Saved"). A container
    gaining another toast or a countdown ticking stays old, and so does the same old toast drawn
    again as a new node (a re-mounted layout). A box showing the very same text again, or a new
    toast appearing just as the old one leaves, counts as old: a false fail at worst, never a
    false pass."""
    _need_text(text, "toast_shown text")
    want = " ".join(text.split())

    class _Toast(_Simple):
        """Its memory is a stack, one entry per action under way: the same check can prove a
        step (result=SAVED) and a click inside it (expect=SAVED); each ends only its own."""

        def __init__(self, words: str):
            super().__init__(words)
            self.stack: list[tuple[str, bool]] = []  # (key, recorded), newest last

        @property
        def key(self) -> str | None:
            return self.stack[-1][0] if self.stack else None

        @property
        def unrecorded(self) -> bool:  # the look before the action never worked
            return bool(self.stack) and not self.stack[-1][1]

        def before_action(self, page: Page) -> None:
            key = uuid.uuid4().hex
            self.stack.append((key, False))

            def remember() -> bool:
                page.locator(TOASTS).filter(visible=True).evaluate_all(_REMEMBER_TOASTS_JS, key)
                return True

            try:  # a page still settling after a redirect: look again for a moment
                poll_until(
                    remember,
                    timeout_s=_action_s(),
                    interval_s=seconds(settings().timing.poll),
                    message="toasts before",
                    retry_on=(Error,),
                )
            except WaitTimeoutError as exc:  # stop BEFORE acting: its effect could never be proven
                raise WaitTimeoutError(
                    f"toasts before the action could not be read (page never settled): {self.describe()}"
                ) from exc
            self.stack[-1] = (key, True)

        def after_action(self, page: Page) -> None:
            if self.stack:
                self.stack.pop()  # with none left, no memory: every toast on screen counts

        def evaluate(self, page: Page) -> CheckResult:
            if self.unrecorded:
                return CheckResult(
                    False, "toasts before the action could not be read", self.describe(), unknown=True
                )
            try:
                seen = (
                    page.locator(TOASTS).filter(visible=True).evaluate_all(_NEW_TOASTS_JS, [self.key, want])
                )
                shown, cancelled = seen["texts"], seen["cancelled"]
            except Error as exc:  # navigating / re-rendering: cannot tell, so `~` never passes
                changed = f"page changing: {str(exc).splitlines()[0]}"
                return CheckResult(False, changed, self.describe(), unknown=True)
            messages = [" ".join(t.split()) for t in shown if t.strip()]
            ok = any(want in m for m in messages)
            if not ok and cancelled:  # re-drawn old toast, or a new one replacing it: cannot tell
                observed = f"'{want}' replaced by a '{want}' that cannot be told from the old one"
                return CheckResult(False, observed, self.describe(), unknown=True)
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
                    # the right URL, not ready: as sure as the ready check itself (a text check
                    # on a missing element cannot tell; an error heading is a sure "no")
                    observed = f"page not ready: {ready.observed}"
                    return CheckResult(False, observed, self.describe(), unknown=ready.unknown)
            return CheckResult(True, f"on {route.name}", self.describe())

    return _OnPage(f"on page {route.name}")
