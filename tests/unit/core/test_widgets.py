"""Widget helpers in a REAL browser on small HTML pages: each proves its effect, and each can fail."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path

import pytest
from playwright.sync_api import Browser, Page

from sgauto.core import Fingerprint, LocatorSpec, Scope, StrategyKind, hidden, visible, widgets
from sgauto.core.config.loader import init_settings
from sgauto.core.errors import (
    ActionNotVerifiedError,
    ConfigError,
    InfraError,
    LocatorNotFoundError,
    NotUniqueError,
    RowNotFoundError,
    WaitTimeoutError,
)
from sgauto.core.widgets import widgets as widgets_module


@pytest.fixture
def page(
    shared_browser: Browser, repo_copy: Path, env_file: Callable[[str], Path], stage: Callable[..., Path]
) -> Iterator[Page]:
    root = repo_copy / "config" / "root.yaml"
    text = root.read_text(encoding="utf-8")
    for old, new in (("action: 10000", "action: 1500"), ("navigation: 30000", "navigation: 2000")):
        text = text.replace(old, new)
    root.write_text(text.replace("dialog: 10000", "dialog: 1500"), encoding="utf-8")
    stage(apis={"admin": "http://127.0.0.1"})
    init_settings(env_file("SG_RUN_ID=test-run-widgets\n"), root_dir=repo_copy)
    context = shared_browser.new_context()
    yield context.new_page()
    context.close()


COUNTRY = Fingerprint(role=("combobox", "Country"), key="admin.demo.form.COUNTRY")

DROPDOWN = """<label for=c>Country</label><input id=c role=combobox
  oninput="opts.hidden = !this.value">
<ul id=opts role=listbox hidden>
  <li role=option onclick="c.value='India'; opts.hidden=true">India</li>
  <li role=option onclick="c.value='Indonesia'; opts.hidden=true">Indonesia</li>
</ul>"""


def test_searchable_dropdown_picks_and_proves_the_option(page: Page) -> None:
    page.set_content(DROPDOWN)
    widgets.searchable_dropdown(page, COUNTRY, "Indonesia", search="Ind")
    assert page.locator("#c").input_value() == "Indonesia"


def test_searchable_dropdown_fails_when_the_box_does_not_change(page: Page) -> None:
    page.set_content(DROPDOWN.replace("c.value='India'; ", ""))  # clicking India does nothing
    with pytest.raises(ActionNotVerifiedError):
        widgets.searchable_dropdown(page, COUNTRY, "India")


def test_hidden_select_behind_a_styled_box(page: Page) -> None:
    page.set_content("""<select id=cur style="display:none"><option>USD</option><option>INR</option></select>
      <div class=fancy>USD</div>""")
    widgets.hidden_select(page, Fingerprint(css="#cur"), "INR")
    assert page.locator("#cur").input_value() == "INR"


def test_dates_are_typed_and_read_back(page: Page) -> None:
    page.set_content("""<label>Ship <input type=date></label><label>Due <input></label>
      <label>Picked <input readonly></label>""")
    widgets.set_date(page, Fingerprint(label="Ship"), date(2026, 12, 18))
    assert page.get_by_label("Ship").input_value() == "2026-12-18"
    widgets.set_date(page, Fingerprint(label="Due"), date(2026, 12, 18), fmt="%d/%m/%Y")
    assert page.get_by_label("Due").input_value() == "18/12/2026"
    with pytest.raises(ConfigError, match="read-only"):
        widgets.set_date(page, Fingerprint(label="Picked"), date(2026, 12, 18))


def test_dates_only_go_where_they_are_understood(page: Page) -> None:
    """A time with the date, or a date/time input not seen on staging yet: refused (ConfigError,
    broken), never typed as text the browser rejects (help desk on every run)."""
    from datetime import datetime  # noqa: PLC0415

    page.set_content("""<label>Ship <input type=date></label>
      <label>Pickup <input type=datetime-local></label><label>Month <input type=month></label>""")
    with pytest.raises(ConfigError, match="date, not a datetime"):
        widgets.set_date(page, Fingerprint(label="Ship"), datetime(2026, 12, 18, 9, 30))
    for label in ("Pickup", "Month"):
        with pytest.raises(ConfigError, match="not supported"):
            widgets.set_date(page, Fingerprint(label=label), date(2026, 12, 18))


TABS = """<div role=tablist>
  <button role=tab aria-selected=true onclick="pick(this)">Details</button>
  <button role=tab aria-selected=false onclick="pick(this)">Documents</button>
  <button role=tab aria-selected=false>Broken</button></div>
