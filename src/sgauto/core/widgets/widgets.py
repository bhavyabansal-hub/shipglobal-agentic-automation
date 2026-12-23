"""Widget helpers for the tricky parts of a UI. Built only from verified actions and checks, so
each one proves its effect, and its problems go to the help desk like any action.

    widgets.searchable_dropdown(page, L.COUNTRY, "India")
    widgets.hidden_select(page, L.CURRENCY_SELECT, "INR")
    widgets.set_date(page, L.SHIP_DATE, date(2026, 12, 18), fmt="%d/%m/%Y")
    widgets.open_tab(page, "Documents")
    widgets.close_dialog(page, L.EDIT_DIALOG, L.EDIT_DIALOG_CLOSE)
    widgets.press_escape(page, L.EDIT_DIALOG, allowed=False)   # Escape loses data here: refused
    row = widgets.find_row(page, L.ORDERS_TABLE, "ORD-123", loaded=orders_loaded, next_page=L.NEXT_PAGE)
    widgets.show_slide(page, "Free shipping", carousel=L.BANNERS, next_button=L.CAROUSEL_NEXT)
    verified.click(page, L.SAVE, expect=toast_shown(msg.SAVED))  # a toast: only a NEW one counts

No product knowledge: every fingerprint and text comes from the caller (the ui layer).
"""

from __future__ import annotations

import time
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from playwright.sync_api import Error, Page

from sgauto.core.actions import verified
from sgauto.core.actions.ui_signals import busy
from sgauto.core.config.loader import settings
from sgauto.core.constants import seconds
from sgauto.core.errors import (
    ActionNotVerifiedError,
    ConfigError,
    InfraError,
    LocatorNotFoundError,
    NotUniqueError,
    RowNotFoundError,
    WaitTimeoutError,
)
from sgauto.core.locators import UNKNOWN, Fingerprint, Scope, count, find, locate, probe
from sgauto.core.steps.checks import (
    Check,
    CheckResult,
    dialog_closed,
    has_attribute,
)
from sgauto.core.wait import poll_until

__all__ = [
    "close_dialog",
    "find_row",
    "hidden_select",
    "open_tab",
    "press_escape",
    "searchable_dropdown",
    "set_date",
    "show_slide",
]


def _need_text(value: str, what: str) -> None:
    """An empty text matches everything (every row, every element): refuse it."""
    if not value.strip():
        raise ConfigError(f"{what} is empty: it would match anything")


def searchable_dropdown(
    page: Page,
    box: Fingerprint,
    option: str,
    *,
    search: str | None = None,
    option_fp: Fingerprint | None = None,
    shows: Check | None = None,
) -> None:
    """Type into a searchable dropdown, pick `option`, and prove the box now shows it.

    `search`: what to type (default: the option without its last letter, so the box shows the
    full option only once it is really picked: a click that picks nothing cannot pass).
    `option_fp`: how to find the option when it is not an ARIA `option` (default: role option
    with exactly that name, anywhere on the page: lists are often drawn outside the box).
    `shows`: the proof. Default: the box itself shows exactly the option (its value or text), or
    an element next to it does (react-select, select2, antd clear the input and show the pick in
    a sibling). Only the box's own container counts (never a neighbouring field) and never the
    open option list (it shows the option before any pick)."""
    _need_text(option, "the dropdown option")
    # typing must never show the option by itself, or the default proof holds before any pick
    typed = search if search is not None else option[:-1]
    if shows is None and " ".join(typed.split()) == " ".join(option.split()):
        raise ConfigError(
            f"search= types the whole option '{option}': pass shows= (a proof typing cannot give)"
        )
    verified.fill(page, box, typed)
    target = option_fp or Fingerprint(
        role=("option", option), key=f"{box.key}.option" if box.key else "", literal=True
    )
    verified.click(page, target, expect=shows or _ShowsPick(box, option, target))


def hidden_select(page: Page, select: Fingerprint, option: str) -> None:
    """A native <select> hidden behind a custom-styled box: choose by label, prove it is selected."""
    _need_text(option, "the option")
    verified.select(page, select, option, visible=False)


