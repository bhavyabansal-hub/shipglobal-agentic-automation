"""Verified actions: click / fill / select / check / upload. Each one finds its element with the
full locator checks, acts, then PROVES the effect (value set, box ticked, file attached, page
reacted). Problems go to the help desk (H3); its answers are re-run and re-verified here.

    verified.fill(page, L.NAME, "Acme")
    verified.click(page, L.SAVE, expect=toast_shown(msg.SAVED))   # best: say what must happen
    verified.click(page, L.ROW_MENU, order_id=oid)                # {placeholders} filled

Never acts twice by mistake: the "did it work?" probe is built BEFORE acting, so after a slow
effect or an error raised after the click was sent, the effect is checked again before any retry.
Only healable errors (InfraError) go to the help desk; a safety stop or a config error goes up
unchanged.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from playwright.sync_api import Error, Locator, Page

from sgauto.core.actions import ui_signals
from sgauto.core.assist import ResolutionKind, TroubleKind, ask, healed, rejected
from sgauto.core.config.loader import settings
from sgauto.core.constants import BrowserEventKind, ms, seconds
from sgauto.core.errors import (
    ActionNotVerifiedError,
    BlockedError,
    ConfigError,
    InfraError,
    LocatorNotFoundError,
    NotUniqueError,
    SgautoError,
    WaitTimeoutError,
)
from sgauto.core.events import ActionUnverified, bus
from sgauto.core.locators import Fingerprint, locate
from sgauto.core.observe import observer_for, redact
from sgauto.core.state import run_id
from sgauto.core.steps.checks import Check
from sgauto.core.wait import poll_until

_TROUBLE = {
    LocatorNotFoundError: TroubleKind.LOCATOR_NOT_FOUND,
    NotUniqueError: TroubleKind.LOCATOR_NOT_UNIQUE,
    BlockedError: TroubleKind.BLOCKED,
    ActionNotVerifiedError: TroubleKind.ACTION_NOT_VERIFIED,
}

Probe = Callable[[], bool]  # "did it work?"
# Prepares the action on the found element: returns (probe, do). The probe is built BEFORE `do`
# runs, so it is known even when `do` raises after the action reached the page.
Act = Callable[[Locator], tuple[Probe, Callable[[], None]]]


def _timeout_s() -> float:
    return seconds(settings().root.defaults.timeouts_ms.action)


def _ignore(_: object) -> None:
    """Drop a return value (keeps `do` a None-returning callable)."""


def _first_line(exc: Exception) -> str:
    return redact(str(exc).splitlines()[0] if str(exc) else type(exc).__name__)


def _attempt(page: Page, fp: Fingerprint, act: Act, *, what: str, visible: bool, probes: list[Probe]) -> None:
    observer = observer_for(page)
    if observer is not None:
        observer.raise_if_unsafe()  # a previous click left staging: stop here
    ui_signals.wait_until_idle(page)
    located = locate(page, fp, enabled=True, visible=visible)
    try:
        probe, do = act(located.locator)
        probes[:] = [probe]  # known before acting: a retry can check the first try's effect
        do()
    except Error as exc:  # covered by a popup, not stable, detached, timed out after the click ...
        raise BlockedError(f"{what} on {fp.describe()} did not happen: {_first_line(exc)}") from exc
    try:
        poll_until(
            probe,
            timeout_s=_timeout_s(),
            interval_s=seconds(settings().timing.poll),
            message=what,
            retry_on=(Error,),
        )
    except WaitTimeoutError as exc:
        bus().publish(ActionUnverified(run_id=run_id(), element=fp.key, expected=what))
        hint = getattr(probe, "hint", "")
        raise ActionNotVerifiedError(f"{what} on {fp.describe()}: effect not seen{hint}") from exc


def _holds(probes: list[Probe], *, after_agent: bool = False) -> bool:
    """Did the last action's effect show up after all (slow page, or an error after the click)?

    After the agent touched the page (closed a popup ...) a "page reacted" probe cannot tell its
    changes from the click's, so only a probe for a SPECIFIC effect is asked then."""
    if not probes or (after_agent and isinstance(probes[0], _Reacted)):
        return False
    try:
        return bool(probes[0]())
    except Error:
        return False


