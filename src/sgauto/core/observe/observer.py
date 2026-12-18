"""AGENT HOOK H4: the observer, the eyes of every actor's browser (agent-hooks.md H4).

It listens to the whole context (all tabs): console errors, page errors, failed requests,
dialogs, new tabs and main-frame navigations, keeping the last N in a ring buffer. `observe()`
takes a snapshot: url, title, accessibility tree, visible messages, recent errors. Everything is
redacted before it leaves the core (passwords, tokens, account names, secret URL parameters).

It is also the second host guard: a click that leaves staging is recorded, a SafetyViolation event
is published, and the next action stops (`raise_if_unsafe()`).
"""

from __future__ import annotations

import json
import re
import threading
import time
import weakref
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from http import HTTPStatus
from typing import Any
from urllib.parse import quote, quote_plus, urlsplit

from playwright.sync_api import BrowserContext, ConsoleMessage, Dialog, Error, Frame, Page, Request, Response

from sgauto.core.config import env
from sgauto.core.config.loader import settings
from sgauto.core.errors import SafetyViolationError
from sgauto.core.events import SafetyViolation, bus
from sgauto.core.guards import assert_allowed_host

_HTTP_ERROR = HTTPStatus.BAD_REQUEST
_MAX_ARIA = 20_000
_MAX_TEXT = 300
_MAX_EVENT_TEXT = 600  # a console / network line kept for the agent
_SECRET_PARAM = re.compile(
    r"([?&#](?:access_token|token|key|api_key|password|pass|auth|session|sid|code|sig|signature"
    r"|user|username|email|login|mobile|phone)=)[^&#]*",
    re.IGNORECASE,
)
_VISIBLE_MESSAGES_JS = """
(extra) => {
  const selectors = ['[role=alert]', '[role=status]', '[aria-live]:not([aria-live=off])',
                     '[aria-invalid=true]', ...extra];
  const seen = new Set();
  for (const el of document.querySelectorAll(selectors.join(','))) {
    if (!el.getClientRects().length) continue;
    const text = ((el.innerText || '').trim() || el.validationMessage || '').trim();
    if (text) seen.add(text.slice(0, 300));
    if (seen.size >= 30) break;
  }
  return [...seen];
}
"""


_patterns: tuple[tuple[str, ...], re.Pattern[str] | None] = ((), None)
_runtime_secrets: set[str] = set()  # learned while running (a login token), never in .env
_runtime_lock = threading.Lock()
_MIN_RUNTIME_SECRET = 4  # the same floor as secrets from .env; shorter would blank ordinary words


def add_secret(value: str) -> bool:
    """Redact `value` from now on everywhere (a token the run got at login). Returns False for a
    value too short to redact safely (it would blank ordinary text)."""
    value = value.strip()
    if len(value) < _MIN_RUNTIME_SECRET:
        return False
    with _runtime_lock:
        _runtime_secrets.add(value)
    return True


def _secret_pattern() -> re.Pattern[str] | None:
    """One regex for every secret, in plain, URL-encoded and any-case forms (cached)."""
    global _patterns  # noqa: PLW0603 - cache, rebuilt when .env values change
    with _runtime_lock:
        learned = set(_runtime_secrets)
    secrets = tuple(sorted(set(env.secret_values()) | learned, key=len, reverse=True))
    if secrets != _patterns[0]:
        forms = {f for s in secrets for f in (s, quote(s, safe=""), quote_plus(s), _json_form(s))}
        ordered = sorted(forms, key=len, reverse=True)
        pattern = re.compile("|".join(re.escape(f) for f in ordered), re.IGNORECASE) if ordered else None
        _patterns = (secrets, pattern)
    return _patterns[1]


def _json_form(secret: str) -> str:
    """The secret as JSON writes it inside a string (a quote or backslash gets escaped)."""
    return json.dumps(secret)[1:-1]


def redact(text: str) -> str:
    """Remove secrets: values from .env (passwords, tokens, account names; also URL-encoded and in
    any letter case) and secret URL parameters (token, password, user, email ...)."""
    pattern = _secret_pattern()
    if pattern is not None:
        text = pattern.sub("[secret]", text)
    return _SECRET_PARAM.sub(r"\1[secret]", text)


def _path(url: str) -> str:
    """Only host + path of a URL (query strings may hold personal data)."""
    parts = urlsplit(url)
    return f"{parts.hostname or ''}{parts.path}"


_observers: weakref.WeakKeyDictionary[BrowserContext, Observer] = weakref.WeakKeyDictionary()


def _no_route(_url: str) -> str | None:
    return None


_route_namer: Callable[[str], str | None] = _no_route


def observer_for(page: Page) -> Observer | None:
    """The observer watching this page's browser context (None if the page is not ours)."""
    return _observers.get(page.context)


def set_route_namer(namer: Callable[[str], str | None]) -> None:
    """Plugged in by core.base: turns a URL into the matching route name (H7)."""
    global _route_namer  # noqa: PLW0603 - one plug-in point by design
    _route_namer = namer


@dataclass(frozen=True)
class BrowserEvent:
    kind: str  # console_error, page_error, request_failed, dialog, page_opened, navigated, unsafe
    text: str
    at: float = field(default_factory=time.time)


@dataclass(frozen=True)
class Observation:
    actor: str
    url: str
    route: str | None  # name of the matching page route (H7), when known
    title: str
    aria: str  # accessibility tree (YAML-like text), cut at 20 000 characters
    visible_text: list[str]  # alerts, toasts, status and validation messages on screen
    console_errors: list[str]
    failed_requests: list[str]
    dialogs: list[str]
    open_pages: int
    recent: list[BrowserEvent]