def set_date(page: Page, field: Fingerprint, value: date, *, fmt: str = "%d/%m/%Y") -> None:
    """Type a date (like a person) and read it back.

    `<input type=date>` takes ISO dates (the browser displays them its own way); a text input
    takes `fmt`. Other date / time inputs (datetime-local, month, week, time) are not supported
    until seen on staging; a `datetime` is refused (its time would be lost or typed as text). A
    read-only field (calendar only) is refused: it needs a module helper that clicks the days,
    never a value set behind the app's back. It reads the field's type first, so a field that is
    missing then is a plain LocatorNotFoundError, not sent to the help desk (grows once real date
    fields are seen on staging)."""
    if isinstance(value, datetime):
        raise ConfigError(f"set_date takes a date, not a datetime ({value}): pass value.date()")
    kind, read_only = locate(page, field).locator.evaluate("el => [el.type || '', el.readOnly === true]")
    if kind not in ("date", "text", ""):
        raise ConfigError(f"set_date: <input type={kind}> is not supported yet ({field.describe()})")
    if read_only:
        raise ConfigError(
            f"{field.describe()} is read-only (calendar only): write a module helper that clicks it"
        )
    verified.fill(page, field, value.isoformat() if kind == "date" else value.strftime(fmt))


def open_tab(page: Page, name: str, *, scope: Scope | None = None) -> None:
    """Click the tab and prove it is the selected one (aria-selected="true")."""
    _need_text(name, "the tab name")
    tab = Fingerprint(role=("tab", name), scope=scope, key=f"tab[{name}]", literal=True)
    selected = has_attribute(tab, "aria-selected", "true")
    if selected.evaluate(page).ok:
        return  # already open: clicking it again proves nothing and changes nothing
    verified.click(page, tab, expect=selected)


def close_dialog(page: Page, dialog: Fingerprint, close_button: Fingerprint) -> None:
    """Close a dialog with its own button and prove it is gone."""
    verified.click(page, close_button, expect=dialog_closed(dialog))


def press_escape(page: Page, dialog: Fingerprint, *, allowed: bool = True) -> None:
    """Close a dialog with Escape and prove it is gone. `allowed=False` for dialogs where Escape
    loses data (a bug its own test proves, D-58): refused, so other tests use close_dialog()."""
    if not allowed:
        raise ConfigError(
            f"Escape is not allowed on {dialog.describe()} (Escape breaks it): use its close button"
        )
    verified.press(page, dialog, "Escape", expect=dialog_closed(dialog))  # it must be open now