<script>function pick(t) { document.querySelectorAll('[role=tab]').forEach(
  x => x.setAttribute('aria-selected', x === t)); }</script>"""


def test_open_tab_proves_the_tab_is_selected(page: Page) -> None:
    page.set_content(TABS)
    widgets.open_tab(page, "Documents")
    assert page.get_by_role("tab", name="Documents").get_attribute("aria-selected") == "true"
    with pytest.raises(ActionNotVerifiedError):
        widgets.open_tab(page, "Broken")  # clicked, never selected


def test_open_tab_on_the_tab_already_open_is_fine(page: Page) -> None:
    page.set_content(TABS)
    widgets.open_tab(page, "Documents")
    widgets.open_tab(page, "Documents")  # nothing changes on a second click: not an error
    assert page.get_by_role("tab", name="Documents").get_attribute("aria-selected") == "true"


DIALOG = Fingerprint(role=("dialog", "Edit"), key="admin.demo.form.EDIT_DIALOG")
CLOSE = Fingerprint(role=("button", "Close"), scope=Scope(role="dialog", name="Edit"))


def test_dialogs_close_by_button_or_escape_unless_escape_breaks_them(page: Page) -> None:
    html = """<div role=dialog aria-label=Edit id=d><button onclick="d.remove()">Close</button></div>
      <script>document.addEventListener('keydown', e => e.key === 'Escape' && d.remove())</script>"""
    page.set_content(html)
    widgets.close_dialog(page, DIALOG, CLOSE)
    assert page.get_by_role("dialog").count() == 0
    page.set_content(html)
    with pytest.raises(ConfigError, match="Escape breaks it"):
        widgets.press_escape(page, DIALOG, allowed=False)
    widgets.press_escape(page, DIALOG)
    assert page.get_by_role("dialog").count() == 0


def test_escape_that_does_not_close_is_not_verified(page: Page) -> None:
    page.set_content("<div role=dialog aria-label=Edit>stays</div>")
    with pytest.raises(ActionNotVerifiedError, match="closed"):
        widgets.press_escape(page, DIALOG)


def test_escape_is_a_verified_action_like_any_other(page: Page) -> None:
    """Escape goes through the same path as a click: staging guard, loaders, locate, help desk,
    proof. A missing dialog reaches the help desk (here an agent that gives up)."""
    from sgauto.core import Level, Resolution, ResolutionKind, set_assist  # noqa: PLC0415

    asked: list[object] = []

    class GiveUp:
        def on_trouble(self, trouble: object, _ctx: object) -> Resolution:
            asked.append(trouble)
            return Resolution(ResolutionKind.GIVE_UP, level=Level.L1)

    page.set_content("<p>no dialog</p>")
    set_assist(GiveUp())  # type: ignore[arg-type]
    try:
        with pytest.raises(LocatorNotFoundError):
            widgets.press_escape(page, DIALOG)
    finally:
        set_assist(None)
    assert len(asked) == 1


@pytest.mark.parametrize("answer", ["retry", "candidate"])
def test_a_key_already_pressed_is_never_pressed_again(page: Page, answer: str) -> None:
    """Escape did not close the dialog: a second Escape could close the dialog behind it (data
    lost). Whatever the agent answers, the key is pressed once; the original error stands."""
    from sgauto.core import Level, Resolution, ResolutionKind, set_assist  # noqa: PLC0415

    page.set_content("""<div role=dialog aria-label=Edit id=d>stays</div><p id=n>0</p>
      <script>document.addEventListener('keydown',
        e => { if (e.key === 'Escape') n.textContent++; })</script>""")
    kind = ResolutionKind.RECOVERED_RETRY if answer == "retry" else ResolutionKind.USE_CANDIDATE
    candidate = None if answer == "retry" else LocatorSpec(StrategyKind.CSS, "#d")

    class Retry:
        def on_trouble(self, _trouble: object, _ctx: object) -> Resolution:
            return Resolution(kind, level=Level.L1, candidate=candidate)

    set_assist(Retry())  # type: ignore[arg-type]
    try:
        with pytest.raises(ActionNotVerifiedError):
            widgets.press_escape(page, DIALOG)
    finally:
        set_assist(None)
    assert page.locator("#n").text_content() == "1"


TABLE = Scope(css="#orders")
# the module's own "table loaded" proof; test pages show .sg-loading while their data loads
LOADED = hidden(Fingerprint(css=".sg-loading", key="admin.demo.list.LOADING"))
NEXT = Fingerprint(role=("button", "Next"), key="admin.demo.list.NEXT")
PAGED = """<table id=orders><tbody id=rows></tbody></table><button id=next>Next</button>
<script>(() => {
  const pages = [["ORD-1", "ORD-2"], ["ORD-3", "ORD-10"], ["ORD-5"]];
  let at = 0;
  const row = o => `<tr><td>${o}</td><td><button>Edit</button></td></tr>`;
  const draw = () => {
    rows.innerHTML = pages[at].map(row).join("");
    next.disabled = at === pages.length - 1;
  };
  next.onclick = () => { at += 1; draw(); };
  draw();
})();</script>"""


def test_find_row_pages_until_the_row_shows(page: Page) -> None:
    page.set_content(PAGED)
    row = widgets.find_row(page, TABLE, "ORD-5", next_page=NEXT, loaded=LOADED)
    assert page.locator("#rows").inner_text().startswith("ORD-5")
    edit = Fingerprint(scope=row, role=("button", "Edit"))
    assert edit.scope is not None and edit.scope.has_text == "ORD-5"


def test_find_row_never_guesses_and_stops_at_the_last_page(page: Page) -> None:
    page.set_content(PAGED.replace('"ORD-2"', '"ORD-1"'))
    with pytest.raises(NotUniqueError, match="several rows"):
        widgets.find_row(page, TABLE, "ORD-1", next_page=NEXT, loaded=LOADED)  # two rows show ORD-1
    page.set_content(PAGED)
    with pytest.raises(RowNotFoundError, match="ORD-99"):
        widgets.find_row(page, TABLE, "ORD-99", next_page=NEXT, loaded=LOADED)


def test_find_row_matches_the_whole_cell_never_a_longer_id(page: Page) -> None:
    """ORD-12 on page 1 must not be taken for ORD-1, which is on page 2."""
    page.set_content(
        PAGED.replace('["ORD-1", "ORD-2"], ["ORD-3", "ORD-10"]', '["ORD-12", "ORD-2"], ["ORD-1", "ORD-10"]')
    )
    widgets.find_row(page, TABLE, "ORD-1", next_page=NEXT, loaded=LOADED)
    assert page.locator("#rows").inner_text().startswith("ORD-1\t")  # it paged on to the real one


SLOW = """<table id=orders><tbody id=rows></tbody></table><button id=next disabled>Next</button>
<script>(() => {
  const pages = [["ORD-1"], ["ORD-7"]];
  let at = 0;
  const draw = () => {
    rows.innerHTML = "<tr><td>Loading...</td></tr>";
    next.disabled = true;
    setTimeout(() => {
      rows.innerHTML = pages[at].map(o => `<tr><td>${o}</td></tr>`).join("");
      next.disabled = at === pages.length - 1;
    }, 400);
  };
  next.onclick = () => { at += 1; draw(); };
  draw();
})();</script>"""


def test_find_row_waits_for_rows_that_load_late(page: Page) -> None:
    """Rows arrive after a 'Loading...' placeholder, on the first page and after each Next."""
    page.set_content(SLOW)
    widgets.find_row(page, TABLE, "ORD-1", next_page=NEXT, loaded=LOADED)  # not given up while loading
    widgets.find_row(page, TABLE, "ORD-7", next_page=NEXT, loaded=LOADED)  # page 2 is read after it loaded
    assert page.locator("#rows").inner_text() == "ORD-7"


BANNERS = Scope(css="#banners")
NEXT_SLIDE = Fingerprint(role=("button", "Next"), key="admin.demo.home.NEXT_SLIDE")


def test_show_slide_moves_the_carousel_forward(page: Page) -> None:
    page.set_content("""<div id=banners><div id=slide>Welcome</div></div><button aria-label=Next>&gt;</button>
      <script>const s = ["Welcome", "New rates", "Free shipping"]; let i = 0;
        document.querySelector('button').onclick = () => slide.textContent = s[++i % s.length];</script>""")
    widgets.show_slide(page, "Free shipping", carousel=BANNERS, next_button=NEXT_SLIDE)
    assert page.locator("#slide").inner_text() == "Free shipping"
    with pytest.raises(LocatorNotFoundError):
        widgets.show_slide(page, "Never shown", carousel=BANNERS, next_button=NEXT_SLIDE, max_steps=4)


TRACK = """<style>#view{width:300px;overflow:hidden} #track{display:flex;transition:none}
  #track div{min-width:300px}</style>
