"""Smart locators, checks, @step, skills, the help desk and verified actions, in a REAL browser on
small HTML pages (no staging needed). Timeouts are cut short so failure cases stay fast."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Browser, Page
from playwright.sync_api import Error as PlaywrightError

from sgauto.core import (
    BaseComponent,
    BasePage,
    Check,
    CheckResult,
    Effect,
    Fingerprint,
    Level,
    LocatorSpec,
    PageSignature,
    Resolution,
    ResolutionKind,
    Route,
    Scope,
    Trouble,
    TroubleKind,
    bus,
    count_is,
    enabled,
    has_text,
    has_value,
    hidden,
    name_fingerprints,
    on_page,
    poll_until,
    register_route,
    set_assist,
    set_fingerprint_sink,
    skills,
    step,
    toast_shown,
    track_test,
    url_matches,
    verified,
    visible,
)
from sgauto.core.actions import verified as verified_actions
from sgauto.core.assist import AssistContext, current_test
from sgauto.core.base import match_route
from sgauto.core.config.loader import init_settings, settings
from sgauto.core.errors import (
    ActionNotVerifiedError,
    AppBehaviourError,
    BlockedError,
    ConfigError,
    LocatorNotFoundError,
    NotUniqueError,
    PreconditionError,
    ResultNotMetError,
    SafetyViolationError,
    StepSkippedByHuman,
    WaitTimeoutError,
)
from sgauto.core.events import (
    HealRejected,
    LocatorFallback,
    StepFailed,
    StepHealed,
    StepPassed,
    StepStarted,
    TroubleRaised,
)
from sgauto.core.locators import ElementFingerprint, locate
from sgauto.core.observe import Observer
from sgauto.core.state import artifacts_dir, load_run


@pytest.fixture
def ui(
    repo_copy: Path, env_file: Callable[[str], Path], stage: Callable[..., Path], actors: Callable[..., Path]
) -> Path:
    root = repo_copy / "config" / "root.yaml"
    text = root.read_text(encoding="utf-8")
    for old, new in (
        ("action: 10000", "action: 1500"),
        ("navigation: 30000", "navigation: 2000"),
    ):
        text = text.replace(old, new)
    root.write_text(text, encoding="utf-8")
    stage(panels={"admin": "http://127.0.0.1:9/admin/", "vendor": "http://127.0.0.1:9/vendor/"})
    actors(admin=[("admin.person@example.com", "Sup3r-Secret-Pw")])
    init_settings(env_file("SG_RUN_ID=test-run-005\n"), root_dir=repo_copy)
    return repo_copy


@pytest.fixture
def page(shared_browser: Browser, ui: Path) -> Iterator[Page]:
    context = shared_browser.new_context()
    yield context.new_page()
    context.close()


@pytest.fixture
def events() -> list[Any]:
    seen: list[Any] = []
    bus().subscribe(seen.append)
    return seen


@pytest.fixture(autouse=True)
def _no_agent() -> Iterator[None]:
    yield
    set_assist(None)
    set_fingerprint_sink(None)


SAVE = Fingerprint(role=("button", "Save"), css="#save", key="admin.demo.form.SAVE")
NAME = Fingerprint(label="Name", placeholder="Your name", key="admin.demo.form.NAME")


def show(page: Page, html: str, path: str = "/admin/") -> None:
    """Serve `html` at http://127.0.0.1:9<path> without a server (request interception)."""
    page.route("**/*", lambda route: route.fulfill(body=html, content_type="text/html"))
    page.goto(f"http://127.0.0.1:9{path}")


def of(events: list[Any], kind: type) -> list[Any]:
    return [e for e in events if isinstance(e, kind)]


# --- fingerprints -------------------------------------------------------------------------------


def test_fingerprint_rules_are_checked_when_written() -> None:
    with pytest.raises(ConfigError):
        Fingerprint()
    with pytest.raises(ConfigError):
        Fingerprint(near_text=("Ready", "div > button"))  # a tag name only
    with pytest.raises(ConfigError):
        Scope()
    with pytest.raises(ConfigError):
        Fingerprint(css="#row-{id}").with_params(other=1)


def test_element_keys_come_from_the_locators_module() -> None:
    namespace = {
        "__name__": "sgauto.ui.pages.admin.services.service_details_locators",
        "GO_LIVE": Fingerprint(css="#go"),
        "helper": Fingerprint(css="#x"),
    }
    name_fingerprints(namespace)
    assert namespace["GO_LIVE"].key == "admin.services.service_details.GO_LIVE"
    assert namespace["helper"].key == ""  # only UPPER_CASE constants


# --- locating -----------------------------------------------------------------------------------


def test_each_strategy_finds_its_element(page: Page) -> None:
    page.set_content("""<label>Name <input id=n placeholder="Your name"></label>
      <input placeholder="Search here"><button>Save</button>
      <table><tr><td>ORD-1</td><td>Ready</td><td><button>Print</button></td></tr></table>
      <p class=note>hello</p>""")
    assert locate(page, Fingerprint(label="Name")).locator.get_attribute("id") == "n"
    assert locate(page, Fingerprint(role=("button", "Save"))).locator.inner_text() == "Save"
    assert locate(page, Fingerprint(placeholder="Search here")).spec.kind == "placeholder"
    assert locate(page, Fingerprint(near_text=("Ready", "button"))).locator.inner_text() == "Print"
    assert locate(page, Fingerprint(css="p.note")).locator.inner_text() == "hello"


def test_never_the_first_of_many_never_hidden_never_disabled(page: Page) -> None:
    page.set_content("""<button>Go</button><button>Go</button>
      <button style="display:none">Hidden</button><button disabled>Off</button>""")
    with pytest.raises(NotUniqueError, match="2 matches"):
        locate(page, Fingerprint(role=("button", "Go")), timeout_s=0.3)
    with pytest.raises(LocatorNotFoundError):
        locate(page, Fingerprint(role=("button", "Hidden")), timeout_s=0.3)
    with pytest.raises(LocatorNotFoundError, match="disabled"):
        locate(page, Fingerprint(role=("button", "Off")), timeout_s=0.3)
    assert locate(page, Fingerprint(role=("button", "Off")), enabled=False)  # fine for reading


def test_scope_and_placeholders_pick_the_right_row(page: Page) -> None:
    page.set_content("""<table>
      <tr><td>ORD-1</td><td><button>Print</button></td></tr>
      <tr><td>ORD-2</td><td><button onclick="this.textContent='Printed'">Print</button></td></tr></table>""")
    row = Scope(role="row", has_text="{order_id}")
    print_label = Fingerprint(scope=row, role=("button", "Print"))
    with pytest.raises(NotUniqueError):
        locate(page, Fingerprint(role=("button", "Print")), timeout_s=0.3)
    verified.click(page, print_label, order_id="ORD-2")
    assert page.locator("tr", has_text="ORD-2").locator("button").inner_text() == "Printed"


def test_an_element_that_appears_late_is_waited_for(page: Page) -> None:
    page.set_content(
        "<script>setTimeout(() => document.body.innerHTML = '<button>Save</button>', 400)</script>"
    )
    assert locate(page, SAVE).spec.kind == "role"


