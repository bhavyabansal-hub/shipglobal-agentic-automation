"""Root test configuration.

Framework fixtures (actors, run id, builders, DB models, safety guard) will be provided by a
pytest plugin in sgauto (Phase 1), so specs import nothing from conftest files directly.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from sgauto.core import run_id, track_test


def pytest_configure(config: pytest.Config) -> None:
    """Create the run id in the MAIN process, before pytest-xdist starts its workers, so they all
    share it (they inherit SG_RUN_ID). Moves into the sgauto pytest plugin later."""
    if not hasattr(config, "workerinput"):
        run_id()


@pytest.fixture(autouse=True)
def _sg_track_test(request: pytest.FixtureRequest) -> Iterator[None]:
    """Each test is one tracked test: its events, checkpoints and help-desk budget (H3)."""
    with track_test(request.node.nodeid):
        yield