<div id=banners><div id=view><div id=track>
  <div>Welcome</div><div>New rates</div><div>Free shipping</div></div></div></div>
<button aria-label=Next>&gt;</button>
<script>(() => { let i = 0; document.querySelector('button').onclick = () => {
  i = (i + 1) % 3; track.style.transform = `translateX(-${i * 300}px)`; }; })();</script>"""


def test_show_slide_on_a_sliding_track(page: Page) -> None:
    """Every slide is in the DOM and 'visible' to Playwright; only one is on screen. The carousel
    moves by transform only (no text change): still proven."""
    page.set_content(TRACK)
    widgets.show_slide(page, "Free shipping", carousel=BANNERS, next_button=NEXT_SLIDE)
    assert page.locator("#track").evaluate("t => t.style.transform") == "translateX(-600px)"


def test_show_slide_ignores_the_same_words_outside_the_carousel(page: Page) -> None:
    """The page heading says 'Free shipping' too: only the carousel's own slide counts."""
    page.set_content("<h1>Free shipping on all orders</h1>" + TRACK)
    widgets.show_slide(page, "Free shipping", carousel=BANNERS, next_button=NEXT_SLIDE)
    assert page.locator("#track").evaluate("t => t.style.transform") == "translateX(-600px)"


def test_show_slide_counts_the_slide_brought_by_the_last_click(page: Page) -> None:
    page.set_content(TRACK)  # 'Free shipping' is 2 clicks away: max_steps=2 is enough
    widgets.show_slide(page, "Free shipping", carousel=BANNERS, next_button=NEXT_SLIDE, max_steps=2)


REACT_SELECT = """<label>Country <div class=ctl><div id=picked></div>
  <input id=c role=combobox aria-label=Country oninput="opts.hidden = !this.value"></div></label>
<label>Billing country <div class=ctl><div>India</div><input role=combobox aria-label=Billing></div></label>
<ul id=opts role=listbox hidden>
  <li role=option onclick="picked.textContent='India'; c.value=''; opts.hidden=true">India</li>
  <li role=option onclick="opts.hidden=true">Indonesia</li>
</ul>"""


def test_searchable_dropdown_that_clears_its_input_and_shows_the_pick_beside_it(page: Page) -> None:
    """react-select / select2 / antd: the input is emptied, the pick shows in a sibling."""
    page.set_content(REACT_SELECT)
    widgets.searchable_dropdown(page, COUNTRY, "India")
    assert page.locator("#picked").inner_text() == "India"


def test_searchable_dropdown_never_proven_by_a_neighbouring_field_or_the_open_list(page: Page) -> None:
    """'Indonesia' picks nothing here: the Billing field next door showing a value, or the option
    in the open list, must not count as the pick."""
    page.set_content(REACT_SELECT.replace("<div>India</div>", "<div>Indonesia</div>"))
    with pytest.raises(ActionNotVerifiedError):
        widgets.searchable_dropdown(page, COUNTRY, "Indonesia")


VERY_SLOW = """<table id=orders><thead><tr><th>Order</th></tr></thead><tbody id=rows>
  <tr><td>Loading...</td></tr></tbody></table>
<script>setTimeout(() => rows.innerHTML = "<tr><td>ORD-123</td></tr>", 2000);</script>"""


def test_find_row_waits_past_the_settle_time_for_a_placeholder_row(page: Page) -> None:
    """'Loading...' for 2 s (longer than the settle time; within the action timeout + settle)."""
    page.set_content(VERY_SLOW)
    widgets.find_row(page, TABLE, "ORD-123", next_page=None, loaded=LOADED)


def test_find_row_a_real_empty_answer_ends_the_search(page: Page) -> None:
    """A 'No records found' row is empty only with the module's proof (the same row is often
    drawn first, before the data arrives)."""
    page.set_content("<table id=orders><tr><th>Order</th></tr><tr><td>No records found</td></tr></table>")
    no_records = visible(Fingerprint(css="#orders td", key="admin.demo.list.NO_RECORDS"))
    with pytest.raises(RowNotFoundError, match="ORD-123"):
        widgets.find_row(page, TABLE, "ORD-123", next_page=None, loaded=no_records)