def _perform(
    page: Page, fp: Fingerprint, act: Act, *, what: str, visible: bool = True, acts_once: bool = False
) -> None:
    """`acts_once`: once the action was sent, no answer may send it again (a key press)."""
    probes: list[Probe] = []
    try:
        _attempt(page, fp, act, what=what, visible=visible, probes=probes)
        return
    except (LocatorNotFoundError, NotUniqueError, BlockedError, ActionNotVerifiedError) as error:
        original = error
    # probes is set only when the action was tried: after "effect not seen" or an error raised
    # after the click was sent, the effect may still arrive. Then we are done: never act twice.
    if _holds(probes):
        return
    answer = ask(_TROUBLE[type(original)], original, page=page, element_key=fp.key or None)
    if _holds(probes, after_agent=True):
        return  # arrived while the agent was thinking: do NOT repeat (no double submit)
    if (
        isinstance(original, ActionNotVerifiedError)
        and answer.kind is ResolutionKind.RECOVERED_RETRY
        and probes
        and (isinstance(probes[0], _Reacted) or getattr(probes[0], "unknown", False))
    ):
        # The click DID happen; with no specific effect to look for (or one that cannot be judged:
        # an old toast replaced by a look-alike), a second click could submit twice. Refuse.
        rejected(f"{answer.kind}: the click happened and its effect cannot be told; a retry could act twice")
        raise original
    if acts_once and probes:  # sent once (a key): again could close the dialog behind, lose data
        rejected(f"{answer.kind}: {what} was already sent; it is never sent twice")
        raise original
    target = fp
    if answer.kind is ResolutionKind.USE_CANDIDATE and answer.candidate is not None:
        try:
            target = fp.only(answer.candidate)
        except SgautoError as bad:  # the agent's candidate cannot be built: its mistake, not config
            rejected(f"{answer.kind}: {bad}")
            raise original from bad
    try:
        _attempt(page, target, act, what=what, visible=visible, probes=probes)
    except InfraError as second:  # safety stops and config errors go up unchanged
        rejected(f"{answer.kind}: {second}")
        raise original from second
    healed(answer, element_key=fp.key or None)


# --- probes ------------------------------------------------------------------------------------

# Counts only changes made AFTER the click: queued records are dropped, and changes to style /
# class attributes (animations, hover) are ignored. Before the click the page is watched for a
# moment: a page that changes on its own (clock, carousel) cannot prove a click by DOM changes.
_MARK_JS = """async (watchMs) => {
  const relevant = records => records.filter(r =>
    r.type !== 'attributes' || !['style', 'class'].includes(r.attributeName)).length;
  if (!window.__sgObserver) {
    window.__sgObserver = new MutationObserver(m => { window.__sgChanges += relevant(m); });
    window.__sgObserver.observe(document,
      {subtree: true, childList: true, attributes: true, characterData: true});
  }
  window.__sgObserver.takeRecords();
  window.__sgChanges = 0;
  await new Promise(r => setTimeout(r, watchMs));
  window.__sgObserver.takeRecords();
  const noisy = window.__sgChanges > 0;
  window.__sgChanges = 0;
  return [location.href, noisy];
}"""
_CHANGES_JS = "() => window.__sgChanges === undefined ? -1 : window.__sgChanges"


class _Reacted:
    """'Did the page react to the click?' (DOM changed, URL changed, new tab, new document or a
    native dialog). On a page that changes by itself only the strong signals count."""

    def __init__(self, page: Page):
        self.page = page
        self.url, self.noisy = page.evaluate(_MARK_JS, settings().timing.noise_watch)
        self.tabs = len(page.context.pages)
        self.observer = observer_for(page)
        self.dialogs = self.observer.count(BrowserEventKind.DIALOG) if self.observer else 0
        self.hint = " (this page changes by itself: pass expect= to the click)" if self.noisy else ""

    def __call__(self) -> bool:
        page = self.page
        if page.url != self.url or len(page.context.pages) != self.tabs:
            return True
        if self.observer is not None and self.observer.count(BrowserEventKind.DIALOG) != self.dialogs:
            return True
        try:
            changes = page.evaluate(_CHANGES_JS)
        except Error:
            return True  # navigating away = the page reacted
        return changes == -1 or (changes > 0 and not self.noisy)


class _Expected:
    """'Does `expect` hold?' (and, when it held already before the click, did the page react).
    Remembers whether its last look could not tell (`unknown`)."""

    def __init__(self, page: Page, expect: Check, reacted: _Reacted | None = None):
        self.page, self.expect, self.reacted, self.unknown = page, expect, reacted, False

    def __call__(self) -> bool:
        seen = self.expect.evaluate(self.page)
        self.unknown = seen.unknown
        return seen.ok and (self.reacted is None or self.reacted())


# --- public actions ----------------------------------------------------------------------------