class Observer:
    def __init__(self, context: BrowserContext, actor: str, *, keep: int, allowed_hosts: tuple[str, ...]):
        self.context = context
        self.actor = actor
        self.allowed_hosts = allowed_hosts
        self.events: deque[BrowserEvent] = deque(maxlen=keep)
        self._lock = threading.Lock()
        self._totals: dict[str, int] = {}
        self._unsafe: str | None = None
        self._dialog_answer: tuple[bool, str | None] | None = None
        context.on("console", self._on_console)
        context.on("weberror", lambda e: self._add("page_error", str(e.error)))
        context.on("requestfailed", self._on_request_failed)
        context.on("response", self._on_response)
        context.on("dialog", self._on_dialog)
        context.on("page", self._on_page)
        for page in context.pages:
            self._watch(page)
        _observers[context] = self

    # --- listeners ------------------------------------------------------------------------
    def _add(self, kind: str, text: str) -> None:
        with self._lock:
            self.events.append(BrowserEvent(kind, redact(text)[:_MAX_EVENT_TEXT]))
            self._totals[kind] = self._totals.get(kind, 0) + 1

    def _on_console(self, msg: ConsoleMessage) -> None:
        if msg.type == "error":
            self._add("console_error", msg.text)

    def _on_request_failed(self, request: Request) -> None:
        self._add("request_failed", f"{request.method} {_path(request.url)} failed: {request.failure}")

    def _on_response(self, response: Response) -> None:
        if response.status >= _HTTP_ERROR:
            self._add("request_failed", f"{response.request.method} {_path(response.url)} {response.status}")

    def _on_dialog(self, dialog: Dialog) -> None:
        """Record it, then answer: the planned answer (expect_dialog) or dismiss (Playwright's default)."""
        self._add("dialog", f"{dialog.type}: {dialog.message}")
        with self._lock:
            answer, self._dialog_answer = self._dialog_answer, None
        try:
            if answer is not None and answer[0]:
                dialog.accept(answer[1]) if answer[1] is not None else dialog.accept()
            else:
                dialog.dismiss()
        except Error:
            pass  # already handled by someone else

    def _on_page(self, page: Page) -> None:
        self._add("page_opened", _path(page.url) or "about:blank")
        self._watch(page)

    def _watch(self, page: Page) -> None:
        def navigated(frame: Frame) -> None:
            if frame.parent_frame is None:
                self._check_host(frame.url)

        page.on("framenavigated", navigated)

    def _check_host(self, url: str) -> None:
        if urlsplit(url).scheme not in ("http", "https"):
            return  # about:blank, data:, chrome-error:// ...
        try:
            assert_allowed_host(url, list(self.allowed_hosts))
        except SafetyViolationError as exc:
            with self._lock:
                self._unsafe = self._unsafe or f"{self.actor} left staging: {_path(url)}"
            self._add("unsafe", str(exc))
            bus().publish(
                SafetyViolation(run_id=env.get("SG_RUN_ID") or "", actor=self.actor, message=str(exc))
            )
        else:
            self._add("navigated", _path(url))  # _add redacts

    # --- controls -------------------------------------------------------------------------
    def expect_dialog(self, *, accept: bool, prompt_text: str | None = None) -> None:
        """Answer the NEXT native dialog this way (one time)."""
        with self._lock:
            self._dialog_answer = (accept, prompt_text)

    def raise_if_unsafe(self) -> None:
        """Called before every navigation/action: stops if the browser ever left staging."""
        if self._unsafe is not None:
            raise SafetyViolationError(self._unsafe)

    # --- snapshot -------------------------------------------------------------------------
    def count(self, kind: str) -> int:
        """How many events of this kind happened so far (e.g. 'dialog'). Only ever goes up, unlike
        the bounded buffer."""
        with self._lock:
            return self._totals.get(kind, 0)

    def _recent(self, kind: str) -> list[str]:
        with self._lock:
            return [e.text for e in self.events if e.kind == kind]

    def observe(
        self, page: Page, *, scope: str | None = None, extra_selectors: tuple[str, ...] = ()
    ) -> Observation:
        """A redacted snapshot for the agent, reports and failure evidence. Never raises for a
        page that is busy or gone: missing parts come back empty."""
        aria = ""
        texts: list[str] = []
        title = ""
        try:
            title = page.title()
            aria = page.locator(scope or "body").aria_snapshot(timeout=settings().timing.capture)
            texts = list(page.evaluate(_VISIBLE_MESSAGES_JS, list(extra_selectors)))
        except Error:
            pass
        with self._lock:
            recent = list(self.events)
        try:
            route = _route_namer(page.url)
        except Exception:  # a route typo (ConfigError) is reported where routes are used, never here
            route = None
        return Observation(
            actor=self.actor,
            url=redact(page.url),
            route=route,
            title=redact(title),
            aria=redact(aria)[:_MAX_ARIA],
            visible_text=[redact(t) for t in texts],
            console_errors=self._recent("console_error") + self._recent("page_error"),
            failed_requests=self._recent("request_failed"),
            dialogs=self._recent("dialog"),
            open_pages=len(self.context.pages),
            recent=recent,
        )

    def to_dict(self, observation: Observation) -> dict[str, Any]:
        from dataclasses import asdict  # noqa: PLC0415 - only for reports

        return asdict(observation)