PAGER = """<table id=orders><tbody id=rows><tr><td>ORD-1</td></tr></tbody></table>
<ul><li class="page-item disabled"><a class=page-link href="#">Next</a></li></ul>"""


def test_find_row_stops_at_a_next_link_disabled_only_by_a_class(page: Page) -> None:
    """Bootstrap pagers: the last page has <li class="disabled"><a>Next</a>; clicking it changes
    nothing. That is the end of the table (not found), never 'effect not seen' + help desk."""
    page.set_content(PAGER)
    with pytest.raises(RowNotFoundError, match="ORD-9"):
        widgets.find_row(
            page,
            TABLE,
            "ORD-9",
            next_page=Fingerprint(role=("link", "Next"), key="admin.demo.list.NEXT_LINK"),
            loaded=LOADED,
        )


INLINE_MENU = """<label>Country <div class=ctl><div id=picked></div>
  <input id=c role=combobox aria-label=Country oninput="opts.hidden = !this.value">
  <ul id=opts role=listbox hidden>
    <li role=option onclick="note.textContent='clicked'">India</li></ul></div></label>
<p id=note></p>"""


def test_searchable_dropdown_never_proven_by_its_own_open_menu(page: Page) -> None:
    """react-select draws the menu INSIDE the field's container: the option text there, while
    the menu stays open and nothing is picked, must not count as the pick (the click does change
    the page, so only this rule can catch it)."""
    page.set_content(INLINE_MENU)
    with pytest.raises(ActionNotVerifiedError):
        widgets.searchable_dropdown(page, COUNTRY, "India")


BELOW_FOLD = '<div style="height:2000px">spacer</div>' + TRACK.replace("<button", "<button style='margin:0'")


def test_show_slide_scrolls_to_a_carousel_below_the_fold(page: Page) -> None:
    """Below the fold, already on the wanted slide: no click (a click would move it away)."""
    page.set_content(BELOW_FOLD)
    widgets.show_slide(page, "Welcome", carousel=BANNERS, next_button=NEXT_SLIDE)
    assert page.locator("#track").evaluate("t => t.style.transform") == ""


def test_show_slide_accepts_a_link_wrapping_the_slide(page: Page) -> None:
    page.set_content(
        TRACK.replace("<div>Free shipping</div>", '<a href="#"><div>Free shipping</div></a>').replace(
            "<div>Welcome</div>", '<a href="#" style="display:block;min-width:300px"><div>Welcome</div></a>'
        )
    )
    widgets.show_slide(page, "Welcome", carousel=BANNERS, next_button=NEXT_SLIDE)
    assert page.locator("#track").evaluate("t => t.style.transform") == ""


FADE = """<div id=banners style="position:relative;width:300px;height:80px">
  <div class=s style="position:absolute;inset:0;opacity:1">Welcome</div>
  <div class=s style="position:absolute;inset:0;opacity:0">New rates</div>
  <div class=s style="position:absolute;inset:0;opacity:0">Free shipping</div></div>
<button aria-label=Next>&gt;</button>
<script>(() => { let i = 0; const s = document.querySelectorAll('.s');
  document.querySelector('button').onclick = () => {
    s[i].style.opacity = 0; i = (i + 1) % 3; s[i].style.opacity = 1; };
})();</script>"""


def test_show_slide_never_takes_an_invisible_faded_slide(page: Page) -> None:
    """Fade carousels stack every slide; the hidden ones have opacity 0 but still sit on top."""
    page.set_content(FADE)
    widgets.show_slide(page, "Free shipping", carousel=BANNERS, next_button=NEXT_SLIDE)
    assert page.locator(".s").nth(2).evaluate("e => e.style.opacity") == "1"


DEAD_NEXT = TRACK.replace(
    "<button aria-label=Next>", '<div style="height:3000px"></div><button aria-label=Next>'
).replace("track.style.transform = `translateX(-${i * 300}px)`;", "")


def test_show_slide_a_dead_next_click_is_not_proof_even_when_the_page_scrolls(page: Page) -> None:
    """The Next button is far below: clicking it scrolls the page (every position on screen
    changes) but the carousel does not move. That must not count as 'moved'."""
    page.set_content(DEAD_NEXT)
    with pytest.raises(ActionNotVerifiedError):  # the FIRST click must already fail (max_steps=1)
        widgets.show_slide(page, "Free shipping", carousel=BANNERS, next_button=NEXT_SLIDE, max_steps=1)


CUSTOM_MENU = """<label>Country <div class=ctl><input id=c role=combobox aria-label=Country
    oninput="menu.hidden = !this.value"><div id=menu class=menu hidden>
    <div class=item onclick="note.textContent='clicked'">India</div></div></div></label>
<p id=note></p>"""


def test_searchable_dropdown_custom_menu_is_never_the_pick(page: Page) -> None:
    """A non-ARIA menu inside the field shows 'India' before the click. The click picks nothing,
    the menu stays open and the page changes elsewhere: the menu item itself (`option_fp`) must
    never count as the pick."""
    page.set_content(CUSTOM_MENU)
    with pytest.raises(ActionNotVerifiedError):
        widgets.searchable_dropdown(
            page, COUNTRY, "India", option_fp=Fingerprint(css=".item", key="admin.demo.ITEM")
        )


STUCK = """<table id=orders><tbody id=rows><tr><td>Loading...</td></tr></tbody></table>
<button id=next onclick="this.textContent='clicked'">Next</button>"""


def test_find_row_never_pages_past_a_table_that_never_loaded(page: Page) -> None:
    """Still 'Loading...' when the time is up: that is not an empty page. Stop and say so;
    never click Next past rows that were never seen."""
    page.set_content(STUCK)
    with pytest.raises(WaitTimeoutError, match="never finished loading"):
        widgets.find_row(page, TABLE, "ORD-1", next_page=NEXT, loaded=LOADED)
    assert page.locator("#next").inner_text() == "Next"