def find_row(
    page: Page,
    table: Scope,
    text: str,
    *,
    loaded: Check,
    next_page: Fingerprint | None,
    max_pages: int = 50,
) -> Scope:
    """The table row with a cell whose whole text is `text` ("ORD-1" never matches "ORD-12"),
    paging with `next_page` until it shows up. `next_page` is required: the next button, or
    None for a table that has one page only (said on purpose, never left out by accident: page 1
    alone would call a row on page 2 "not there", a verdict on the app).

    A row on screen is found at once. "Not on this page" (page on, or not there at all) is never
    guessed from timing: `loaded` is the module's own proof that the table finished loading
    and it must be false while ANY page of it loads, page 2 included (e.g. `hidden(L.LOADER)`
    for the table's own loader). A text that stays on screen while the next page is fetched
    ("Showing 1-10 of 57", "No records") is not a proof. To be checked on real staging tables.
    On top: no loader, no "Loading..." placeholder row, and the rows unchanged for a moment.
    A cell matches when its whole text, or its own text beside a badge ("ORD-1" + "New"), is
    `text`. A table with no row elements at all (a div grid without row
    roles) -> InfraError: its rows can never be read. Paging stops only at a next button that is surely
    gone or disabled in any way (attribute, aria-disabled, a `disabled` class on it or its
    parent); two matching next buttons -> NotUniqueError; more pages after `max_pages` ->
    InfraError; fewer rows read than the grid's aria-rowcount -> InfraError.

    Returns the row's Scope, ready for its buttons: `Fingerprint(scope=row, role=("button", "Edit"))`.
    Several matching rows -> NotUniqueError (never a guess). Not on any page -> RowNotFoundError.
    The table itself missing -> LocatorNotFoundError; never loading -> WaitTimeoutError: neither
    can pass as "the row is gone" (`pytest.raises(RowNotFoundError)`)."""
    _need_text(text, "the row text")
    if max_pages < 1:  # 0 would skip the loop: "row not there" without reading the table
        raise ConfigError(f"max_pages must be 1 or more (got {max_pages})")
    row = Scope(role="row", has_text=text, exact_text=True, parent=table, literal=True)
    whole_row = Fingerprint(css=":scope", scope=row, key=f"row[{text}]")
    whole_table = Fingerprint(css=":scope", scope=table, key="table")
    drawn = 0  # data rows read on all pages, held against the table's own count (aria-rowcount)
    declared: int | None = None
    headers = 0
    for page_no in range(1, max_pages + 1):
        verdict = _read_page(page, whole_row, whole_table, text, loaded)
        if verdict is _Row.FOUND:
            return row
        if verdict is _Row.SEVERAL:
            raise NotUniqueError(f"several rows show '{text}' in {table.describe()}: give more text")
        if not _has_rows(page, whole_table):
            raise InfraError(
                f"{table.describe()} has no rows find_row can read (tr / role=row): it cannot tell "
                f"whether '{text}' is there; check through the API"
            )
        declared, rows_here, headers = _grid_counts(page, whole_table)
        drawn += rows_here
        if next_page is None or not _can_page(page, next_page):
            break
        if page_no == max_pages:  # never "not there" while pages were left unread
            raise InfraError(f"'{text}' not in the first {max_pages} pages and there are more pages")
        before = _rows_before_paging(page, whole_table)
        verified.click(page, next_page, expect=_Changed(whole_table, before, page_no + 1))
    if declared is not None and (declared < 0 or declared > drawn + headers):
        # a grid that draws only the rows on screen: rows never drawn are not proven absent
        raise InfraError(
            f"{table.describe()} only draws the rows on screen ({drawn + headers} of {declared}, "
            f"aria-rowcount): filter it so '{text}' would show, or check through the API"
        )
    raise RowNotFoundError(f"no row with '{text}' in {table.describe()}")


def show_slide(
    page: Page,
    text: str,
    *,
    carousel: Scope,
    next_button: Fingerprint,
    exact: bool = False,
    max_steps: int = 20,
) -> None:
    """Move a carousel forward until the slide showing `text` is really on screen.

    Only text inside `carousel` counts (a page heading with the same words never does), and only
    when a person sees it: inside the viewport, not hidden (aria-hidden), not covered or clipped.
    `exact=True`: an element's whole text must be `text`. Every Next click must visibly move the
    carousel (also when only `transform` moves); the slide is checked after the last click too."""
    _need_text(text, "the slide text")
    if max_steps < 0:
        raise ConfigError(f"max_steps must be 0 or more (got {max_steps})")
    whole = Fingerprint(css=":scope", scope=carousel, key="carousel")
    shown = _SlideShown(whole, text, exact)
    for step in range(max_steps + 1):
        if shown.evaluate(page).ok:
            return
        if step == max_steps:
            break
        verified.click(page, next_button, expect=shown | _SlideMoved(whole, _slide_before(page, whole)))
    raise LocatorNotFoundError(f"the carousel never showed '{text}' (after {max_steps} steps)")


# --- helpers ------------------------------------------------------------------------------------


def _wait(page: Page, check: Check) -> None:
    timeout = seconds(settings().root.defaults.timeouts_ms.dialog)
    try:
        poll_until(
            lambda: check.evaluate(page).ok, timeout_s=timeout, interval_s=_poll_s(), message=check.describe()
        )
    except WaitTimeoutError as exc:
        raise ActionNotVerifiedError(f"effect not seen: {check.describe()}") from exc


