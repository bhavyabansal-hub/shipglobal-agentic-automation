"""Root test configuration.

Framework fixtures (actors, run id, builders, DB models, safety guard) will be provided by a
pytest plugin in sgauto (Phase 1), so specs import nothing from conftest files directly.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from sgauto.core import close_database, close_sessions, read_yaml, run_id, track_test


def pytest_configure(config: pytest.Config) -> None:
    """Create the run id in the MAIN process, before pytest-xdist starts its workers, so they all
    share it (they inherit SG_RUN_ID). Moves into the sgauto pytest plugin later.

    Every panel in config/root.yaml is a marker (D-54: a new panel needs no code or pyproject
    change; --strict-markers would otherwise refuse `@pytest.mark.<panel>`)."""
    register_panel_markers(config, Path(__file__).resolve().parents[1])
    if not hasattr(config, "workerinput"):
        run_id()


def register_panel_markers(config: pytest.Config, root: Path) -> None:
    """One marker per panel of <root>/config/root.yaml (every environment)."""
    data = read_yaml(root / "config" / "root.yaml")  # never prints a line of it on a mistake
    for panel in sorted({p for environment in data["environments"].values() for p in environment["panels"]}):
        config.addinivalue_line("markers", f"{panel}: {panel} panel only (config/root.yaml)")


def pytest_sessionfinish(session: object, exitstatus: int) -> None:
    """Each pytest process (every xdist worker too) closes its browsers and DB connections when
    its session ends, pass or fail (owner's checklist 3). atexit stays only as a safety net."""
    try:
        close_sessions()
    finally:
        close_database()  # always, even when a crashed browser cannot be closed


@pytest.fixture(autouse=True)
def _sg_track_test(request: pytest.FixtureRequest) -> Iterator[None]:
    """Each test is one tracked test: its events, checkpoints and help-desk budget (H3)."""
    with track_test(request.node.nodeid):
        yield