STACKED = """<div id=banners style="position:relative;width:300px;height:80px">
  <div class=s style="position:absolute;inset:0;background:#fff;z-index:2">Welcome</div>
  <div class=s style="position:absolute;inset:0;background:#fff;z-index:1">New rates</div>
  <div class=s style="position:absolute;inset:0;background:#fff;z-index:1">Free shipping</div></div>
<button aria-label=Next>&gt;</button>
<script>(() => { let i = 0; const s = document.querySelectorAll('.s');
  document.querySelector('button').onclick = () => {
    s[i].style.zIndex = 1; i = (i + 1) % 3; s[i].style.zIndex = 2; };
})();</script>"""


def test_show_slide_never_takes_a_slide_stacked_behind_another(page: Page) -> None:
    """Slides stacked by z-index (all opaque): the one behind is covered by ANOTHER slide of the
    same carousel. Only the slide's own wrapper may cover its text."""
    page.set_content(STACKED)
    widgets.show_slide(page, "Free shipping", carousel=BANNERS, next_button=NEXT_SLIDE)
    assert page.locator(".s").nth(2).evaluate("e => e.style.zIndex") == "2"


def test_a_page_scroll_is_not_a_carousel_move(page: Page) -> None:
    """The move proof measures inside the carousel: a page scroll or content loading above it
    moves everything on screen, but not the slides relative to their carousel."""
    from sgauto.core.widgets.widgets import _slide_signature, _SlideMoved  # noqa: PLC0415

    page.set_content(TRACK + '<div style="height:3000px"></div>')
    whole = Fingerprint(css=":scope", scope=BANNERS, key="carousel")
    moved = _SlideMoved(whole, _slide_signature(page, whole))
    page.evaluate("window.scrollBy(0, 40)")
    assert not moved.evaluate(page).ok
    # a lazy banner loads ABOVE the carousel: everything shifts down, nothing in it moved
    page.evaluate("document.body.insertAdjacentHTML('afterbegin', '<div style=\"height:50px\">ad</div>')")
    assert not moved.evaluate(page).ok
    page.locator("button").click()
    assert moved.evaluate(page).ok  # a real move still counts


RELOADING_PAGER = """<table id=orders><tbody id=rows><tr><td>ORD-1</td></tr></tbody></table>
<button id=next>Next</button>
<script>next.onclick = () => {
  rows.innerHTML = "<tr><td>Loading...</td></tr>";
  setTimeout(() => rows.innerHTML = "<tr><td>ORD-1</td></tr>", 300);  // the same page again
};</script>"""


def test_a_loading_row_is_no_proof_that_paging_worked(page: Page) -> None:
    """Next shows 'Loading...' and then the SAME rows: the click did not reach a new page."""
    page.set_content(RELOADING_PAGER)
    with pytest.raises(ActionNotVerifiedError):
        widgets.find_row(page, TABLE, "ORD-9", next_page=NEXT, loaded=LOADED)


def test_a_missing_table_is_not_a_missing_row(page: Page) -> None:
    """'Row not there' must be provable: a page without the table (error page, wrong route) is a
    different error, so `pytest.raises(RowNotFoundError)` can never pass on it."""
    page.set_content("<h1>Something went wrong</h1>")
    with pytest.raises(LocatorNotFoundError, match="table") as missing:
        widgets.find_row(page, TABLE, "ORD-1", next_page=None, loaded=LOADED)
    assert not isinstance(missing.value, RowNotFoundError)
    page.set_content(PAGED)
    with pytest.raises(RowNotFoundError, match="ORD-99") as absent:
        widgets.find_row(page, TABLE, "ORD-99", next_page=NEXT, loaded=LOADED)
    assert not isinstance(absent.value, LocatorNotFoundError)


def test_an_uncertain_look_is_not_several_rows(page: Page, monkeypatch: pytest.MonkeyPatch) -> None:
    """The page keeps re-rendering, so every look is uncertain: that is not 'several rows'."""
    page.set_content(PAGED)
    monkeypatch.setattr(widgets_module, "probe", lambda *_a, **_k: (None, False))
    with pytest.raises(WaitTimeoutError, match="kept changing"):
        widgets.find_row(page, TABLE, "ORD-1", next_page=None, loaded=LOADED)


@pytest.mark.parametrize("blank", ["", "   "])
def test_blank_texts_are_refused_never_match_everything(page: Page, blank: str) -> None:
    page.set_content(PAGED)
    with pytest.raises(ConfigError, match="empty"):
        widgets.find_row(page, TABLE, blank, next_page=None, loaded=LOADED)
    with pytest.raises(ConfigError, match="empty"):
        widgets.show_slide(page, blank, carousel=BANNERS, next_button=NEXT_SLIDE)
    with pytest.raises(ConfigError, match="empty"):
        widgets.searchable_dropdown(page, COUNTRY, blank)
    with pytest.raises(ConfigError, match="empty"):
        widgets.hidden_select(page, COUNTRY, blank)
    with pytest.raises(ConfigError, match="empty"):
        widgets.open_tab(page, blank)


@pytest.mark.parametrize("limit", [0, -1])
def test_a_page_limit_below_one_is_refused_never_row_gone_without_looking(page: Page, limit: int) -> None:
    """max_pages=0 would skip the loop and say "row not there" without reading the table."""
    page.set_content(PAGED)
    with pytest.raises(ConfigError, match="max_pages"):
        widgets.find_row(page, TABLE, "ORD-1", next_page=NEXT, max_pages=limit, loaded=LOADED)
    with pytest.raises(ConfigError, match="max_steps"):
        widgets.show_slide(page, "Sale", carousel=BANNERS, next_button=NEXT_SLIDE, max_steps=-1)


# --- round 6: "row not there" only when it is proven -----------------------------------------


