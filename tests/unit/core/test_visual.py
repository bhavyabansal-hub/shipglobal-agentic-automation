"""Visual compare in a REAL browser: baselines only on Linux, masks, threshold, diff images."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from playwright.sync_api import Browser, Page

from sgauto.core import ResultStatus, classify, compare_screenshot
from sgauto.core.config.loader import init_settings
from sgauto.core.errors import ConfigError
from sgauto.core.visual import compare as visual

CARD = """<style>body{margin:0;font:16px sans-serif} .card{width:300px;padding:20px;background:#eef}</style>
<div class=card><h1>Service 7</h1><p id=status>Live</p><p id=updated>17 Dec 2026 10:42:07</p></div>"""


@pytest.fixture
def page(shared_browser: Browser, repo_copy: Path, env_file: Callable[[str], Path]) -> Iterator[Page]:
    init_settings(env_file("SG_RUN_ID=test-run-visual\n"), root_dir=repo_copy)
    context = shared_browser.new_context(viewport={"width": 400, "height": 300})
    yield context.new_page()
    context.close()


@pytest.fixture
def linux(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(visual, "on_baseline_platform", lambda: True)  # as in the Docker image


def make_baseline(
    page: Page, name: str, monkeypatch: pytest.MonkeyPatch, **kw: object
) -> visual.VisualResult:
    """A run with SG_UPDATE_BASELINES on (Docker), then back to normal runs."""
    monkeypatch.setattr(visual, "updating_baselines", lambda: True)
    try:
        return compare_screenshot(page, name, **kw)  # type: ignore[arg-type]
    finally:
        monkeypatch.setattr(visual, "updating_baselines", lambda: False)


def test_baselines_are_made_in_docker_only(page: Page, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(visual, "on_baseline_platform", lambda: False)  # a Windows / macOS laptop
    page.set_content(CARD)
    with pytest.raises(ConfigError, match="Docker"):
        make_baseline(page, "demo.card", monkeypatch)


@pytest.mark.parametrize("on_linux", [True, False])
def test_a_missing_baseline_fails_and_is_never_made_by_itself(
    page: Page, monkeypatch: pytest.MonkeyPatch, on_linux: bool
) -> None:
    """Also in Docker (Linux): a CI run would otherwise make a new baseline each time and the
    test could never fail."""
    monkeypatch.setattr(visual, "on_baseline_platform", lambda: on_linux)
    page.set_content(CARD)
    with pytest.raises(ConfigError, match="no baseline yet") as missing:
        compare_screenshot(page, "demo.new")
    assert not visual.baseline_path("demo.new").exists()
    assert "demo.new-actual.png" in str(missing.value)  # the screenshot to look at
    # never an AssertionError: `assert result.ok` would turn it into "app wrong" / a known bug
    assert classify(missing.value)[0] is ResultStatus.BROKEN


def test_same_page_matches_and_a_change_fails_with_a_diff_image(
    page: Page, linux: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    page.set_content(CARD)
    created = make_baseline(page, "demo.card", monkeypatch)
    assert created.created and created.baseline.is_file()
    assert compare_screenshot(page, "demo.card").ok
    page.set_content(CARD.replace("Live", "Draft"))
    changed = compare_screenshot(page, "demo.card")
    assert not changed.ok and changed.changed_ratio > 0.001
    assert changed.diff is not None and changed.diff.is_file()
    assert changed.actual is not None and changed.actual.is_file()
    assert "pixels changed" in changed.summary


def test_masked_areas_are_ignored(page: Page, linux: None, monkeypatch: pytest.MonkeyPatch) -> None:
    page.set_content(CARD)
    make_baseline(page, "demo.masked", monkeypatch, mask=["#updated"])
    page.set_content(CARD.replace("10:42:07", "11:59:31"))  # only the clock changed
    assert compare_screenshot(page, "demo.masked", mask=["#updated"]).ok
    assert not compare_screenshot(page, "demo.masked").ok  # unmasked, the clock shows


def test_a_different_size_never_passes(page: Page, linux: None, monkeypatch: pytest.MonkeyPatch) -> None:
    page.set_content(CARD)
    make_baseline(page, "demo.size", monkeypatch)
    page.set_viewport_size({"width": 500, "height": 300})
    result = compare_screenshot(page, "demo.size")
    assert not result.ok and result.changed_ratio == 1.0


def test_names_and_limits_are_checked(page: Page) -> None:
    with pytest.raises(ConfigError, match="visual name"):
        compare_screenshot(page, "../escape")
    with pytest.raises(ConfigError, match="threshold"):
        compare_screenshot(page, "demo.card", threshold=2)


def test_baselines_are_rewritten_only_by_a_run_switch_never_by_test_code(
    page: Page, repo_copy: Path, env_file: Callable[[str], Path]
) -> None:
    """`update=True` left in a test would rewrite its baseline on every Linux CI run and pass
    forever: only the run-level SG_UPDATE_BASELINES switch (off by default) rewrites them."""
    with pytest.raises(TypeError):
        compare_screenshot(page, "demo.card", update=True)  # type: ignore[call-arg]
    assert not visual.updating_baselines()
    init_settings(env_file("SG_RUN_ID=test-run-visual\nSG_UPDATE_BASELINES=true\n"), root_dir=repo_copy)
    assert visual.updating_baselines()


def test_baselines_are_compared_in_docker_only(page: Page, monkeypatch: pytest.MonkeyPatch) -> None:
    """Linux (Docker) baselines against a Windows / macOS render differ in fonts: never "app wrong"."""
    monkeypatch.setattr(visual, "on_baseline_platform", lambda: True)
    page.set_content(CARD)
    make_baseline(page, "demo.card", monkeypatch)
    monkeypatch.setattr(visual, "on_baseline_platform", lambda: False)
    with pytest.raises(ConfigError, match="Docker") as refused:
        compare_screenshot(page, "demo.card")
    assert classify(refused.value)[0] is ResultStatus.BROKEN