# data rows of a table, or "" while it has none or only placeholder rows
# _rows_text answers that are not rows (they start with NUL, which no row text can)
_PLACEHOLDER = "\u0000loading"  # only placeholder rows ("Loading...") so far
_NO_TABLE = "\u0000no table"  # the table itself is not on the page (or not unique)
_CHANGING = "\u0000changing"  # the page changed while reading it
_NOT_ROWS = (_PLACEHOLDER, _NO_TABLE, _CHANGING)
_ROWS_JS = """(t) => {
  const data = [...t.querySelectorAll('tr, [role=row]')]
    .filter(r => r.querySelector('td, [role=cell], [role=gridcell]'));
  const rows = data.map(r => (r.innerText || '').trim());
  const placeholder = /^(loading|please wait|fetching|searching)\\b/i;
  if (rows.length && rows.every(x => !x || placeholder.test(x))) return '\\u0000loading';
  return rows.join('\\n');
}"""


def _rows_text(page: Page, whole_table: Fingerprint) -> str:
    """The data rows' text; "" when the table has no data row; else one of _NOT_ROWS."""
    found = find(page, whole_table)
    if found is None:
        return _NO_TABLE
    try:
        return str(found.locator.evaluate(_ROWS_JS))
    except Error:
        return _CHANGING


def _rows_before_paging(page: Page, whole_table: Fingerprint) -> str:
    """The rows a page turn must change: real rows, never a placeholder, a page in flux or no
    rows (page 1's own rows would then look new and prove a Next click that did nothing)."""

    def real() -> str | None:
        now = _rows_text(page, whole_table)
        return now if now and now not in _NOT_ROWS else None

    try:
        return poll_until(real, timeout_s=_action_s(), interval_s=_poll_s(), message="rows before paging")
    except WaitTimeoutError as exc:
        raise WaitTimeoutError(f"{whole_table.describe()}: no readable rows to page from") from exc


class _Row(StrEnum):
    """What one page of a table says about the row looked for."""

    FOUND = "found"
    SEVERAL = "several"
    ABSENT = "absent"


class _Pager(StrEnum):
    """What the next-page button says."""

    END = "end"
    MORE = "more"


def _read_page(
    page: Page, whole_row: Fingerprint, whole_table: Fingerprint, text: str, loaded: Check
) -> _Row:
    """FOUND / SEVERAL / ABSENT for the current page. FOUND counts at once; the other two
    only once the page has loaded (see find_row) and the answer held still for timing_ms.settle (root.yaml).
    When time is up it raises: a missing table, a page still loading or changing is never
    'this row is not there'."""
    seen: dict[str, Any] = {"key": None, "since": 0.0, "why": "nothing read yet"}

    def settled() -> _Row | None:
        found, absent = probe(page, whole_row)
        if found is not None:
            return _Row.FOUND
        rows = _rows_text(page, whole_table)
        verdict: _Row | None = None
        if rows == _NO_TABLE:
            seen["why"] = "table not found"
        elif rows == _CHANGING or (not absent and _several(page, whole_table, text) is not True):
            seen["why"] = "the page kept changing"  # 'several' only when more than one is proven
        elif busy(page) or rows == _PLACEHOLDER:
            seen["why"] = "a loader or 'Loading...' row still shows"
        elif not loaded.evaluate(page).ok:
            seen["why"] = f"not loaded: {loaded.describe()}"
        else:  # loaded: surely absent, or (only when proven above) several
            verdict = _Row.ABSENT if absent else _Row.SEVERAL
            seen["why"] = "the rows kept changing"
        key, now = (verdict, rows), time.monotonic()
        if key != seen["key"]:
            seen.update(key=key, since=now)
            return None
        return verdict if verdict and now - seen["since"] >= _settle_s() else None

    try:
        return poll_until(
            settled, timeout_s=_action_s() + _settle_s(), interval_s=_poll_s(), message="table loaded"
        )
    except WaitTimeoutError as exc:
        if seen["why"] == "table not found":
            raise LocatorNotFoundError(f"table {whole_table.describe()} not found") from exc
        # still loading or changing: the rows on this page were never seen; never page past them
        raise WaitTimeoutError(f"table never finished loading ({seen['why']})") from exc