def test_two_next_buttons_never_end_the_search_early(page: Page) -> None:
    """Top and bottom pagers both say Next: not knowing which one is not 'no next page'."""
    page.set_content(PAGED + '<button onclick="next.click()">Next</button>')
    with pytest.raises(NotUniqueError, match="next page"):
        widgets.find_row(page, TABLE, "ORD-5", next_page=NEXT, loaded=LOADED)


def test_more_pages_after_the_limit_is_not_row_gone(page: Page) -> None:
    page.set_content(PAGED)  # ORD-5 is on page 3
    with pytest.raises(InfraError, match="more pages") as stopped:
        widgets.find_row(page, TABLE, "ORD-5", next_page=NEXT, max_pages=2, loaded=LOADED)
    assert not isinstance(stopped.value, RowNotFoundError)
    with pytest.raises(RowNotFoundError):  # the real last page ends the search
        widgets.find_row(page, TABLE, "ORD-99", next_page=NEXT, max_pages=3, loaded=LOADED)


def test_a_table_whose_loaded_proof_never_holds_is_never_called_empty(page: Page) -> None:
    page.set_content(
        "<p class=sg-loading>fetching</p>"
        "<table id=orders><thead><tr><th>Order</th></tr></thead><tbody></tbody></table>"
    )
    with pytest.raises(WaitTimeoutError, match="not loaded") as unsure:
        widgets.find_row(page, TABLE, "ORD-9", next_page=None, loaded=LOADED)
    assert not isinstance(unsure.value, RowNotFoundError)


def test_a_grid_without_readable_rows_is_never_row_gone(page: Page) -> None:
    """A div grid without row roles: find_row cannot read its rows at all."""
    page.set_content("<div id=orders><div class=row><div>ORD-1</div><div>New</div></div></div>")
    for text in ("ORD-1", "ORD-9"):
        with pytest.raises(InfraError, match="no rows") as unsure:
            widgets.find_row(page, TABLE, text, next_page=None, loaded=LOADED)
        assert not isinstance(unsure.value, RowNotFoundError)


def test_an_empty_message_repeating_the_searched_text_is_a_real_answer(page: Page) -> None:
    """'No orders match ORD-1' after deleting ORD-1: the row is not there."""
    page.set_content(
        "<div id=orders><table><thead><tr><th>Order</th></tr></thead><tbody></tbody></table>"
        "<p>No orders match <strong>ORD-1</strong></p></div>"
    )
    with pytest.raises(RowNotFoundError):
        widgets.find_row(page, TABLE, "ORD-1", next_page=None, loaded=LOADED)


def test_an_empty_table_is_accepted_with_proof(page: Page) -> None:
    """The module says what 'loaded' looks like (its 'No records' message outside the table)."""
    page.set_content(
        "<table id=orders><thead><tr><th>Order</th></tr></thead><tbody></tbody></table>"
        "<p id=empty>No records</p>"
    )
    no_records = visible(Fingerprint(css="#empty", key="admin.demo.list.NO_RECORDS"))
    with pytest.raises(RowNotFoundError, match="ORD-9"):
        widgets.find_row(page, TABLE, "ORD-9", next_page=None, loaded=no_records)


DECORATED = PAGED.replace("<td>${o}</td>", "<td>${o} <span class=badge>New</span></td>")


def test_a_cell_with_a_badge_still_matches_its_text(page: Page) -> None:
    page.set_content(DECORATED)
    widgets.find_row(page, TABLE, "ORD-5", next_page=NEXT, loaded=LOADED)
    assert page.locator("#rows").inner_text().startswith("ORD-5")
    page.set_content(
        DECORATED.replace(
            '["ORD-1", "ORD-2"], ["ORD-3", "ORD-10"]', '["ORD-12", "ORD-2"], ["ORD-1", "ORD-10"]'
        )
    )
    widgets.find_row(page, TABLE, "ORD-1", next_page=NEXT, loaded=LOADED)  # ORD-12 + badge is never ORD-1
    assert page.locator("#rows").inner_text().startswith("ORD-1 ")
    page.set_content(DECORATED.replace('"ORD-2"', '"ORD-1"'))
    with pytest.raises(NotUniqueError, match="several rows"):
        widgets.find_row(page, TABLE, "ORD-1", next_page=NEXT, loaded=LOADED)


