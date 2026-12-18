"""Screenshot comparison with approved baselines (D-40).

    result = compare_screenshot(page, "admin.services.details", mask=["[data-testid=updated-at]"])
    assert result.ok, result.summary

- Baselines: `test_data/baselines/<browser>/<name>.png`, created / updated **only on Linux**
  (Docker), because fonts render differently on Windows and macOS.
- Dynamic areas (dates, counters) are masked by CSS selectors; animations and the caret are off.
- A pixel counts as changed when any colour channel differs by more than `pixel_tolerance`
  (0-255); the page passes when at most `threshold` of its pixels changed (0.001 = 0.1 %).
- On a difference, the actual screenshot and a diff image (changes in red) are saved in
  `artifacts/<run>/visual/` for the report.
"""

from __future__ import annotations

import io
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops
from playwright.sync_api import Page

from sgauto.core.config.loader import settings
from sgauto.core.errors import ConfigError
from sgauto.core.state import artifacts_dir

_NAME = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
_MASK_COLOUR = "#FF00FF"
_MAX_CHANNEL = 255  # an 8-bit colour channel
_FADE = 0.7  # how much the diff image fades the unchanged picture


@dataclass(frozen=True)
class VisualResult:
    name: str
    ok: bool
    changed_ratio: float  # 0.0 = identical, 1.0 = every pixel (or a different size)
    baseline: Path
    actual: Path | None = None  # saved only when different
    diff: Path | None = None  # changed pixels in red over a faded actual
    created: bool = False  # the baseline was just written (SG_UPDATE_BASELINES run, Linux)

    @property
    def summary(self) -> str:
        if self.created:
            return f"{self.name}: baseline created ({self.baseline})"
        if self.ok:
            return f"{self.name}: matches the baseline ({self.changed_ratio:.4%} changed)"
        return f"{self.name}: {self.changed_ratio:.4%} of pixels changed; see {self.diff or self.actual}"


def baseline_path(name: str) -> Path:
    s = settings()
    return s.root_dir / "test_data" / "baselines" / s.browser.value / f"{name}.png"


def updating_baselines() -> bool:
    """This run rewrites baselines (SG_UPDATE_BASELINES=true, set for one run by a person, never
    in test code: an `update=True` left in a test would pass forever on every Linux CI run)."""
    return settings().update_baselines


def on_baseline_platform() -> bool:
    """Only Linux (the Docker image) makes and compares baselines (D-40): fonts render
    differently on Windows / macOS, so a laptop compare would report changes that are not."""
    return sys.platform.startswith("linux")


def compare_screenshot(
    page: Page,
    name: str,
    *,
    mask: Sequence[str] = (),
    threshold: float = 0.001,
    pixel_tolerance: int = 24,
    full_page: bool = False,
) -> VisualResult:
    """Compare the page with its baseline. In a run with SG_UPDATE_BASELINES=true (Docker / Linux
    only) it writes the baseline instead.

    A missing baseline is never made by itself (a CI run would make a new one every time and the
    test could never fail): ConfigError (the test is broken, never "app wrong" or a green known
    bug: nothing was compared), with this run's screenshot saved, until someone makes it with
    SG_UPDATE_BASELINES=true in Docker and commits it."""
    if not _NAME.fullmatch(name):
        raise ConfigError(f"visual name '{name}' must be lower-case letters, digits, '.', '_' or '-'")
    if not 0 <= threshold < 1 or not 0 <= pixel_tolerance <= _MAX_CHANNEL:
        raise ConfigError("threshold must be in [0, 1) and pixel_tolerance in [0, 255]")
    baseline = baseline_path(name)
    if updating_baselines():
        if not on_baseline_platform():
            raise ConfigError(f"{name}: baselines are made in Docker (Linux) only (D-40): {baseline}")
        baseline.parent.mkdir(parents=True, exist_ok=True)
        baseline.write_bytes(_shot(page, mask, full_page))
        return VisualResult(name, ok=True, changed_ratio=0.0, baseline=baseline, created=True)
    if not baseline.is_file():
        folder = artifacts_dir() / "visual"
        folder.mkdir(exist_ok=True)
        actual_path = folder / f"{name}-actual.png"
        actual_path.write_bytes(_shot(page, mask, full_page))
        raise ConfigError(
            f"{name}: no baseline yet ({baseline}); make it in a Docker run with SG_UPDATE_BASELINES=true"
            f" and commit it (this run's screenshot: {actual_path})"
        )

    if not on_baseline_platform():
        raise ConfigError(
            f"{name}: visual checks run in Docker (Linux) only (D-40): baselines are Linux renders"
        )
    actual_png = _shot(page, mask, full_page)
    with Image.open(baseline) as raw_base, Image.open(io.BytesIO(actual_png)) as raw_actual:
        base, actual = raw_base.convert("RGB"), raw_actual.convert("RGB")
        ratio, changed = _difference(base, actual, pixel_tolerance)
        if ratio <= threshold:
            return VisualResult(name, ok=True, changed_ratio=ratio, baseline=baseline)
        folder = artifacts_dir() / "visual"
        folder.mkdir(exist_ok=True)
        actual_path, diff_path = folder / f"{name}-actual.png", folder / f"{name}-diff.png"
        actual_path.write_bytes(actual_png)
        if changed is not None:
            _diff_image(actual, changed).save(diff_path)
    return VisualResult(
        name,
        ok=False,
        changed_ratio=ratio,
        baseline=baseline,
        actual=actual_path,
        diff=diff_path if changed is not None else None,
    )


def _shot(page: Page, mask: Sequence[str], full_page: bool) -> bytes:
    return page.screenshot(
        full_page=full_page,
        mask=[page.locator(css) for css in mask],
        mask_color=_MASK_COLOUR,
        animations="disabled",
        caret="hide",
    )


def _difference(base: Image.Image, actual: Image.Image, tolerance: int) -> tuple[float, Image.Image | None]:
    """(share of changed pixels, black/white change mask). A size change counts as everything."""
    if base.size != actual.size:
        return 1.0, None
    per_channel = ImageChops.difference(base, actual).split()
    worst = per_channel[0]
    for channel in per_channel[1:]:
        worst = ImageChops.lighter(worst, channel)
    changed = worst.point(lambda v: _MAX_CHANNEL if v > tolerance else 0)
    total = base.size[0] * base.size[1]
    return changed.histogram()[_MAX_CHANNEL] / total, changed


def _diff_image(actual: Image.Image, changed: Image.Image) -> Image.Image:
    faded = Image.blend(actual, Image.new("RGB", actual.size, "white"), _FADE)
    red = Image.new("RGB", actual.size, "red")
    return Image.composite(red, faded, changed)
