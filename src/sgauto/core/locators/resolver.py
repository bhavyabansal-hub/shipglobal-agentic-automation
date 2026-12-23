"""Find ONE element from its fingerprint: scope first, then strategies in order; a match must be
visible, (enabled) and unique. Never "first match".

- Fallbacks wait a short grace period first, so a fallback never wins just because the page is
  still drawing the primary target.
- A fallback match is drift: `LocatorFallback` event + `artifacts/<run>/locator_drift-<worker>.jsonl`.
- Cache: the strategy that worked last is tried first (per run, shared through a file). It only
  changes the order of attempts.
- H5: every element found is described (ElementFingerprint) once per page and sent to the sinks.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import urlsplit

from playwright.sync_api import Error, Locator, Page

from sgauto.core.config.loader import settings
from sgauto.core.constants import seconds
from sgauto.core.errors import ConfigError, LocatorNotFoundError, NotUniqueError, WaitTimeoutError
from sgauto.core.events import LocatorFallback, bus
from sgauto.core.locators import strategies
from sgauto.core.locators.fingerprint import Fingerprint, LocatorSpec, Scope
from sgauto.core.observe import redact
from sgauto.core.state import append_jsonl, artifacts_dir, run_id
from sgauto.core.wait import poll_until

log = logging.getLogger(__name__)

_GRACE_SHARE = 4  # the first strategy's head start is at most a quarter of the timeout


@dataclass(frozen=True)
class Located:
    locator: Locator
    spec: LocatorSpec
    fingerprint: Fingerprint
    fallback: bool  # found by a later strategy than the fingerprint's first one


@dataclass
class _Pass:
    """What one attempt over all strategies saw (for a clear error message)."""

    found: Located | None = None
    not_unique: list[str] = field(default_factory=list)
    disabled: list[str] = field(default_factory=list)
    scope_problem: str | None = None
    scope_missing: bool = False  # the scope is surely not there (not: several regions)


def _scope(root: Page | Locator, scope: Scope) -> Locator:
    """The scope's unique visible region (raises when missing or not unique)."""
    base = root if scope.parent is None else _scope(root, scope.parent)
    if scope.role:
        role: Any = scope.role  # any ARIA role string; Playwright types it as a Literal
        loc = base.get_by_role(role, name=scope.name, exact=True) if scope.name else base.get_by_role(role)
    else:
        loc = base.locator(scope.css or "")
    if scope.has_text and scope.exact_text:
        page = base if isinstance(base, Page) else base.page
        # a no-break space is a space (as in Python's split() and Playwright's text match)
        nbsp = "normalize-space(translate(., '\u00a0', ' '))"
        own_text = page.locator(f"xpath=.//*[text()[{nbsp}={_xpath_literal(scope.has_text)}]]")
        loc = loc.filter(has=page.get_by_text(scope.has_text, exact=True).or_(own_text))
    elif scope.has_text:
        loc = loc.filter(has_text=scope.has_text)
    loc = loc.filter(visible=True)
    n = loc.count()
    if n == 0:
        raise LocatorNotFoundError(f"scope not found: {scope.describe()}")
    if n > 1:
        raise NotUniqueError(f"scope matches {n} regions: {scope.describe()}")
    return loc


def _candidates(root: Page | Locator, fp: Fingerprint, *, visible: bool) -> list[tuple[LocatorSpec, Locator]]:
    specs = fp.specs()
    cached = _cache.get(fp)
    if cached is not None:
        specs.sort(key=lambda s: s != cached)  # stable: the cached one first, others keep their order
    out = []
    for spec in specs:
        loc = strategies.build(root, spec, fp.exact)
        out.append((spec, loc.filter(visible=True) if visible else loc))
    return out