def test_fallback_is_drift_and_is_logged_once(page: Page, events: list[Any]) -> None:
    page.set_content("<button id=save>Store</button>")  # the button was renamed: role fails, css works
    found = locate(page, SAVE)
    locate(page, SAVE)
    assert found.fallback and found.spec.kind == "css"
    assert [e.element for e in of(events, LocatorFallback)] == ["admin.demo.form.SAVE"]
    drift = (artifacts_dir() / "locator_drift-main.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(drift) == 1 and json.loads(drift[0])["used"] == "css=#save"
    assert locate(page, SAVE).spec.kind == "css"  # cache: tried first now


def test_a_fallback_does_not_win_while_the_real_target_is_still_drawing(page: Page) -> None:
    page.set_content("""<button id=save>Other save</button>
      <script>setTimeout(() =>
        document.body.insertAdjacentHTML('beforeend', '<button>Save</button>'), 300)</script>""")
    assert locate(page, SAVE).spec.kind == "role"  # waited for the primary instead of the css guess


def test_found_elements_are_described_for_the_healer(page: Page) -> None:
    got: list[ElementFingerprint] = []
    set_fingerprint_sink(got.append)
    page.set_content("""<label>Name <input name=n></label>
      <table><tr><td>Owner Sup3r-Secret-Pw</td>
        <td><button title="Edit row">Edit</button></td></tr></table>""")
    locate(page, NAME)
    locate(page, NAME)  # once per element and page
    edit = Fingerprint(scope=Scope(role="row"), role=("button", "Edit"), key="admin.demo.form.EDIT")
    locate(page, edit)
    assert len(got) == 2
    name, button = got
    assert (name.key, name.role, name.tag, name.label) == ("admin.demo.form.NAME", "textbox", "input", "Name")
    assert (button.role, button.section, button.attributes["title"]) == ("button", "role=row", "Edit row")
    assert "Sup3r-Secret-Pw" not in button.near_text and "[secret]" in button.near_text
    lines = (artifacts_dir() / "fingerprints-main.jsonl").read_text(encoding="utf-8")
    assert "admin.demo.form.EDIT" in lines and "Sup3r-Secret-Pw" not in lines


def test_a_broken_fingerprint_sink_never_breaks_the_test(page: Page) -> None:
    def broken(_: ElementFingerprint) -> None:
        raise RuntimeError("memory down")

    set_fingerprint_sink(broken)
    page.set_content("<label>Name <input></label>")
    assert locate(page, NAME)


# --- checks -------------------------------------------------------------------------------------


def test_checks_say_what_they_saw(page: Page) -> None:
    page.set_content("""<p id=s>Status:  Draft</p><input id=i value=abc><li>a</li><li>b</li>
      <div role=alert>Saved  successfully</div>""")
    status, field, item = Fingerprint(css="#s"), Fingerprint(css="#i"), Fingerprint(role=("listitem", None))
    assert has_text(status, "Draft").evaluate(page).ok
    result = has_text(status, "Live").evaluate(page)
    assert (result.ok, result.observed) == (False, "Status: Draft")
    assert has_value(field, "abc").evaluate(page).ok
    assert count_is(item, 2).evaluate(page).ok
    assert hidden(Fingerprint(css="#nothing")).evaluate(page).ok
    assert toast_shown("Saved successfully").evaluate(page).ok
    both = has_text(status, "Draft") & ~visible(Fingerprint(css="#nothing"))
    assert both.evaluate(page).ok and "not" in both.describe()
    assert (has_text(status, "Live") | count_is(item, 2)).evaluate(page).ok
    assert url_matches("^about:").evaluate(page).ok


def test_a_check_never_passes_on_a_backup_locator_alone(page: Page) -> None:
    """A check is proof: the login page's <h1>Sign in</h1> must never pass as the dashboard title
    because the backup css (h1) matches. Only the backup matching = not sure (polled, then
    broken), never ok, and never "surely absent" for `~` either. The first strategy still passes."""
    title = Fingerprint(role=("heading", "Dashboard"), css="h1")
    page.set_content("<h1>Sign in</h1><p>Invalid password</p>")
    for check in (visible(title), has_text(title, "Sign in"), enabled(title), ~visible(title)):
        result = check.evaluate(page)
        assert (result.ok, result.unknown) == (False, True), check.describe()
        assert "backup" in result.observed or check.describe().startswith("not"), result.observed
    page.set_content("<h1>Dashboard</h1>")
    assert visible(title).evaluate(page).ok
    assert has_text(title, "Dashboard").evaluate(page).ok


def test_counting_checks_never_pass_on_a_backup_locator_alone(page: Page) -> None:
    """D-63 for counts too: 3 rows of ANOTHER table (backup css `tr`) never pass count_is(3), and
    another dialog behind (backup css) never proves "closed" or "still open"."""
    rows = Fingerprint(role=("row", "Order"), css="tr")
    page.set_content("<table><tr><td>a</td></tr><tr><td>b</td></tr><tr><td>c</td></tr></table>")
    for check in (count_is(rows, 3), hidden(rows)):
        result = check.evaluate(page)
        assert (result.ok, result.unknown) == (False, True), check.describe()
    page.set_content("<table><tr aria-label=Order><td>a</td></tr></table>")
    assert count_is(rows, 1).evaluate(page).ok


# --- routes ---------------------------------------------------------------------------------------


def test_routes_build_and_recognise_urls(ui: Path) -> None:
    details = register_route(Route("admin.demo.details", "admin", "demo", "/services/{service_id}"))
    listing = register_route(Route("admin.demo.list", "admin", "demo", "/services/new"))
    assert details.url(service_id="a b/1") == "/services/a%20b%2F1"
    assert details.matches("http://127.0.0.1:9/admin/services/42?tab=1")  # admin panel URL path /admin
    assert not details.matches("http://127.0.0.1:9/admin/services/42/edit")
    assert not details.matches("http://127.0.0.1:9/vendor/services/42")  # other panel
    assert match_route("http://127.0.0.1:9/admin/services/new").name == "admin.demo.list"  # type: ignore[union-attr]
    assert listing is not None
    with pytest.raises(ConfigError):
        details.url()
    with pytest.raises(ConfigError):
        PageSignature((SAVE,))
    with pytest.raises(ConfigError):
        register_route(Route("admin.demo.details", "admin", "demo", "/other"))


# --- @step ------------------------------------------------------------------------------------


class FakeActor:
    name = "admin"

    def __init__(self, page: Page):
        self.page = page


DEMO = Route("admin.demo.form", "admin", "demo", "/", ready=visible(SAVE))


class DemoPage(BasePage):
    route = DEMO

    @step(does="Save the name", result=lambda self, name: has_text(Fingerprint(css="#out"), f"saved {name}"))
    def save(self, name: str) -> None:
        self.fill(NAME, name)
        self.click(SAVE)

    @step(does="Save without effect", result=has_text(Fingerprint(css="#out"), "never"))
    def save_wrong(self) -> None:
        self.click(SAVE)


FORM = """<label>Name <input placeholder="Your name"></label><button id=save
  onclick="document.getElementById('out').textContent = 'saved ' + document.querySelector('input').value"
  >Save</button><p id=out></p>"""


def test_a_step_checks_its_page_runs_and_proves_its_result(page: Page, events: list[Any]) -> None:
    show(page, FORM)
    DemoPage(FakeActor(page)).save("Acme")  # type: ignore[arg-type]
    kinds = [type(e) for e in events if isinstance(e, (StepStarted, StepPassed))]
    assert kinds == [StepStarted, StepPassed]
    assert of(events, StepPassed)[0].step == "Save the name"
    checkpoints = load_run("test-run-005").checkpoints
    assert any(point.step == "Save the name" for point in checkpoints.values())


def test_a_step_whose_result_does_not_hold_fails_with_what_was_seen(page: Page, events: list[Any]) -> None:
    show(page, FORM)
    with pytest.raises(ResultNotMetError, match="observed: saved"):
        DemoPage(FakeActor(page)).save_wrong()  # type: ignore[arg-type]
    assert of(events, StepFailed)[0].error_code == "SG200"


def test_a_page_step_first_checks_it_is_on_its_page(page: Page) -> None:
    show(page, "<h1>Some other page</h1>", "/admin/orders")
    with pytest.raises(PreconditionError, match=r"on page admin\.demo\.form"):
        DemoPage(FakeActor(page)).save("x")  # type: ignore[arg-type]


def test_flows_need_an_effect_and_become_typed_skills() -> None:
    def make_flow(effect: Effect | None) -> type:
        body: dict[str, Any] = {
            "__module__": "sgauto.ui.flows.admin.demo_flow",
            "panel": "admin",
            "module": "demo",
            "actor": "admin",
        }

        def approve(self: Any, service_id: int, note: str = "") -> None: ...

        body["approve"] = step(does="Approve a service", result=visible(SAVE), effect=effect)(approve)
        return type("DemoFlow", (), body)

    with pytest.raises((ConfigError, RuntimeError)):
        make_flow(None)
    make_flow(Effect.CHANGES_DATA)
    skill = skills.get("admin.demo.approve")
    assert skill.effect is Effect.CHANGES_DATA and skill.actor == "admin"
    assert skill.inputs["properties"]["service_id"]["type"] == "integer"
    assert skill.inputs["required"] == ["service_id"]
    assert skill.check_inputs({"service_id": 7}) == {"service_id": 7, "note": ""}
    with pytest.raises(ConfigError):
        skill.check_inputs({"service_id": "7"})  # strict: no guessing
    with pytest.raises(ConfigError):
        skill.check_inputs({"service_id": 7, "drop_table": True})


# --- verified actions -------------------------------------------------------------------------


def test_actions_prove_their_effect(page: Page, tmp_path: Path) -> None:
    page.set_content("""<label>Name <input></label>
      <label>Upper <input oninput="this.value = this.value.toUpperCase()"></label>
      <label for=city>City</label><select id=city><option>Delhi</option><option>Mumbai</option></select>
      <label><input type=checkbox> Agree</label>
      <input type=file id=doc style="display:none">
      <button id=dead>Nothing</button>""")
    verified.fill(page, Fingerprint(label="Name"), "Acme")
    with pytest.raises(ActionNotVerifiedError) as caught:
        verified.fill(page, Fingerprint(label="Upper"), "secret-value")
    assert "secret-value" not in str(caught.value)  # values never in errors
    verified.fill(page, Fingerprint(label="Upper"), "abc", expect_value="ABC")
    verified.select(page, Fingerprint(label="City"), "Mumbai")
    verified.check(page, Fingerprint(label="Agree"))
    assert page.get_by_label("Agree").is_checked()
    doc = tmp_path / "pan.pdf"
    doc.write_bytes(b"%PDF-1.4")
    verified.upload(page, Fingerprint(css="#doc"), doc)  # hidden file inputs are fine
    with pytest.raises(ActionNotVerifiedError, match="effect not seen"):
        verified.click(page, Fingerprint(css="#dead"))  # the page did not react at all


def test_click_waits_for_its_expected_effect_and_for_loaders(page: Page) -> None:
    page.set_content("""<div id=spin aria-busy=true>loading</div>
      <button onclick="setTimeout(() => document.body.insertAdjacentHTML('beforeend',
        '<div role=status>Order created</div>'), 200)">Create</button>
      <script>setTimeout(() => spin.remove(), 300)</script>""")
    verified.click(page, Fingerprint(role=("button", "Create")), expect=toast_shown("Order created"))


def test_a_covered_button_is_blocked(page: Page) -> None:
    page.set_content("""<button>Pay</button>
      <div style="position:fixed;inset:0;background:#0003">Cookie banner</div>""")
    with pytest.raises(BlockedError, match="did not happen"):
        verified.click(page, Fingerprint(role=("button", "Pay")))


def test_components_look_inside_their_own_region(page: Page) -> None:
    page.set_content("""<form id=billing><label>Name <input></label></form>
      <form id=shipping><label>Name <input></label></form>""")
    form = BaseComponent(DemoPage(FakeActor(page)), Scope(css="#shipping"))  # type: ignore[arg-type]
    form.fill(Fingerprint(label="Name"), "Ship to")
    assert page.locator("#shipping input").input_value() == "Ship to"
    assert page.locator("#billing input").input_value() == ""


# --- the help desk (H3) -------------------------------------------------------------------------


class Agent:
    def __init__(self, *answers: Resolution | Callable[[Trouble, AssistContext], Resolution]):
        self.answers = list(answers)
        self.troubles: list[Trouble] = []

    def on_trouble(self, trouble: Trouble, ctx: AssistContext) -> Resolution:
        self.troubles.append(trouble)
        answer = self.answers.pop(0)
        return answer(trouble, ctx) if callable(answer) else answer


def test_without_an_agent_errors_are_plain(page: Page, events: list[Any]) -> None:
    page.set_content("<p>empty</p>")
    with pytest.raises(LocatorNotFoundError):
        verified.click(page, Fingerprint(role=("button", "Go")))
    assert not of(events, TroubleRaised)


def test_a_candidate_from_the_agent_is_checked_then_used(page: Page, events: list[Any]) -> None:
    page.set_content("<button onclick=\"this.textContent='done'\">Proceed</button>")
    agent = Agent(
        Resolution(ResolutionKind.USE_CANDIDATE, LocatorSpec("role", "button", "Proceed"), Level.L2)
    )
    set_assist(agent)
    verified.click(page, Fingerprint(role=("button", "Continue"), key="admin.demo.form.CONTINUE"))
    assert page.locator("button").inner_text() == "done"
    trouble = agent.troubles[0]
    assert trouble.kind is TroubleKind.LOCATOR_NOT_FOUND and trouble.element_key == "admin.demo.form.CONTINUE"
    assert trouble.evidence.screenshot is not None and trouble.evidence.screenshot.is_file()
    assert of(events, StepHealed)[0].element == "admin.demo.form.CONTINUE"
    assert len(current_test().heals) == 1


def test_a_wrong_candidate_is_rejected_and_the_original_error_stands(page: Page, events: list[Any]) -> None:
    page.set_content("<button>Proceed</button>")
    set_assist(Agent(Resolution(ResolutionKind.USE_CANDIDATE, LocatorSpec("css", "#nope"), Level.L2)))
    with pytest.raises(LocatorNotFoundError, match="Continue"):
        verified.click(page, Fingerprint(role=("button", "Continue")))
    assert of(events, HealRejected)


def test_the_agent_can_clear_a_popup_and_retry(page: Page) -> None:
    page.set_content("""<button onclick="this.textContent='paid'">Pay</button>
      <div id=banner style="position:fixed;inset:0;background:#0003">Cookie banner</div>""")

    def close_banner(trouble: Trouble, ctx: AssistContext) -> Resolution:
        assert trouble.kind is TroubleKind.BLOCKED
        ctx.page.evaluate("banner.remove()")  # type: ignore[union-attr]
        return Resolution(ResolutionKind.RECOVERED_RETRY, level=Level.L1)

    set_assist(Agent(close_banner))
    verified.click(page, Fingerprint(role=("button", "Pay")))
    assert page.locator("button").inner_text() == "paid"


def test_a_failing_result_is_never_healed(page: Page, events: list[Any]) -> None:
    show(page, FORM)
    set_assist(Agent(Resolution(ResolutionKind.RECOVERED_RETRY, level=Level.L2)))
    with pytest.raises(ResultNotMetError):
        DemoPage(FakeActor(page)).save_wrong()  # type: ignore[arg-type]
    assert of(events, HealRejected)[0].reason.startswith("answer recovered_retry not allowed")
    set_assist(Agent(Resolution(ResolutionKind.APP_BUG, level=Level.L2, note="status stays Draft")))
    with pytest.raises(AppBehaviourError, match="status stays Draft"):
        DemoPage(FakeActor(page)).save_wrong()  # type: ignore[arg-type]


def test_only_a_human_may_skip_a_step(page: Page) -> None:
    show(page, FORM)
    set_assist(Agent(Resolution(ResolutionKind.SKIP_STEP, level=Level.L2)))
    with pytest.raises(ResultNotMetError):
        DemoPage(FakeActor(page)).save_wrong()  # type: ignore[arg-type]
    set_assist(Agent(Resolution(ResolutionKind.SKIP_STEP, level=Level.L3, note="feature off today")))
    with pytest.raises(StepSkippedByHuman, match="feature off today"):
        DemoPage(FakeActor(page)).save_wrong()  # type: ignore[arg-type]


def test_an_agent_crash_leaves_the_original_error(page: Page) -> None:
    def crash(_: Trouble, __: AssistContext) -> Resolution:
        raise RuntimeError("model overloaded")

    page.set_content("<p>empty</p>")
    set_assist(Agent(crash))
    with pytest.raises(LocatorNotFoundError):
        verified.click(page, Fingerprint(role=("button", "Go")))


def test_evidence_that_cannot_be_saved_never_hides_the_original_error(page: Page) -> None:
    """Evidence is a help, never the result: a full disk or a blocked folder still ends with the
    real error (here: the button is not there)."""
    from sgauto.core.state import artifacts_dir  # noqa: PLC0415

    blocked = artifacts_dir() / "troubles"
    if blocked.is_dir():
        blocked.rmdir()
    blocked.write_text("a file where the evidence folder should be", encoding="utf-8")
    page.set_content("<p>empty</p>")
    agent = Agent(Resolution(ResolutionKind.GIVE_UP, level=Level.L1))
    set_assist(agent)
    try:
        with pytest.raises(LocatorNotFoundError):
            verified.click(page, Fingerprint(role=("button", "Go")))
    finally:
        blocked.unlink()
    assert len(agent.troubles) == 1 and agent.troubles[0].evidence.screenshot is None


@pytest.mark.parametrize("limit", [3, 2])
def test_the_agent_is_asked_at_most_troubles_per_test_times(
    limit: int, page: Page, ui: Path, env_file: Callable[[str], Path]
) -> None:
    """The limit is agent.yaml budgets.troubles_per_test (one place, D-61); over it the original
    error stands without asking. The next test starts from zero."""
    agent_yaml = ui / "config" / "agent.yaml"
    text = agent_yaml.read_text(encoding="utf-8")
    assert "troubles_per_test: 3" in text
    agent_yaml.write_text(
        text.replace("troubles_per_test: 3", f"troubles_per_test: {limit}"), encoding="utf-8"
    )
    init_settings(env_file("SG_RUN_ID=test-run-005\n"), root_dir=ui)
    page.set_content("<p>empty</p>")
    agent = Agent(*[Resolution(ResolutionKind.GIVE_UP, level=Level.L1)] * 10)
    set_assist(agent)
    for test in ("budget-test", "next-test"):
        with track_test(test):
            for _ in range(limit + 1):
                with pytest.raises(LocatorNotFoundError):
                    verified.click(page, Fingerprint(role=("button", "Go")))
    assert [t.test_id for t in agent.troubles] == ["budget-test"] * limit + ["next-test"] * limit


def test_on_page_uses_the_route_and_its_ready_check(page: Page) -> None:
    show(page, "<p>loading</p>")
    result = on_page(DEMO).evaluate(page)
    assert not result.ok and "not ready" in result.observed
    assert not result.unknown  # ready=visible(SAVE): "not there" is a clear answer for visible()
    show(page, FORM, "/admin/orders")
    elsewhere = on_page(DEMO).evaluate(page)
    assert not elsewhere.ok and not elsewhere.unknown  # another URL: surely not this page
    show(page, FORM)
    assert on_page(DEMO).evaluate(page).ok


# --- review fixes -------------------------------------------------------------------------------


def test_a_candidate_that_cannot_be_built_is_rejected(page: Page, events: list[Any]) -> None:
    page.set_content("<p>empty</p>")
    set_assist(
        Agent(Resolution(ResolutionKind.USE_CANDIDATE, LocatorSpec("near_text", "Ready", None), Level.L2))
    )
    with pytest.raises(LocatorNotFoundError):
        verified.click(page, Fingerprint(role=("button", "Go")))
    assert of(events, HealRejected)


def test_a_missing_placeholder_value_fails_at_once(page: Page) -> None:
    page.set_content("<table><tr><td>ORD-1</td><td><button>Print</button></td></tr></table>")
    row_print = Fingerprint(scope=Scope(role="row", has_text="{order_id}"), role=("button", "Print"))
    with pytest.raises(ConfigError, match="order_id"):
        verified.click(page, row_print)  # never searches for the text "{order_id}"


def test_hidden_and_not_visible_never_pass_on_a_guess(page: Page) -> None:
    page.set_content("<div class=dlg>Open</div><div class=dlg>Open</div>")
    dialog = Fingerprint(css=".dlg")
    in_two_rows = Fingerprint(scope=Scope(css="div"), css="span")
    assert not hidden(dialog).evaluate(page).ok  # surely visible: a clear "no"
    for check in (~visible(dialog), count_is(in_two_rows, 0)):  # cannot tell: never a "yes"
        result = check.evaluate(page)
        assert not result.ok and result.unknown, check.describe()


def test_the_dialog_count_is_not_fooled_by_a_full_event_buffer(shared_browser: Browser, ui: Path) -> None:
    context = shared_browser.new_context()
    try:
        watcher = Observer(context, "admin", keep=2, allowed_hosts=("127.0.0.1",))
        page = context.new_page()
        page.set_content("<p>x</p>")
        page.evaluate("alert('hi')")
        page.evaluate("console.error('a'); console.error('b'); console.error('c')")
        poll_until(lambda: watcher.count("console_error") == 3, timeout_s=5, message="console errors")
        assert watcher.count("dialog") == 1  # the buffer forgot it, the counter did not
        with pytest.raises(ValueError, match="dailog"):  # a typo fails, never a silent 0
            watcher.count("dailog")
    finally:
        context.close()


def test_a_page_that_changes_by_itself_cannot_prove_a_click(page: Page) -> None:
    page.set_content("""<p id=clock></p><button>Broken save</button>
      <script>setInterval(() => clock.textContent = Date.now(), 30)</script>""")
    with pytest.raises(ActionNotVerifiedError, match="changes by itself"):
        verified.click(page, Fingerprint(role=("button", "Broken save")))


def test_how_long_a_page_is_watched_for_changing_by_itself_comes_from_config(
    page: Page, ui: Path, env_file: Callable[[str], Path]
) -> None:
    """A clock that ticks every second must not prove a click that did nothing: the watch before
    the click is root.yaml timing_ms.noise_watch (a slow panel can be given a longer one)."""
    root = ui / "config" / "root.yaml"
    root.write_text(
        root.read_text(encoding="utf-8").replace("noise_watch: 150", "noise_watch: 1200"), encoding="utf-8"
    )
    init_settings(env_file("SG_RUN_ID=test-run-005\n"), root_dir=ui)
    assert settings().timing.noise_watch == 1200
    page.set_content("""<p id=clock></p><button>Broken save</button>
      <script>setInterval(() => clock.textContent = Date.now(), 1000)</script>""")
    with pytest.raises(ActionNotVerifiedError, match="changes by itself"):
        verified.click(page, Fingerprint(role=("button", "Broken save")))


def test_skills_accept_dates_and_enums_as_the_agent_sends_them() -> None:
    def ship(self: Any, order_id: int, ship_date: date, level: Level) -> None: ...

    body: dict[str, Any] = {
        "__module__": "sgauto.ui.flows.admin.ship_flow",
        "panel": "admin",
        "module": "ship",
        "actor": "admin",
    }
    body["ship"] = step(does="Ship", result=visible(SAVE), effect=Effect.CHANGES_DATA)(ship)
    type("ShipFlow", (), body)
    args = skills.get("admin.ship.ship").check_inputs(
        {"order_id": 7, "ship_date": "2026-12-17", "level": "L2"}
    )
    assert args == {"order_id": 7, "ship_date": date(2026, 12, 17), "level": Level.L2}


def test_any_error_inside_a_step_ends_the_step_in_the_report(page: Page, events: list[Any]) -> None:
    class Broken(BasePage):
        route = DEMO

        @step(does="Read the status", needs=None, result=visible(SAVE))
        def read(self) -> None:
            raise RuntimeError("bug in the page object")

    page.set_content(FORM)
    with pytest.raises(RuntimeError):
        Broken(FakeActor(page)).read()  # type: ignore[arg-type]
    assert of(events, StepFailed)[0].error_code == "RuntimeError"


def test_a_slow_effect_is_never_clicked_twice(page: Page) -> None:
    page.set_content("""<p id=out>no</p><p id=clicks>0</p>
      <button onclick="clicks.textContent = +clicks.textContent + 1;
        setTimeout(() => out.textContent = 'created', 2500)">Create shipment</button>""")

    def wait_then_retry(_: Trouble, ctx: AssistContext) -> Resolution:
        poll_until(
            lambda: ctx.page.locator("#out").inner_text() == "created", timeout_s=5, message="slow app"
        )  # type: ignore[union-attr]
        return Resolution(ResolutionKind.RECOVERED_RETRY, level=Level.L1)

    set_assist(Agent(wait_then_retry))
    verified.click(
        page,
        Fingerprint(role=("button", "Create shipment")),
        expect=has_text(Fingerprint(css="#out"), "created"),
    )
    assert page.locator("#clicks").inner_text() == "1"


def test_a_route_never_matches_the_other_panel_or_another_host(ui: Path) -> None:
    orders = Route("admin.demo.orders", "admin", "demo", "/orders")
    assert orders.matches("http://127.0.0.1:9/admin/orders")
    assert not orders.matches("http://localhost:9/admin/orders")  # same path, other host
    assert not Route("vendor.demo.orders", "vendor", "demo", "/orders").matches(
        "http://127.0.0.1:9/admin/orders"
    )


# --- review fixes, round 2 (core 0.5.2) ---------------------------------------------------------


@pytest.fixture
def watched(shared_browser: Browser, ui: Path) -> Iterator[Page]:
    """A page with an observer that allows only 127.0.0.1; every URL is served locally."""
    context = shared_browser.new_context()
    Observer(context, "admin", keep=50, allowed_hosts=("127.0.0.1",))
    page = context.new_page()
    page.route("**/*", lambda route: route.fulfill(body="<p>away</p>", content_type="text/html"))
    yield page
    context.close()


def test_an_agent_recovery_that_leaves_staging_stops_the_run(watched: Page) -> None:
    watched.set_content("""<button>Pay</button>
      <div style="position:fixed;inset:0;background:#0003">Cookie banner</div>""")

    def wander_off(_: Trouble, ctx: AssistContext) -> Resolution:
        ctx.page.goto("http://not-staging.example/")  # type: ignore[union-attr]
        return Resolution(ResolutionKind.RECOVERED_RETRY, level=Level.L2)

    set_assist(Agent(wander_off))
    with pytest.raises(SafetyViolationError, match="left staging"):  # never a healable error
        verified.click(watched, Fingerprint(role=("button", "Pay")))


def test_a_safety_stop_raised_by_the_agent_is_never_swallowed(page: Page) -> None:
    def unsafe(_: Trouble, __: AssistContext) -> Resolution:
        raise SafetyViolationError("agent tried a non-staging host")

    page.set_content("<p>empty</p>")
    set_assist(Agent(unsafe))
    with pytest.raises(SafetyViolationError, match="non-staging"):
        verified.click(page, Fingerprint(role=("button", "Go")))


def test_a_skill_page_step_must_say_its_effect() -> None:
    def make_page(effect: Effect | None) -> type:
        body: dict[str, Any] = {
            "__module__": "sgauto.ui.pages.admin.live_page",
            "panel": "admin",
            "module": "live",
            "actor": "admin",
        }

        def make_live(self: Any) -> None: ...

        body["make_live"] = step(does="Make live", result=visible(SAVE), effect=effect, skill=True)(make_live)
        return type("LivePage", (), body)

    with pytest.raises((ConfigError, RuntimeError), match="effect"):
        make_page(None)  # never assumed READ_ONLY
    make_page(Effect.CHANGES_DATA)
    assert skills.get("admin.live.make_live") not in skills.read_only()


def test_an_expected_effect_already_on_screen_cannot_prove_a_click(page: Page) -> None:
    page.set_content("""<div role=status>Saved</div><button id=dead>Save</button>
      <button id=live onclick="document.body.insertAdjacentHTML('beforeend', '<div role=status>Saved</div>')"
      >Save again</button>""")
    with pytest.raises(ActionNotVerifiedError):
        verified.click(page, Fingerprint(css="#dead"), expect=toast_shown("Saved"))  # old toast only
    verified.click(page, Fingerprint(css="#live"), expect=toast_shown("Saved"))  # a new one appears


def test_not_has_text_fails_when_the_element_is_missing(page: Page) -> None:
    badge = Fingerprint(css="#badge")
    page.set_content("<h1>Something went wrong</h1>")  # error page: no badge at all
    for check in (~has_text(badge, "Draft"), ~has_value(badge, "x")):
        result = check.evaluate(page)
        assert not result.ok and result.unknown, check.describe()
    assert (~visible(badge)).evaluate(page).ok  # "badge not visible" is still a clear yes
    page.set_content("<span id=badge>Live</span>")
    assert (~has_text(badge, "Draft")).evaluate(page).ok


def test_an_error_after_the_click_was_sent_never_clicks_twice(page: Page) -> None:
    page.set_content("<p id=out>no</p>")
    sent: list[int] = []

    def act(_: Any) -> Any:
        def do() -> None:
            sent.append(1)
            page.evaluate("out.textContent = 'created'")  # the click reached the app ...
            raise PlaywrightError("Timeout waiting for the navigation")  # ... then Playwright gave up

        return (lambda: page.locator("#out").inner_text() == "created"), do

    agent = Agent(Resolution(ResolutionKind.RECOVERED_RETRY, level=Level.L1))
    set_assist(agent)
    verified_actions._perform(page, Fingerprint(css="#out"), act, what="click")
    assert sent == [1] and not agent.troubles  # effect seen: no retry, nobody asked


def test_a_click_that_happened_is_never_retried_blindly(page: Page, events: list[Any]) -> None:
    page.set_content("<button>Submit</button>")  # the click lands, but nothing visible happens

    def tidy_then_retry(_: Trouble, ctx: AssistContext) -> Resolution:
        ctx.page.evaluate("document.body.append('agent was here')")  # type: ignore[union-attr]
        return Resolution(ResolutionKind.RECOVERED_RETRY, level=Level.L2)

    set_assist(Agent(tidy_then_retry))
    with pytest.raises(ActionNotVerifiedError):  # no expect=: a second click cannot be proven safe
        verified.click(page, Fingerprint(role=("button", "Submit")))
    assert "could act twice" in of(events, HealRejected)[0].reason


def test_a_route_on_an_unknown_panel_fails_loudly(ui: Path) -> None:
    """A typo in a route's panel would make on_page() never true and ~on_page() always pass."""
    typo = Route("admin.demo.typo", "admn", "demo", "/services")
    with pytest.raises(ConfigError, match="admn"):
        typo.matches("http://127.0.0.1/admin/services")


@pytest.mark.parametrize("blank", ["", "  "])
def test_a_blank_text_check_is_refused_it_would_match_anything(blank: str) -> None:
    """'' is in every text, toast and URL: such a check could never fail."""
    with pytest.raises(ConfigError, match="empty"):
        has_text(SAVE, blank)
    with pytest.raises(ConfigError, match="empty"):
        toast_shown(blank)
    with pytest.raises(ConfigError, match="empty"):
        url_matches(blank)


def test_an_empty_element_or_field_is_still_a_real_check() -> None:
    """Exact '' (element shows nothing) and value '' (field is empty) can fail: allowed."""
    assert has_text(SAVE, "", exact=True).describe()
    assert has_value(NAME, "").describe()


class _NavigatingPage:
    """A page whose toasts cannot be read right now (it is navigating)."""

    def locator(self, _selector: str) -> _NavigatingPage:
        return self

    def filter(self, **_kw: object) -> _NavigatingPage:
        return self

    def evaluate_all(self, *_a: object) -> list[str]:
        raise PlaywrightError("Execution context was destroyed")


def test_no_toast_is_never_a_guess_while_the_page_navigates() -> None:
    page: Any = _NavigatingPage()
    seen = toast_shown("Error").evaluate(page)
    assert not seen.ok and seen.unknown
    assert not (~toast_shown("Error")).evaluate(page).ok


class BadgeGonePage(DemoPage):
    @step(does="Save, proven on a badge that is gone", result=has_text(Fingerprint(css="#badge"), "saved"))
    def save_badge(self) -> None:
        self.click(SAVE)


def test_a_result_that_cannot_be_judged_is_a_broken_step_not_the_app(page: Page, events: list[Any]) -> None:
    """The result's element is missing (locator broken after a UI change): nobody looked at the
    app, so it is never 'result not met' (a failed test)."""
    show(page, FORM)
    with pytest.raises(ActionNotVerifiedError, match="could not be checked") as broke:
        BadgeGonePage(FakeActor(page)).save_badge()  # type: ignore[arg-type]
    assert not isinstance(broke.value, ResultNotMetError)
    assert of(events, StepFailed)[0].error_code == "SG103"


def test_a_route_typo_never_stops_failure_evidence(
    shared_browser: Browser, ui: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """observe() promises never to raise: a route with an unknown panel (a typo that match_route
    reports as ConfigError) must not replace the test's real error or blind the agent."""
    from sgauto.core.base import route as route_module  # noqa: PLC0415

    typo = Route("admin.demo.typo", "admn", "demo", "/typo")
    monkeypatch.setitem(route_module._routes, typo.name, typo)
    with pytest.raises(ConfigError, match="admn"):
        match_route("http://127.0.0.1/x")  # the typo is still reported where routes are used
    context = shared_browser.new_context()
    try:
        watcher = Observer(context, "admin", keep=5, allowed_hosts=("127.0.0.1",))
        page = context.new_page()
        page.set_content("<h1>Failed page</h1>")
        seen = watcher.observe(page)
        assert seen.route is None
        assert "Failed page" in seen.aria
    finally:
        context.close()


# an old "Saved" toast is still on screen; the save button only shows "clicked" (a DOM change)
STALE_TOAST = """<div role=status>Saved</div><button id=save
  onclick="document.getElementById('n').textContent = 'clicked'">Save</button><p id=n></p>"""
NEW_TOAST = """<div role=status>Saved</div><button id=save onclick="const t = document.createElement('div');
  t.setAttribute('role', 'alert'); t.textContent = 'Saved'; document.body.append(t)">Save</button>"""
REUSED_TOAST = """<div role=status id=s>Saving failed</div><button id=save
  onclick="document.getElementById('s').textContent = 'Saved'">Save</button>"""


class ToastPage(DemoPage):
    @step(does="Save and see the toast", result=toast_shown("Saved"), timeout_s=2)
    def save_toast(self) -> None:
        self.click(SAVE)


def test_an_old_toast_never_proves_a_new_step(page: Page) -> None:
    show(page, STALE_TOAST)
    with pytest.raises(ResultNotMetError):
        ToastPage(FakeActor(page)).save_toast()  # type: ignore[arg-type]


@pytest.mark.parametrize("html", [NEW_TOAST, REUSED_TOAST], ids=["new-toast", "reused-box-new-text"])
def test_a_new_toast_proves_the_step(page: Page, html: str) -> None:
    show(page, html)
    ToastPage(FakeActor(page)).save_toast()  # type: ignore[arg-type]


def test_an_old_toast_never_proves_a_click_even_when_the_page_changes(page: Page) -> None:
    """The click changed the page (any change counted), but the only 'Saved' is the old one."""
    show(page, STALE_TOAST)
    with pytest.raises(ActionNotVerifiedError):
        verified.click(page, SAVE, expect=toast_shown("Saved"))
    show(page, NEW_TOAST)
    verified.click(page, SAVE, expect=toast_shown("Saved"))


def test_a_toast_check_used_alone_sees_every_toast(page: Page) -> None:
    show(page, STALE_TOAST)
    assert toast_shown("Saved").evaluate(page).ok  # no "before" look: nothing is old


OLD_ERROR = """<div role=alert>Error: try again</div><button id=save
  onclick="document.getElementById('n').textContent = 'clicked'">Save</button><p id=n></p>"""


CLICKED = Fingerprint(css="#n")


class CombinedToastPage(DemoPage):
    @step(does="Save (and)", result=toast_shown("Saved") & visible(SAVE), timeout_s=2)
    def save_and(self) -> None:
        self.click(SAVE)

    @step(does="Save (or)", result=toast_shown("Saved") | toast_shown("Done"), timeout_s=2)
    def save_or(self) -> None:
        self.click(SAVE)

    @step(does="Save (no new error)", result=~toast_shown("Error") & has_text(CLICKED, "clicked"))
    def save_no_new_error(self) -> None:
        self.click(SAVE)


def test_combined_checks_also_ignore_old_toasts(page: Page) -> None:
    """before_action() reaches the toast inside &, | and ~."""
    for method in ("save_and", "save_or"):
        show(page, STALE_TOAST)
        with pytest.raises(ResultNotMetError):
            getattr(CombinedToastPage(FakeActor(page)), method)()  # type: ignore[arg-type]
    show(page, OLD_ERROR)  # only an error from BEFORE the save is on screen: no new error
    CombinedToastPage(FakeActor(page)).save_no_new_error()  # type: ignore[arg-type]


# a toast container whose old "Saved" toast stays while the click adds an error toast to it
CONTAINER = """<div class="Toastify__toast-container">
  <div class="Toastify__toast" role=alert>Saved</div></div>
<button id=save onclick="const t = document.createElement('div'); t.className = 'Toastify__toast';
  t.setAttribute('role', 'alert'); t.textContent = 'Error: X';
  document.querySelector('.Toastify__toast-container').append(t)">Save</button>"""
# the old toast's own text ticks (a countdown): still the old "Saved"
COUNTDOWN = """<div role=status id=s>Saved (3s)</div><button id=save
  onclick="document.getElementById('s').textContent = 'Saved (2s)'">Save</button>"""
# an old error in the container, the click adds a real "Saved"
CONTAINER_NEW = CONTAINER.replace(">Saved</div></div>", ">Error: X</div></div>").replace(
    "t.textContent = 'Error: X'", "t.textContent = 'Saved'"
)


@pytest.mark.parametrize("html", [CONTAINER, COUNTDOWN], ids=["container", "countdown"])
def test_an_old_toast_inside_a_changing_box_never_proves_anything(page: Page, html: str) -> None:
    show(page, html)
    with pytest.raises(ResultNotMetError):
        ToastPage(FakeActor(page)).save_toast()  # type: ignore[arg-type]
    show(page, html)
    with pytest.raises(ActionNotVerifiedError):
        verified.click(page, SAVE, expect=toast_shown("Saved"))


def test_a_new_toast_in_an_old_container_proves_the_step(page: Page) -> None:
    show(page, CONTAINER_NEW)
    ToastPage(FakeActor(page)).save_toast()  # type: ignore[arg-type]


# the click re-mounts the layout: the SAME old "Saved" toast is drawn again as a new node
REMOUNT = """<div id=layout><div role=status>Saved</div></div><button id=save
  onclick="layout.innerHTML = '<div role=status>Saved</div>'">Save</button>"""


def test_an_old_toast_drawn_again_is_still_old(page: Page) -> None:
    """Old "Saved" gone, a "Saved" node drawn: a re-mount or a new toast replacing the old one
    (one-at-a-time toast libraries) look alike. Never a pass, never a sure app bug: broken."""
    show(page, REMOUNT)
    with pytest.raises(ActionNotVerifiedError):
        ToastPage(FakeActor(page)).save_toast()  # type: ignore[arg-type]
    show(page, REMOUNT)
    with pytest.raises(ActionNotVerifiedError):
        verified.click(page, SAVE, expect=toast_shown("Saved"))


def test_captured_fingerprints_never_carry_a_secret_in_section_or_key(page: Page) -> None:
    """find_row returns a row scope with the row's text (an account name, say): it reaches the
    fingerprints file through `section` and the element key."""
    got: list[ElementFingerprint] = []
    set_fingerprint_sink(got.append)
    page.set_content("""<table><tr><td>Owner Sup3r-Secret-Pw</td>
        <td><button>Edit</button></td></tr></table>""")
    edit = Fingerprint(
        scope=Scope(role="row", has_text="Sup3r-Secret-Pw"),
        role=("button", "Edit"),
        key="admin.demo.list.EDIT[Sup3r-Secret-Pw]",
    )
    locate(page, edit)
    assert got and "Sup3r-Secret-Pw" not in json.dumps(got[0].__dict__)
    lines = (artifacts_dir() / "fingerprints-main.jsonl").read_text(encoding="utf-8")
    assert "Sup3r-Secret-Pw" not in lines


class NavActor:
    """An actor whose navigation lands on `lands_on` (a redirect, say), whatever was asked."""

    def __init__(self, page: Page, name: str = "admin", lands_on: str | None = None):
        self.page, self.name, self.lands_on = page, name, lands_on

    def goto(self, path: str, *, ready: Callable[[Page], bool] | None = None) -> None:
        self.page.goto(f"http://127.0.0.1:9/admin{self.lands_on or path}")
        if ready is not None:
            poll_until(lambda: ready(self.page), timeout_s=2, message="ready")


class VendorOrders(BasePage):
    route = Route("vendor.demo.orders", "vendor", "demo", "/orders")  # no ready check


class TypoPanel(BasePage):
    route = Route("admin.demo.typo_panel", "admn", "demo", "/typo")


class AdminOrders(BasePage):
    route = Route("admin.demo.orders", "admin", "demo", "/orders")  # no ready check


def test_a_page_opens_only_on_its_own_panel_and_proves_where_it_landed(page: Page) -> None:
    page.route("**/*", lambda r: r.fulfill(body="<h1>page</h1>", content_type="text/html"))
    with pytest.raises(ConfigError, match="panel"):
        VendorOrders(NavActor(page)).open()  # type: ignore[arg-type]  # admin actor, vendor page
    with pytest.raises(ConfigError, match="admn"):
        TypoPanel(NavActor(page)).open()  # type: ignore[arg-type]
    with pytest.raises(WaitTimeoutError):  # landed on /login: not this page, even without ready=
        AdminOrders(NavActor(page, lands_on="/login")).open()  # type: ignore[arg-type]
    AdminOrders(NavActor(page)).open()  # type: ignore[arg-type]


def test_an_unrecorded_before_look_stops_before_the_action(page: Page) -> None:
    """The look before the action failed (page navigating the whole time): old toasts could
    never be told from new ones, so the action is not done at all (never "every toast is new",
    never a click whose effect cannot be proven)."""
    check = toast_shown("Saved")
    with pytest.raises(WaitTimeoutError, match="toasts"):
        check.before_action(_NavigatingPage())  # type: ignore[arg-type]
    show(page, STALE_TOAST)
    assert not check.evaluate(page).ok  # and never every toast afterwards


class _NoBefore(Check):
    def before_action(self, page: Page) -> None:
        raise WaitTimeoutError("toasts before the action could not be read")

    def evaluate(self, page: Page) -> CheckResult:
        return CheckResult(True, "", "")

    def describe(self) -> str:
        return "saved"


def test_a_click_whose_before_look_failed_is_never_sent(page: Page) -> None:
    show(page, COUNTED_REMOUNT)
    with pytest.raises(WaitTimeoutError):
        verified.click(page, SAVE, expect=_NoBefore())
    assert page.evaluate("window.clicks || 0") == 0


class _Phased(Check):
    """A sure 'no' (Draft) until `sure_s`, then unsure (page changing) until `unsure_s` (None:
    for ever), then a sure 'no' again. Seconds count from the first look."""

    def __init__(self, sure_s: float, unsure_s: float | None) -> None:
        self.sure_s, self.unsure_s, self.start = sure_s, unsure_s, 0.0

    def evaluate(self, page: Page) -> CheckResult:
        now = time.monotonic()
        self.start = self.start or now
        age = now - self.start
        if age < self.sure_s or (self.unsure_s is not None and age >= self.unsure_s):
            return CheckResult(False, "status Draft", "status Live")
        return CheckResult(False, "page changing", "status Live", unknown=True)

    def describe(self) -> str:
        return "status is Live"


def _make_live(page: Page, result: Check) -> None:
    class Late(DemoPage):
        @step(does="Make live", result=result, timeout_s=1.5)
        def make_live(self) -> None:
            self.click(SAVE)

    show(page, FORM)
    Late(FakeActor(page)).make_live()  # type: ignore[arg-type]


def test_a_sure_failure_is_not_turned_broken_by_a_short_re_render_at_the_deadline(page: Page) -> None:
    with pytest.raises(ResultNotMetError, match="Draft"):
        _make_live(page, _Phased(sure_s=0.6, unsure_s=2.0))  # unsure across the deadline, then sure


def test_an_early_answer_never_judges_a_page_that_kept_changing(page: Page) -> None:
    """'Draft' seen before the save finished, then the page never settled: never judged."""
    with pytest.raises(ActionNotVerifiedError):
        _make_live(page, _Phased(sure_s=0.3, unsure_s=None))


def test_a_panel_url_with_its_default_port_matches_the_browser_url(
    repo_copy: Path, env_file: Callable[[str], Path], stage: Callable[..., Path]
) -> None:
    stage(
        domain="stg.example.com",
        apis={"admin": "", "vendor": ""},  # the real staging APIs are not under this test domain
        panels={
            "admin": "https://admin.stg.example.com:443/admin",
            "vendor": "http://vendor.stg.example.com:80/",
        },
    )
    init_settings(env_file(""), root_dir=repo_copy)
    admin = Route("admin.demo.port_orders", "admin", "demo", "/orders")
    vendor = Route("vendor.demo.port_orders", "vendor", "demo", "/orders")
    assert admin.matches("https://admin.stg.example.com/admin/orders")
    assert vendor.matches("http://vendor.stg.example.com/orders")
    assert not admin.matches("https://admin.stg.example.com:8443/admin/orders")  # another port
    # http in root.yaml, the server moves to https (HSTS / 301): still the same page
    assert vendor.matches("https://vendor.stg.example.com/orders")
    assert not vendor.matches("https://vendor.stg.example.com:8080/orders")


def test_an_agent_candidate_keeps_a_literal_text_literal() -> None:
    """A tab named 'Notes {internal}': the healed fingerprint must not read {internal} as a slot."""
    fp = Fingerprint(role=("tab", "Notes {internal}"), literal=True, key="admin.demo.TAB")
    healed = fp.only(LocatorSpec("role", "tab", "Notes {internal}"))
    assert healed.literal and not healed.unfilled()


HEADING = Fingerprint(css="h1", key="admin.demo.HEADING")
READY_TEXT = Route("admin.demo.ready_text", "admin", "demo", "/", ready=has_text(HEADING, "Orders"))


def test_on_page_keeps_the_ready_checks_own_certainty(page: Page) -> None:
    """The right URL: a ready element that cannot be judged (missing for a text check) is
    unknown (broken), a sure mismatch (an error heading) is a sure "no" (the app is wrong)."""
    show(page, "<p>no heading at all</p>")
    missing = on_page(READY_TEXT).evaluate(page)
    assert not missing.ok and missing.unknown
    show(page, "<h1>Something went wrong</h1>")
    wrong = on_page(READY_TEXT).evaluate(page)
    assert not wrong.ok and not wrong.unknown
    show(page, "<h1>Orders</h1>")
    assert on_page(READY_TEXT).evaluate(page).ok


def test_the_shared_locator_cache_never_writes_a_secret(page: Page) -> None:
    """A css fallback filled with a test account wins: the cache file must not hold the account."""
    from sgauto.core.observe import add_secret  # noqa: PLC0415

    account = "vendor.cache@acme-test.com"
    assert add_secret(account)
    link = Fingerprint(
        role=("link", "{email}"), css="a[href*='{email}']", key="admin.demo.users.ROW_LINK"
    ).with_params(email=account)
    page.set_content(f"<a href='/users/{account}'>Open</a>")  # role name differs: css wins
    assert locate(page, link).spec.kind == "css"
    cache = artifacts_dir() / "locator_cache.jsonl"
    assert not cache.exists() or account not in cache.read_text(encoding="utf-8")
    assert locate(page, link).spec.kind == "css"  # still remembered in memory for this worker


COUNTED_REMOUNT = """<div id=layout><div role=status>Saved</div></div><button id=save
  onclick="window.clicks = (window.clicks || 0) + 1; layout.innerHTML = '<div role=status>Saved</div>'"
  >Save</button>"""


def test_a_click_that_cannot_be_judged_is_never_sent_twice(page: Page) -> None:
    """The old "Saved" was replaced by a "Saved" (re-mount or a real new toast: cannot tell).
    The click DID happen: an agent's retry must not save a second time."""
    show(page, COUNTED_REMOUNT)
    set_assist(Agent(Resolution(ResolutionKind.RECOVERED_RETRY, level=Level.L2)))
    with pytest.raises(ActionNotVerifiedError):
        verified.click(page, SAVE, expect=toast_shown("Saved"))
    assert page.evaluate("window.clicks") == 1


def test_a_result_that_cannot_be_checked_is_never_called_an_app_bug(page: Page) -> None:
    agent = Agent(Resolution(ResolutionKind.APP_BUG, level=Level.L2))
    set_assist(agent)
    with pytest.raises(ActionNotVerifiedError):
        _make_live(page, _Phased(sure_s=0.0, unsure_s=None))
    assert agent.troubles == []  # not even asked: APP_BUG is no answer to "could not check"


def test_a_shared_toast_check_forgets_each_action_once_it_is_judged(page: Page) -> None:
    """SAVED = toast_shown(...) at module level serves many steps: one action's memory (old
    toasts, a failed look) must not change what a later `needs=SAVED` sees."""
    shared = toast_shown("Saved")
    show(page, STALE_TOAST)
    with pytest.raises(ActionNotVerifiedError):
        verified.click(page, SAVE, expect=shared)  # the old toast proves nothing for the click
    assert shared.evaluate(page).ok  # later, as a plain "is a Saved toast on screen?": yes
    with pytest.raises(WaitTimeoutError):
        shared.before_action(_NavigatingPage())  # type: ignore[arg-type]
    shared.after_action(page)
    assert shared.evaluate(page).ok


class _Recording(Check):
    def __init__(self) -> None:
        self.calls: list[str] = []

    def before_action(self, page: Page) -> None:
        self.calls.append("before")
        raise WaitTimeoutError("page never settled")

    def after_action(self, page: Page) -> None:
        self.calls.append("after")

    def evaluate(self, page: Page) -> CheckResult:
        return CheckResult(True, "", "")

    def describe(self) -> str:
        return "recorded"


def test_every_step_and_click_ends_its_checks_action_even_when_it_fails(page: Page) -> None:
    for run in ("step", "click"):
        check = _Recording()
        with pytest.raises(WaitTimeoutError):
            if run == "step":
                _make_live(page, check)
            else:
                verified.click(page, SAVE, expect=check)
        assert check.calls == ["before", "after"], run
    combined = _Recording()
    (~combined & visible(SAVE)).after_action(page)
    assert combined.calls == ["after"]  # &, | and ~ pass it on


def test_a_shared_toast_check_used_inside_its_own_step_keeps_the_outer_memory(page: Page) -> None:
    """result=SAVED on a step that also clicks with expect=SAVED: the inner click ending must not
    wipe the step's own "before" (or the old toast would prove the step)."""
    shared = toast_shown("Saved")
    show(page, STALE_TOAST)
    shared.before_action(page)  # the step starts: the old "Saved" is remembered as old
    shared.before_action(page)  # an inner click with expect=SAVED
    shared.after_action(page)  # the inner click is judged
    assert not shared.evaluate(page).ok  # for the step, the old toast is still old
    shared.after_action(page)  # the step is judged
    assert shared.evaluate(page).ok  # a plain look afterwards: a Saved toast is on screen


def test_a_click_retried_by_the_agent_ends_every_look_it_started(page: Page) -> None:
    shared = toast_shown("Saved")
    show(page, FORM)  # Save shows no toast at all: a sure "no", so the agent may retry once
    set_assist(Agent(Resolution(ResolutionKind.RECOVERED_RETRY, level=Level.L2)))
    with pytest.raises(ActionNotVerifiedError):
        verified.click(page, SAVE, expect=shared)
    assert not shared.stack  # type: ignore[attr-defined]  # nothing left to confuse a later step
