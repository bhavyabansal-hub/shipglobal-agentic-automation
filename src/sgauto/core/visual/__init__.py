"""Screenshot comparison for tests with the visual marker: masks for dynamic areas, pixel diff
with a threshold (Pillow). Baselines (`test_data/baselines/<browser>/`) are created only in
Docker (Linux), D-40.
"""

from sgauto.core.visual.compare import VisualResult, baseline_path, compare_screenshot, on_baseline_platform

__all__ = ["VisualResult", "baseline_path", "compare_screenshot", "on_baseline_platform"]