def _attempt(page: Page, fp: Fingerprint, *, enabled: bool, visible: bool, allow_fallback: bool) -> _Pass:
    seen = _Pass()
    try:
        root: Page | Locator = _scope(page, fp.scope) if fp.scope else page
    except (LocatorNotFoundError, NotUniqueError) as exc:
        seen.scope_problem = str(exc)
        seen.scope_missing = isinstance(exc, LocatorNotFoundError)
        return seen
    first = fp.specs()[0]
    for spec, loc in _candidates(root, fp, visible=visible):
        is_fallback = spec != first
        n = loc.count()
        if n > 1:
            seen.not_unique.append(f"{spec.describe()} ({n} matches)")
            continue
        if n == 0 or (is_fallback and not allow_fallback):
            continue
        if enabled and not loc.is_enabled(timeout=settings().timing.quick_look):
            seen.disabled.append(spec.describe())
            continue
        seen.found = Located(loc, spec, fp, is_fallback)
        return seen
    return seen


UNKNOWN = -1  # count(): could not tell right now (page changing, region not unique)


def probe(page: Page, fp: Fingerprint, *, enabled: bool = False) -> tuple[Located | None, bool]:
    """One attempt, no waiting (for checks): (the element or None, surely_absent).

    surely_absent is False when the answer is uncertain: several matches, a region that is not
    unique, or the page changing while looking. Checks must not pass on an uncertain answer."""
    _check_filled(fp)
    try:
        seen = _attempt(page, fp, enabled=enabled, visible=True, allow_fallback=True)
    except Error:
        return None, False
    if seen.found is not None:
        return seen.found, False
    certain = not seen.not_unique and not seen.disabled and (seen.scope_problem is None or seen.scope_missing)
    return None, certain


def find(page: Page, fp: Fingerprint, *, enabled: bool = False) -> Located | None:
    """One attempt, no waiting. None when not exactly one match."""
    return probe(page, fp, enabled=enabled)[0]


def count(page: Page, fp: Fingerprint) -> int:
    """Visible matches of the fingerprint's FIRST strategy; 0 when nothing matches (or its region
    is absent); UNKNOWN when only a fallback matches (it may be other elements: counts are proof,
    D-63), the page changed while counting, or the region is not unique."""
    _check_filled(fp)
    first = fp.specs()[0]
    try:
        root: Page | Locator = _scope(page, fp.scope) if fp.scope else page
        candidates = _candidates(root, fp, visible=True)  # the cache may put a fallback first
        n = next(loc for spec, loc in candidates if spec == first).count()
        if n:
            return n
        if any(loc.count() for spec, loc in candidates if spec != first):
            return UNKNOWN
    except LocatorNotFoundError:
        return 0
    except (NotUniqueError, Error):
        return UNKNOWN
    return 0


def _check_filled(fp: Fingerprint) -> None:
    missing = fp.unfilled()
    if missing:
        raise ConfigError(f"{fp.describe()} needs a value for {', '.join(sorted(missing))}")


def locate(
    page: Page,
    fp: Fingerprint,
    *,
    enabled: bool = True,
    visible: bool = True,
    timeout_s: float | None = None,
) -> Located:
    """Wait (up to the action timeout) for exactly one visible (and enabled) match.

    Raises `LocatorNotFoundError` or `NotUniqueError` (both healable, H3)."""
    _check_filled(fp)
    timeout = timeout_s if timeout_s is not None else seconds(settings().root.defaults.timeouts_ms.action)
    grace = min(seconds(settings().timing.locator_grace), timeout / _GRACE_SHARE)
    start = time.monotonic()
    last = [_Pass()]

    def attempt() -> Located | None:
        allow = time.monotonic() - start >= grace
        try:
            last[0] = _attempt(page, fp, enabled=enabled, visible=visible, allow_fallback=allow)
        except Error as exc:  # navigation / re-render while looking: try again
            last[0] = _Pass(scope_problem=f"page changed: {str(exc).splitlines()[0]}")
        return last[0].found

    try:
        found = poll_until(
            attempt, timeout_s=timeout, interval_s=seconds(settings().timing.poll), message=fp.describe()
        )
    except WaitTimeoutError:
        raise _not_found(fp, last[0], timeout, enabled=enabled) from None
    _after_found(page, found)
    return found


def _not_found(
    fp: Fingerprint, seen: _Pass, timeout: float, *, enabled: bool
) -> LocatorNotFoundError | NotUniqueError:
    what = "visible, enabled" if enabled else "visible"
    detail = []
    if seen.scope_problem:
        detail.append(seen.scope_problem)
    if seen.not_unique:
        detail.append("not unique: " + "; ".join(seen.not_unique))
    if seen.disabled:
        detail.append("disabled: " + "; ".join(seen.disabled))
    message = f"no {what}, unique match for {fp.describe()} within {timeout:g}s" + (
        f" ({' | '.join(detail)})" if detail else ""
    )
    if seen.not_unique and not seen.disabled:
        return NotUniqueError(message)
    return LocatorNotFoundError(message)