# [total rows the grid says it has (aria-rowcount; null when it says nothing), data rows drawn,
#  other rows drawn (headers)]
# A row drawn twice (pinned columns draw one row element per part) counts once: by its
# aria-rowindex when it has one. A count that is not a number says nothing (null).
_GRID_JS = """(t) => {
  const counted = t.matches('[aria-rowcount]') ? t : t.querySelector('[aria-rowcount]');
  const declared = counted ? parseInt(counted.getAttribute('aria-rowcount'), 10) : NaN;
  const all = [...t.querySelectorAll('tr, [role=row]')];
  const distinct = rows => {
    const indexed = rows.filter(r => r.hasAttribute('aria-rowindex'));
    return new Set(indexed.map(r => r.getAttribute('aria-rowindex'))).size + rows.length - indexed.length;
  };
  const isData = r => !!r.querySelector('td, [role=cell], [role=gridcell]');
  return [Number.isNaN(declared) ? null : declared, distinct(all.filter(isData)),
          distinct(all.filter(r => !isData(r)))];
}"""


def _grid_counts(page: Page, whole_table: Fingerprint) -> tuple[int | None, int, int]:
    """(declared total rows or None, data rows drawn, header rows drawn)."""
    found = find(page, whole_table)
    try:
        if found is None:
            raise Error("table gone")
        total, data, other = found.locator.evaluate(_GRID_JS)
    except Error as exc:
        raise WaitTimeoutError(f"{whole_table.describe()} changed while its rows were counted") from exc
    return (None if total is None else int(total), int(data), int(other))


def _has_rows(page: Page, whole_table: Fingerprint) -> bool:
    """The table has row elements at all (a header row counts). A div grid without row roles has
    none: find_row can never see its rows, so it never says one is not there."""
    found = find(page, whole_table)
    try:
        if found is None:
            raise Error("table gone")
        return bool(found.locator.evaluate("(t) => !!t.querySelector('tr, [role=row]')"))
    except Error as exc:
        raise WaitTimeoutError(f"{whole_table.describe()} changed while it was read") from exc


# rows of the table with an element whose whole text, or own text (beside a badge), is the text
_COUNT_ROWS_JS = """(t, text) => {
  const norm = s => (s || '').replace(/\\s+/g, ' ').trim();
  const shows = e => norm(e.textContent) === text
    || [...e.childNodes].some(n => n.nodeType === 3 && norm(n.textContent) === text);
  return [...t.querySelectorAll('tr, [role=row]')]
    .filter(r => [...r.querySelectorAll('*')].some(shows)).length;
}"""


def _several(page: Page, whole_table: Fingerprint, text: str) -> bool | None:
    """True when more than one row of the table shows `text`; None when it cannot be told now."""
    found = find(page, whole_table)
    if found is None:
        return None
    try:
        return int(found.locator.evaluate(_COUNT_ROWS_JS, " ".join(text.split()))) > 1
    except Error:
        return None


# Disabled: the button really is (also by a disabled fieldset), aria-disabled on it or any
# ancestor (ARIA passes it down; Playwright will not click it either), or a `disabled` mark on
# the button or its own wrapper (Bootstrap: <li class="page-item disabled"><a>Next</a>). A
# `disabled` class further up is styling, not this button.
_DISABLED_JS = """(el) => {
  const marked = n => !!n && n.matches('[disabled], .disabled');
  return el.matches(':disabled') || !!el.closest('[aria-disabled=true]')
    || marked(el) || marked(el.parentElement);
}"""


