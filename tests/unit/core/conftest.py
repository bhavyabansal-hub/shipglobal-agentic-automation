"""Isolation for core unit tests: no real .env, no leftover settings, a private copy of config/."""

from __future__ import annotations

import shutil
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from playwright.sync_api import Browser, Error, sync_playwright

from sgauto.core.config import env
from sgauto.core.config.loader import reset_settings
from sgauto.core.events import reset_bus
from sgauto.core.locators import reset_locator_memory
from sgauto.core.state import reset_run_state

REPO = Path(__file__).resolve().parents[3]
ENV_KEYS = (
    "SG_ROOT",
    "SG_ENV",
    "ALLOWED_HOSTS",
    "ADMIN_URL",
    "VENDOR_URL",
    "BROWSER",
    "HEADLESS",
    "DB_HOST",
    "DB_PORT",
    "DB_NAME",
    "DB_USER",
    "DB_PASSWORD",
    "DB_SSL",
    "DB_SSL_CA",
    "SG_RUN_ID",
    "PYTEST_XDIST_WORKER",
)


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    reset_settings()
    reset_run_state()
    reset_bus()
    reset_locator_memory()
    yield
    reset_settings()
    reset_run_state()
    reset_bus()
    env.reset()


@pytest.fixture
def repo_copy(tmp_path: Path) -> Path:
    """A throwaway repo root with a copy of the real config/ (safe to edit)."""
    shutil.copytree(REPO / "config", tmp_path / "config")
    return tmp_path


@pytest.fixture
def env_file(tmp_path: Path) -> Callable[[str], Path]:
    def make(content: str) -> Path:
        path = tmp_path / "test.env"
        path.write_text(content, encoding="utf-8")
        return path

    return make


@pytest.fixture(scope="session")
def shared_browser() -> Iterator[Browser]:
    """One real browser for all browser tests (starting Chrome per test is slow)."""
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="chrome", headless=True)
        except Error:
            browser = pw.chromium.launch(headless=True)
        yield browser
        browser.close()