def test_a_next_button_unreadable_for_a_moment_is_looked_at_again(
    page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A re-rendering pager is 'cannot tell yet', never 'no next page' (that would end the search
    early and call a row on page 3 gone)."""
    real_probe = widgets_module.probe
    unsure = {"left": 2}

    def flaky(page_: Page, fp: Fingerprint, **kw: bool) -> object:
        if fp is NEXT and unsure["left"] > 0:
            unsure["left"] -= 1
            return (None, False)  # not readable right now
        return real_probe(page_, fp, **kw)

    monkeypatch.setattr(widgets_module, "probe", flaky)
    page.set_content(PAGED)
    widgets.find_row(page, TABLE, "ORD-5", next_page=NEXT, loaded=LOADED)
    unsure["left"] = 10_000  # never readable: an error, never "row not there"
    page.set_content(PAGED)
    with pytest.raises(WaitTimeoutError, match="more pages"):
        widgets.find_row(page, TABLE, "ORD-5", next_page=NEXT, loaded=LOADED)


EMPTY_FIRST = """<p class=sg-loading>fetching</p>
<table id=orders><thead><tr><th>Order</th><th>Status</th></tr></thead><tbody id=rows>
  <tr><td colspan=2>No records found</td></tr></tbody></table>
<script>setTimeout(() => {
  rows.innerHTML = "<tr><td>ORD-1</td><td>New</td></tr>"; document.querySelector(".sg-loading").remove();
}, 1800);</script>"""


def test_an_empty_state_row_shown_before_the_data_is_not_row_gone(page: Page) -> None:
    page.set_content(EMPTY_FIRST)
    widgets.find_row(
        page, TABLE, "ORD-1", next_page=None, loaded=LOADED
    )  # waits past the early "No records found"
    page.set_content(EMPTY_FIRST.replace("setTimeout", "void"))  # the data never comes
    with pytest.raises(WaitTimeoutError, match="not loaded") as unsure:
        widgets.find_row(page, TABLE, "ORD-1", next_page=None, loaded=LOADED)
    assert not isinstance(unsure.value, RowNotFoundError)


VIRTUAL = (
    "<div id=orders role=grid aria-rowcount=200>"
    + "".join(f"<div role=row><div role=gridcell>ORD-{i}</div></div>" for i in range(1, 31))
    + "</div>"
)


def test_a_virtual_grid_never_says_row_gone(page: Page) -> None:
    """200 rows, 30 drawn: a row off screen is not proven absent."""
    page.set_content(VIRTUAL)
    widgets.find_row(page, TABLE, "ORD-7", next_page=None, loaded=LOADED)  # drawn rows are found
    with pytest.raises(InfraError, match="only draws") as unsure:
        widgets.find_row(page, TABLE, "ORD-150", next_page=None, loaded=LOADED)
    assert not isinstance(unsure.value, RowNotFoundError)


SIZES = """<label for=c>Size</label><input id=c role=combobox oninput="opts.hidden = false"
  onfocus="opts.hidden = false">
<ul id=opts role=listbox hidden><li role=option onclick="opts.hidden = true">M</li></ul>"""
SIZE = Fingerprint(role=("combobox", "Size"), key="admin.demo.form.SIZE")


def test_a_dropdown_whose_typing_already_shows_the_option_proves_nothing(page: Page) -> None:
    """Typing 'M' shows 'M' before any pick: the click (which only closes the list) must not pass."""
    page.set_content(SIZES)
    with pytest.raises(ActionNotVerifiedError):
        widgets.searchable_dropdown(page, SIZE, "M")
    with pytest.raises(ConfigError, match="shows="):
        widgets.searchable_dropdown(page, COUNTRY, "India", search="India")


# --- round 8 -------------------------------------------------------------------------------------

# an ARIA grid that pages: aria-rowcount is the WHOLE table (1 header + 7 data rows), 3 a page
ARIA_PAGED = """<div id=orders role=grid aria-rowcount=8>
  <div role=row><div role=columnheader>Order</div></div><div id=rows role=rowgroup></div></div>
<button id=next>Next</button>
<script>(() => {
  const pages = [["ORD-1", "ORD-2", "ORD-3"], ["ORD-4", "ORD-5", "ORD-6"], ["ORD-7"]];
  let at = 0;
  const draw = () => {
    rows.innerHTML = pages[at].map(o => `<div role=row><div role=gridcell>${o}</div></div>`).join("");
    next.disabled = at === pages.length - 1;
  };
  next.onclick = () => { at += 1; draw(); };
  draw();
})();</script>"""


def test_a_paged_aria_grid_is_paged_not_called_virtual(page: Page) -> None:
    page.set_content(ARIA_PAGED)
    widgets.find_row(page, TABLE, "ORD-7", next_page=NEXT, loaded=LOADED)
    page.set_content(ARIA_PAGED)
    with pytest.raises(RowNotFoundError):  # all 7 rows were seen: really not there
        widgets.find_row(page, TABLE, "ORD-99", next_page=NEXT, loaded=LOADED)


def test_a_paged_grid_that_draws_only_part_of_each_page_never_says_row_gone(page: Page) -> None:
    page.set_content(ARIA_PAGED.replace("pages[at].map", "pages[at].slice(0, 2).map"))
    with pytest.raises(InfraError, match="only draws") as unsure:
        widgets.find_row(page, TABLE, "ORD-99", next_page=NEXT, loaded=LOADED)
    assert not isinstance(unsure.value, RowNotFoundError)


BRACES = """<table id=orders><tr><th>Template</th><th></th></tr>
  <tr><td>Your order {order_id} is shipped</td><td><button>Edit</button></td></tr></table>
<div role=tablist><button role=tab aria-selected=true>Main</button>
  <button role=tab aria-selected=false
    onclick="this.setAttribute('aria-selected', 'true')">Plan {beta}</button></div>"""


def test_product_text_with_braces_is_text_not_a_template(page: Page) -> None:
    page.set_content(BRACES)
    row = widgets.find_row(page, TABLE, "Your order {order_id} is shipped", next_page=None, loaded=LOADED)
    edit = Fingerprint(scope=row, role=("button", "Edit"), key="admin.demo.list.EDIT").with_params(x="1")
    assert edit.scope is not None and edit.scope.has_text == "Your order {order_id} is shipped"
    assert not edit.unfilled()
    widgets.open_tab(page, "Plan {beta}")


# the table first shows OLD rows (the last filter's results) with no loader or placeholder;
# the real rows replace them later: only the module's loaded proof tells
STALE_FIRST = """<p class=sg-loading>fetching</p>
<table id=orders><thead><tr><th>Order</th></tr></thead><tbody id=rows><tr><td>ORD-1</td></tr></tbody></table>
<script>setTimeout(() => {
  rows.innerHTML = "<tr><td>ORD-7</td></tr>"; document.querySelector(".sg-loading").remove();
}, 1800);</script>"""


def test_rows_are_never_judged_while_the_loaded_proof_is_false(page: Page) -> None:
    """Old rows held still for longer than the settle time: still not the answer."""
    page.set_content(STALE_FIRST)
    widgets.find_row(page, TABLE, "ORD-7", next_page=None, loaded=LOADED)


# pinned columns: each row is drawn twice (left part + centre part), same aria-rowindex
PINNED = (
    "<div id=orders role=grid aria-rowcount=21><div role=row aria-rowindex=1>"
    "<div role=columnheader>Order</div></div>"
    + "".join(
        f"<div role=row aria-rowindex={i + 1}><div role=gridcell>ORD-{i}</div></div>"
        f"<div role=row aria-rowindex={i + 1}><div role=gridcell>x{i}</div></div>"
        for i in range(1, 11)
    )
    + "</div>"
)


def test_a_row_drawn_twice_counts_once_against_aria_rowcount(page: Page) -> None:
    """20 rows declared, 10 drawn (twice each): rows 11-20 were never seen."""
    page.set_content(PINNED)
    with pytest.raises(InfraError, match="only draws") as unsure:
        widgets.find_row(page, TABLE, "ORD-15", next_page=None, loaded=LOADED)
    assert not isinstance(unsure.value, RowNotFoundError)


def test_a_row_count_that_is_not_a_number_says_nothing(page: Page) -> None:
    page.set_content(VIRTUAL.replace("aria-rowcount=200", 'aria-rowcount=""'))
    with pytest.raises(RowNotFoundError):  # no ValueError: the grid declared no usable count
        widgets.find_row(page, TABLE, "ORD-150", next_page=None, loaded=LOADED)


def test_a_table_gone_while_counting_is_its_own_error(page: Page) -> None:
    page.set_content("<p>no table</p>")
    whole = Fingerprint(css=":scope", scope=TABLE, key="table")
    with pytest.raises(WaitTimeoutError, match="while its rows were counted"):
        widgets_module._grid_counts(page, whole)


def test_a_disabled_mark_far_above_the_next_button_does_not_end_paging(page: Page) -> None:
    """Only the button (really disabled, or marked) or its own wrapper ends paging."""
    html = PAGED.replace(
        "<button id=next>Next</button>",
        '<div class="toolbar disabled"><div><span><button id=next>Next</button></span></div></div>',
    )
    page.set_content(html)
    widgets.find_row(page, TABLE, "ORD-5", next_page=NEXT, loaded=LOADED)


def test_a_cell_with_a_non_breaking_space_and_a_badge_still_matches(page: Page) -> None:
    page.set_content(
        "<table id=orders><thead><tr><th>Name</th></tr></thead><tbody>"
        "<tr><td>Acme&nbsp;Ltd <span class=badge>New</span></td></tr></tbody></table>"
    )
    widgets.find_row(page, TABLE, "Acme Ltd", next_page=None, loaded=LOADED)


def test_paging_is_never_left_out_by_accident(page: Page) -> None:
    """Without next_page only page 1 is read: "not there" would judge the app on a row that
    sits on page 2. The caller must say it: a next button, or None for a one-page table."""
    page.set_content(PAGED)
    with pytest.raises(TypeError, match="next_page"):
        widgets.find_row(page, TABLE, "ORD-15", loaded=LOADED)  # type: ignore[call-arg]


# rows come from one request, the pager from a second, slower one (after the rows settled)
LATE_PAGER = """<table id=orders><thead><tr><th>Order</th></tr></thead><tbody id=rows>
<tr><td>ORD-1</td></tr></tbody></table><div id=pager></div>
<script>
const page2 = () => { rows.innerHTML = "<tr><td>ORD-2</td></tr>"; next.disabled = true; };
setTimeout(() => {
  pager.innerHTML = "<button id=next>Next</button>"; next.onclick = page2;
}, 1700);
</script>"""


def test_a_pager_drawn_after_the_rows_is_never_the_last_page(page: Page) -> None:
    page.set_content(LATE_PAGER)
    widgets.find_row(page, TABLE, "ORD-2", next_page=NEXT, loaded=LOADED)


def test_the_rows_before_a_page_turn_are_real_rows_never_a_placeholder(page: Page) -> None:
    """A "Loading..." row (auto-refresh) read as "before" would make page 1's own rows look like
    a new page: the snapshot waits for real rows, or gives up (never a guessed page turn)."""
    whole_table = Fingerprint(css=":scope", scope=TABLE, key="table")
    page.set_content(STUCK)
    with pytest.raises(WaitTimeoutError, match="rows"):
        widgets_module._rows_before_paging(page, whole_table)
    page.set_content(
        STUCK + '<script>setTimeout(() => rows.innerHTML = "<tr><td>ORD-1</td></tr>", 500)</script>'
    )
    assert widgets_module._rows_before_paging(page, whole_table) == "ORD-1"


# the pager draws Next disabled until the count request returns (after the rows settled)
LATE_COUNT = """<table id=orders><thead><tr><th>Order</th></tr></thead><tbody id=rows>
<tr><td>ORD-1</td></tr></tbody></table><button id=next disabled>Next</button>
<script>
next.onclick = () => { rows.innerHTML = "<tr><td>ORD-2</td></tr>"; next.disabled = true; };
setTimeout(() => next.disabled = false, 1700);
</script>"""


def test_a_next_button_disabled_only_until_the_count_arrives_is_never_the_last_page(page: Page) -> None:
    """Any "no more pages" answer (button gone OR disabled) must hold still for the settle time."""
    page.set_content(LATE_COUNT)
    widgets.find_row(page, TABLE, "ORD-2", next_page=NEXT, loaded=LOADED)


def test_the_carousel_before_a_next_click_is_a_real_reading(page: Page) -> None:
    """An empty "before" (carousel re-rendering, or not there) would let any later look prove a
    dead Next click: the snapshot waits for a real reading, or gives up."""
    whole = Fingerprint(css=":scope", scope=BANNERS, key="carousel")
    page.set_content("<p>no carousel yet</p>")
    with pytest.raises(WaitTimeoutError, match="carousel"):
        widgets_module._slide_before(page, whole)
    page.set_content(
        "<script>setTimeout(() => document.body.innerHTML ="
        " '<div id=banners><p>Free shipping</p></div>', 500)</script>"
    )
    assert widgets_module._slide_before(page, whole)