def _can_page(page: Page, next_page: Fingerprint) -> bool:
    """There is a next page: the button is there and not disabled in any way (pagers often mark
    the end only with a `disabled` class on the link's <li>). Only a button that is surely gone
    or disabled ends paging: two matches (top + bottom pager) raise NotUniqueError, a page that
    keeps changing raises WaitTimeoutError (never "no next page" on a guess). Every "end"
    answer (button gone OR disabled) must hold still for the settle time, like the rows: a
    pager drawn, or enabled, by a second slower request is not the last page."""
    end_since: list[float] = []

    def now_says() -> _Pager | None:
        found, absent = probe(page, next_page)
        if found is None:
            if absent:
                return _Pager.END
            if count(page, next_page) not in (UNKNOWN, 0, 1):
                raise NotUniqueError(
                    f"next page button {next_page.describe()} matches several: scope it to one pager"
                )
            return None  # changing: look again
        try:
            return _Pager.END if found.locator.evaluate(_DISABLED_JS) else _Pager.MORE
        except Error:
            return None

    def look() -> _Pager | None:
        says = now_says()
        if says is not _Pager.END:
            end_since.clear()
            return says
        end_since[:] = end_since or [time.monotonic()]
        return _Pager.END if time.monotonic() - end_since[0] >= _settle_s() else None

    try:
        return (
            poll_until(look, timeout_s=_action_s(), interval_s=_poll_s(), message="next page button")
            is _Pager.MORE
        )
    except WaitTimeoutError as exc:
        raise WaitTimeoutError(f"could not tell whether {next_page.describe()} leads to more pages") from exc


def _action_s() -> float:
    return seconds(settings().root.defaults.timeouts_ms.action)


def _poll_s() -> float:
    return seconds(settings().timing.poll)


def _settle_s() -> float:
    """Loaded rows / "last page" must hold still this long (late XHR re-draws)."""
    return seconds(settings().timing.settle)


# a slide is shown when a person sees it: not hidden / transparent (fade carousels stack slides
# with opacity 0), inside the viewport and the carousel, and on top at its centre: the text
# itself, or a link / caption wrapper of that same slide (never another slide or an overlay)
_SHOWN_JS = """(els, box) => els.some(el => {
  if (el.closest('[aria-hidden="true"], [hidden]')) return false;
  for (let n = el; n && n !== box.parentElement; n = n.parentElement) {
    const cs = getComputedStyle(n);
    if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) < 0.1) return false;
  }
  const r = el.getBoundingClientRect(), b = box.getBoundingClientRect();
  if (r.width < 1 || r.height < 1) return false;
  const x = r.left + r.width / 2, y = r.top + r.height / 2;
  if (x < 0 || y < 0 || x > innerWidth || y > innerHeight) return false;
  if (x < b.left || x > b.right || y < b.top || y > b.bottom) return false;
  const top = document.elementFromPoint(x, y);
  return !!top && (top === el || el.contains(top) || (top !== box && box.contains(top) && top.contains(el)));
})"""


class _SlideShown(Check):
    """A slide with this text, inside the carousel, is what a person sees."""

    def __init__(self, carousel: Fingerprint, text: str, exact: bool):
        self.carousel, self.text, self.exact = carousel, text, exact

    def evaluate(self, page: Page) -> CheckResult:
        found = find(page, self.carousel)
        if found is None:
            return CheckResult(False, "carousel not found", self.describe(), unknown=True)
        try:
            found.locator.scroll_into_view_if_needed(
                timeout=settings().timing.scroll
            )  # below the fold is not "not shown"
            box = found.locator.element_handle(timeout=settings().timing.scroll)
            ok = bool(found.locator.get_by_text(self.text, exact=self.exact).evaluate_all(_SHOWN_JS, box))
        except Error:
            return CheckResult(False, "page changing", self.describe(), unknown=True)
        return CheckResult(ok, "on screen" if ok else "not on screen", self.describe())

    def describe(self) -> str:
        return f"slide '{self.text}' on screen"


_AROUND_JS = """(box) => {
  const b = box.getBoundingClientRect();  // relative to the carousel: a page scroll is no move
  const rects = [...box.querySelectorAll('*')].slice(0, 300).map(el => {
    const r = el.getBoundingClientRect(), cs = getComputedStyle(el);
    const hidden = cs.display === 'none' || cs.visibility === 'hidden';
    const seen = hidden ? 0 : Math.round(parseFloat(cs.opacity) * 10);
    return `${Math.round(r.left - b.left)},${Math.round(r.top - b.top)},${seen}`;
  });
  // what a person sees on top at a few points of the carousel (z-index / class swaps)
  const seenOnTop = [0.25, 0.5, 0.75].map(f => {
    const top = document.elementFromPoint(b.left + b.width * f, b.top + b.height / 2);
    return top && box.contains(top) ? (top.textContent || '').trim().slice(0, 60) : '';
  });
  return (box.innerText || '') + '|' + rects.join(';') + '|' + seenOnTop.join(';');
}"""