def click(page: Page, fp: Fingerprint, *, expect: Check | None = None, **params: Any) -> None:
    """Click, then prove it: `expect` holds (best), else the page visibly reacted.

    `expect` must be false before the click to prove anything (e.g. the "Saved" toast of the last
    save is still on screen): if it already holds, the click must ALSO make the page react."""
    what = f"click ({expect.describe()})" if expect else "click (page reacts)"
    _act_and_prove(
        page, fp.with_params(**params), expect, what, lambda loc: loc.click(timeout=ms(_timeout_s()))
    )


def press(page: Page, fp: Fingerprint, key: str, *, expect: Check, **params: Any) -> None:
    """Press a key on the element (e.g. "Escape" on a dialog) and prove `expect`: required, a key
    press has no click-like reaction to rely on. Same path as a click (staging guard, loaders,
    locate, help desk)."""
    if not key.strip():
        raise ConfigError("press: the key is empty")
    _act_and_prove(
        page,
        fp.with_params(**params),
        expect,
        f"press {key} ({expect.describe()})",
        lambda loc: loc.press(key, timeout=ms(_timeout_s())),
        acts_once=True,
    )


def _act_and_prove(
    page: Page,
    fp: Fingerprint,
    expect: Check | None,
    what: str,
    do: Callable[[Locator], None],
    *,
    acts_once: bool = False,
) -> None:
    """One action proven by `expect` (or, without one, by the page reacting)."""
    started = [0]  # before_action calls (a retry acts again): each one is ended below

    def act(loc: Locator) -> tuple[Probe, Callable[[], None]]:
        if expect is not None:
            started[0] += 1
            expect.before_action(page)  # an old toast on screen never proves this action
        if expect is None:
            probe: Probe = _Reacted(page)
        elif expect.evaluate(page).ok:  # already true: cannot prove this action alone
            probe = _Expected(page, expect, _Reacted(page))
        else:
            probe = _Expected(page, expect)
        return probe, lambda: do(loc)

    try:
        _perform(page, fp, act, what=what, acts_once=acts_once)
    finally:
        for _ in range(started[0]):
            expect.after_action(page)  # type: ignore[union-attr]  # judged: a shared check starts clean


def fill(page: Page, fp: Fingerprint, value: str, *, expect_value: str | None = None, **params: Any) -> None:
    """Type a value and read it back. `expect_value` when the field formats it (e.g. adds spaces).
    Values never appear in errors or logs."""
    fp = fp.with_params(**params)
    want = value if expect_value is None else expect_value

    def act(loc: Locator) -> tuple[Probe, Callable[[], None]]:
        return (
            lambda: loc.input_value(timeout=settings().timing.quick_look) == want,
            lambda: loc.fill(value, timeout=ms(_timeout_s())),
        )

    _perform(page, fp, act, what="fill (value read back)")


def select(page: Page, fp: Fingerprint, option: str, *, visible: bool = True, **params: Any) -> None:
    """Choose an option of a native <select> by its visible label. `visible=False` for a native
    select hidden behind a custom-styled box (widgets.hidden_select)."""
    fp = fp.with_params(**params)

    def act(loc: Locator) -> tuple[Probe, Callable[[], None]]:
        return (
            lambda: option in loc.evaluate("el => Array.from(el.selectedOptions).map(o => o.label.trim())"),
            lambda: _ignore(loc.select_option(label=option, force=not visible, timeout=ms(_timeout_s()))),
        )

    _perform(page, fp, act, what=f"select '{option}'", visible=visible)


def check(page: Page, fp: Fingerprint, checked: bool = True, **params: Any) -> None:
    """Tick (or untick) a checkbox / radio and confirm its state."""
    fp = fp.with_params(**params)

    def act(loc: Locator) -> tuple[Probe, Callable[[], None]]:
        return (
            lambda: loc.is_checked(timeout=settings().timing.quick_look) == checked,
            lambda: loc.set_checked(checked, timeout=ms(_timeout_s())),
        )

    _perform(page, fp, act, what="tick" if checked else "untick")


def upload(page: Page, fp: Fingerprint, files: Path | Sequence[Path], **params: Any) -> None:
    """Attach files to an <input type=file> (may be hidden) and confirm the names."""
    fp = fp.with_params(**params)
    paths = [files] if isinstance(files, Path) else list(files)
    names = [p.name for p in paths]

    def act(loc: Locator) -> tuple[Probe, Callable[[], None]]:
        return (
            lambda: loc.evaluate("el => Array.from(el.files || []).map(f => f.name)") == names,
            lambda: loc.set_input_files(paths, timeout=ms(_timeout_s())),
        )

    _perform(page, fp, act, what=f"upload {len(names)} file(s)", visible=False)