def smart_locator(page: Page, fp: Fingerprint, **params: Any) -> Locator:
    """The element's Playwright locator, after the full checks (public API)."""
    return locate(page, fp.with_params(**params)).locator


# --- after a match: drift log, cache, fingerprint capture ---------------------------------------


def _after_found(page: Page, found: Located) -> None:
    key = found.fingerprint.key or found.fingerprint.describe()
    _cache.remember(found.fingerprint, found.spec)
    if found.fallback:
        _report_drift(page, key, found)
    capture(page, found)


_drift_seen: set[tuple[str, str, str]] = set()


def _report_drift(page: Page, key: str, found: Located) -> None:
    marker = (run_id(), key, found.spec.describe())
    if marker in _drift_seen:
        return
    _drift_seen.add(marker)
    element, used = redact(key), redact(found.spec.describe())
    bus().publish(LocatorFallback(run_id=run_id(), element=element, strategy=used))
    append_jsonl(
        "locator_drift",
        {
            "element": element,
            "expected": redact(found.fingerprint.specs()[0].describe()),
            "used": used,
            "page": urlsplit(redact(page.url)).path,
        },
    )


class _StrategyCache:
    """Last strategy that worked, per element key. Shared by workers through
    `artifacts/<run>/locator_cache.jsonl`; only changes the order of attempts."""

    def __init__(self) -> None:
        self._known: dict[str, LocatorSpec] = {}
        self._loaded_for: str | None = None
        self._lock = threading.Lock()

    def _file(self) -> Any:
        return artifacts_dir() / "locator_cache.jsonl"

    def _load(self) -> None:
        run = run_id()
        if self._loaded_for == run:
            return
        self._known, self._loaded_for = {}, run
        path = self._file()
        if path.is_file():
            for line in path.read_text(encoding="utf-8").splitlines():
                try:
                    row = json.loads(line)
                    self._known[row["key"]] = LocatorSpec(row["kind"], row["value"], row.get("name"))
                except (ValueError, KeyError, TypeError):
                    continue  # half-written line from another worker

    def get(self, fp: Fingerprint) -> LocatorSpec | None:
        if not fp.key:
            return None
        with self._lock:
            self._load()
            spec = self._known.get(fp.key)
        return spec if spec in fp.specs() else None

    def remember(self, fp: Fingerprint, spec: LocatorSpec) -> None:
        if not fp.key:
            return
        with self._lock:
            self._load()
            if self._known.get(fp.key) == spec:
                return
            first = fp.specs()[0]
            if spec == first and fp.key not in self._known:
                return  # the normal case: nothing to remember
            self._known[fp.key] = spec
        row = {"key": fp.key, "kind": str(spec.kind), "value": spec.value, "name": spec.name}
        if any(isinstance(v, str) and redact(v) != v for v in row.values()):
            return  # filled with a secret (a test account): kept in memory only, never in the file
        with self._file().open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")

    def reset(self) -> None:
        with self._lock:
            self._known, self._loaded_for = {}, None


_cache = _StrategyCache()


# --- H5: element fingerprint capture ---------------------------------------------------------