def _slide_signature(page: Page, carousel: Fingerprint) -> str:
    """The carousel now: its text and where each element is (a slide that moves by `transform`
    changes the positions, not the text)."""
    found = find(page, carousel)
    if found is None:
        return ""
    try:
        found.locator.scroll_into_view_if_needed(
            timeout=settings().timing.scroll
        )  # whole carousel seen: same samples
        return str(found.locator.evaluate(_AROUND_JS))
    except Error:
        return ""


def _slide_before(page: Page, carousel: Fingerprint) -> str:
    """The carousel a Next click must change: a real reading, never "" (carousel missing or
    re-rendering): any later look would differ from "" and prove a dead click."""
    try:
        return poll_until(
            lambda: _slide_signature(page, carousel) or None,
            timeout_s=_action_s(),
            interval_s=_poll_s(),
            message="carousel before",
        )
    except WaitTimeoutError as exc:
        raise WaitTimeoutError(f"{carousel.describe()}: carousel could not be read before Next") from exc


class _SlideMoved(Check):
    """Proof for a Next click: the carousel changed: text, positions inside it (slide carousels),
    what is visible (fade carousels) or what is on top (stacked carousels). Limit: an autoplaying
    carousel changes by itself, so a dead click there can look like a move (the slide check still
    decides when show_slide ends)."""

    def __init__(self, carousel: Fingerprint, before: str):
        self.carousel, self.before = carousel, before

    def evaluate(self, page: Page) -> CheckResult:
        now = _slide_signature(page, self.carousel)
        moved = bool(now) and now != self.before
        return CheckResult(moved, "moved" if moved else "same", self.describe())

    def describe(self) -> str:
        return "carousel moved"


_PICK_JS = """(input, [option, menuItems]) => {
  const own = input.value !== undefined ? input.value : input.innerText;
  if ((own || '').trim() === option) return true;
  let box = input;
  for (let i = 0; i < 4; i++) {
    const up = box.parentElement;
    if (!up || up.querySelectorAll('input, select, textarea, [role=combobox]').length > 1) break;
    box = up;
  }
  return [...box.querySelectorAll('*')].some(el =>
    el !== input && !el.children.length && el.getClientRects().length &&
    !menuItems.some(m => m === el || m.contains(el)) &&
    !el.closest('[role=listbox], [role=option], datalist, [hidden], [aria-hidden="true"]') &&
    el.textContent.trim() === option);
}"""


class _ShowsPick(Check):
    """The dropdown shows exactly the option: in the box, or next to it in its own container."""

    def __init__(self, box: Fingerprint, option: str, menu_item: Fingerprint):
        self.box, self.option, self.menu_item = box, option, menu_item

    def evaluate(self, page: Page) -> CheckResult:
        found = find(page, self.box)
        if found is None:
            return CheckResult(False, "box not found", self.describe(), unknown=True)
        try:
            item = find(page, self.menu_item)  # the option clicked: still shown, it is no pick
            items = item.locator.element_handles() if item is not None else []
            ok = bool(found.locator.evaluate(_PICK_JS, [self.option, items]))
        except Error:
            return CheckResult(False, "page changing", self.describe(), unknown=True)
        return CheckResult(ok, "shown" if ok else "not shown", self.describe())

    def describe(self) -> str:
        return f"{self.box.describe()} shows '{self.option}'"


class _Changed(Check):
    """Proof for a paging click: the table shows different content than before."""

    def __init__(self, table: Fingerprint, before: str, page_no: int):
        self.table, self.before, self.page_no = table, before, page_no

    def evaluate(self, page: Page) -> CheckResult:
        now = _rows_text(page, self.table)
        # a placeholder, a missing table or a page in flux never proves a new page
        moved = bool(now) and now not in _NOT_ROWS and now != self.before
        return CheckResult(moved, "new rows" if moved else "same / loading", self.describe())

    def describe(self) -> str:
        return f"table shows page {self.page_no}"
