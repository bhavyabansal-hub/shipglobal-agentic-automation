"""UI test configuration (moves into the sgauto pytest plugin later, with tests/conftest.py)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from sgauto.core import stays_on_staging


@pytest.fixture(autouse=True)
def _sg_stays_on_staging() -> Iterator[None]:
    """A browser that left staging during a UI test is a safety stop (exit 3) at the test's end,
    even when nothing ran after the click that left (the next action would have stopped it)."""
    with stays_on_staging():
        yield