_DESCRIBE_JS = """el => {
  const clip = (s, n) => (s || '').replace(/\\s+/g, ' ').trim().slice(0, n);
  const tag = el.tagName.toLowerCase();
  const implicit = {a: el.hasAttribute('href') ? 'link' : '', button: 'button', select: 'combobox',
    textarea: 'textbox', tr: 'row', td: 'cell', th: 'columnheader', li: 'listitem', img: 'img',
    dialog: 'dialog', nav: 'navigation', form: 'form', table: 'table', h1: 'heading', h2: 'heading',
    h3: 'heading', h4: 'heading'};
  const types = {checkbox: 'checkbox', radio: 'radio', button: 'button', submit: 'button',
    file: 'button'};
  const role = el.getAttribute('role') ||
    (tag === 'input' ? (types[el.type] || 'textbox') : implicit[tag] || '');
  const label = clip(el.labels && el.labels[0] ? el.labels[0].innerText : el.getAttribute('aria-label'), 80);
  const text = clip(el.innerText || el.textContent, 100);
  const attrs = {};
  for (const a of el.attributes) {
    if (/^(id|name|type|role|for|title|alt|placeholder|href)$|^aria-/.test(a.name)) {
      attrs[a.name] = clip(a.value, 120);
    }
  }
  const generated = /\\d|^[a-z]{1,3}-[A-Za-z0-9_-]{5,}$/;
  const classes = Array.from(el.classList).filter(c => !generated.test(c)).slice(0, 6);
  let near = '';
  for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
    const t = clip(p.innerText, 200);
    if (t.length > text.length + 3) { near = t; break; }
  }
  const r = el.getBoundingClientRect();
  return {tag, role, name: label || text || clip(el.getAttribute('title') || el.getAttribute('alt') ||
    el.getAttribute('placeholder'), 80), label, text, attributes: attrs, classes, near_text: near,
    box: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]};
}"""


@dataclass(frozen=True)
class ElementFingerprint:
    """Full description of an element found on a passing run (for the healer and memory)."""

    key: str
    strategy: str
    page: str  # URL path
    section: str  # the scope, in words
    tag: str = ""
    role: str = ""
    name: str = ""
    label: str = ""
    text: str = ""
    attributes: dict[str, str] = field(default_factory=dict)
    classes: list[str] = field(default_factory=list)
    near_text: str = ""
    box: list[int] = field(default_factory=list)


FingerprintSink = Callable[[ElementFingerprint], None]
_extra_sink: FingerprintSink | None = None
_captured: set[tuple[str, str, str]] = set()


def set_fingerprint_sink(sink: FingerprintSink | None) -> None:
    """Plug in one extra sink (the agent's memory). The file sink is always on."""
    global _extra_sink  # noqa: PLW0603 - one plug-in point by design
    _extra_sink = sink


def _file_sink(fp: ElementFingerprint) -> None:
    append_jsonl("fingerprints", asdict(fp))


def capture(page: Page, found: Located) -> ElementFingerprint | None:
    """Describe the element (once per element and page per run) and send it to the sinks."""
    key = found.fingerprint.key
    if not key:
        return None
    path = urlsplit(page.url).path
    marker = (run_id(), key, path)
    if marker in _captured:
        return None
    _captured.add(marker)
    try:
        raw: dict[str, Any] = found.locator.evaluate(_DESCRIBE_JS, timeout=settings().timing.scroll)
    except Error:
        return None  # element went away right after the match: nothing to record
    text = {k: redact(str(raw.get(k, ""))) for k in ("name", "label", "text", "near_text")}
    attributes = {k: redact(v) for k, v in dict(raw.get("attributes", {})).items()}
    element = ElementFingerprint(  # every text redacted: a scope / key may hold a row's text
        key=redact(key),
        strategy=redact(found.spec.describe()),
        page=redact(path),
        section=redact(found.fingerprint.scope.describe()) if found.fingerprint.scope else "",
        tag=str(raw.get("tag", "")),
        role=str(raw.get("role", "")),
        attributes=attributes,
        classes=[redact(str(c)) for c in raw.get("classes", [])],
        box=list(raw.get("box", [])),
        **text,
    )
    for sink in (_file_sink, _extra_sink):
        if sink is None:
            continue
        try:
            sink(element)
        except Exception:
            log.exception("fingerprint sink failed (ignored)")
    return element


def reset_locator_memory() -> None:
    """Forget cache, drift and capture markers (tests)."""
    _cache.reset()
    _drift_seen.clear()
    _captured.clear()


def _xpath_literal(text: str) -> str:
    """`text` (spaces normalised) as an XPath string literal, whatever quotes it holds."""
    text = " ".join(text.split())
    if "'" not in text:
        return f"'{text}'"
    if '"' not in text:
        return f'"{text}"'
    parts = text.split("'")
    return "concat(" + ', "\'", '.join(f"'{part}'" for part in parts) + ")"
