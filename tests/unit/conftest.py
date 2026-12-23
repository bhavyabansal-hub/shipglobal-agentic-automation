"""Isolation for all unit tests (core, orchestrator, cli): no real .env, no leftover settings,
a private copy of config/."""

from __future__ import annotations

import shutil
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
import yaml
from playwright.sync_api import Browser, Error, sync_playwright

from sgauto.core.config import env
from sgauto.core.config.loader import read_yaml, reset_settings
from sgauto.core.events import reset_bus
from sgauto.core.locators import reset_locator_memory
from sgauto.core.state import reset_run_state

REPO = Path(__file__).resolve().parents[2]
ENV_KEYS = (
    "SG_ROOT",
    "SG_ENV",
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
    "ADMIN_PASSWORD",
    "VENDOR_USERS",
    "BROWSER_MODE",
    "CDP_URL",
    "SG_SHARD",
    "ANTHROPIC_API_KEY",
    "AGENT_MEMORY_DSN",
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


def _no_login() -> list[dict[str, str]]:
    return [{"email": "", "password": ""}]


def unit_actors() -> dict[str, dict[str, object]]:
    """The unit tests' OWN actors (one of each kind: a single account, a maker / checker pair, a
    pool, a third panel), never the owner's: renaming an actor in root.yaml must not break the
    framework's tests."""
    return {
        "admin": {"panel": "admin", "role": "superuser", "accounts": _no_login()},
        "approver": {
            "panel": "admin",
            "role": "manager",
            "must_differ_from": "admin",
            "accounts": _no_login(),
        },
        "vendor": {"panel": "vendor", "lease": True, "accounts": _no_login()},
        "franchise": {"panel": "franchise", "accounts": _no_login()},
    }


def blank_root(data: dict) -> dict:  # type: ignore[type-arg]
    """root.yaml with every URL and extra host emptied and the unit tests' own actors: unit
    tests see only what they set, never the owner's real staging URLs, test accounts or actor
    names (D-56)."""
    for environment in data["environments"].values():
        environment["panels"] = dict.fromkeys(environment["panels"], "")
        environment["apis"] = dict.fromkeys(environment.get("apis", {}), "")
        environment["extra_hosts"] = []
    data["actors"] = unit_actors()
    return data


@pytest.fixture
def repo_copy(tmp_path: Path) -> Path:
    """A throwaway repo root with a copy of the real config/ (safe to edit). Its root.yaml is
    blanked (`blank_root`) and written in plain block style: tests that edit it as text anchor on
    that style (e.g. `vendor: ''`), whatever the owner's file looks like."""
    shutil.copytree(REPO / "config", tmp_path / "config")
    root = tmp_path / "config" / "root.yaml"
    root.write_text(yaml.safe_dump(blank_root(read_yaml(root)), sort_keys=False), encoding="utf-8")
    return tmp_path


@pytest.fixture
def stage(repo_copy: Path) -> Callable[..., Path]:
    """Point the staging environment of the test repo copy (root.yaml, D-56) at local fake apps:
    `stage(panels={"admin": "http://127.0.0.1:9/admin"}, apis={"admin": "http://127.0.0.1"}, domain=...)`.
    Panels / APIs not named keep their value. Returns the repo copy."""

    def configure(
        *,
        panels: dict[str, str] | None = None,
        apis: dict[str, str] | None = None,
        domain: str | None = None,
        extra: list[str] | None = None,
    ) -> Path:
        path = repo_copy / "config" / "root.yaml"
        data = read_yaml(path)
        staging = data["environments"]["staging"]
        if domain is not None:
            staging["staging_domain"] = domain
        staging["panels"].update(panels or {})
        staging["apis"].update(apis or {})
        if extra is not None:
            staging["extra_hosts"] = extra
        path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        return repo_copy

    return configure


@pytest.fixture
def actors(repo_copy: Path) -> Callable[..., Path]:
    """Test accounts in the test repo copy's root.yaml `actors:` (D-56):
    `actors(admin=[("a@x.com", "pw-1")], vendor=[("v1@x.com", "pw"), ("v2@x.com", "pw")])`."""

    def configure(**logins: list[tuple[str, str]]) -> Path:
        path = repo_copy / "config" / "root.yaml"
        data = read_yaml(path)
        for actor, pairs in logins.items():
            data["actors"][actor]["accounts"] = [{"email": e, "password": p} for e, p in pairs]
        path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        return repo_copy

    return configure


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


@pytest.fixture(autouse=True)
def _forget_runtime_secrets() -> Iterator[None]:
    """Secrets learned at run time (add_secret: login tokens) do not leak into other tests."""
    yield
    from sgauto.core.observe import observer  # noqa: PLC0415

    with observer._runtime_lock:
        observer._runtime_secrets.clear()
