"""Architecture guards that import-linter cannot express."""

from __future__ import annotations

import ast
import importlib
import pkgutil
import tomllib
from pathlib import Path

import pytest
import yaml

import sgauto

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "sgauto"
CONFIG = ROOT / "config"
SUITE_KEYS = {
    "name",
    "include_markers",
    "exclude_markers",
    "browsers",
    "workers",
    "retries",
    "timeout_minutes",
    "agent",
}


def _all_packages() -> list[str]:
    names = [sgauto.__name__]
    for info in pkgutil.walk_packages(sgauto.__path__, prefix="sgauto."):
        if info.ispkg:
            names.append(info.name)
    return names


@pytest.mark.parametrize("name", _all_packages())
def test_every_package_imports_and_says_what_belongs_there(name: str) -> None:
    module = importlib.import_module(name)
    assert module.__doc__ and module.__doc__.strip(), f"{name} needs a docstring describing its job"


def test_outside_core_imports_core_only_through_its_package() -> None:
    offenders = []
    for path in SRC.rglob("*.py"):
        if (SRC / "core") in path.parents:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            target = None
            if isinstance(node, ast.ImportFrom) and node.module:
                target = node.module
            elif isinstance(node, ast.Import):
                target = next((a.name for a in node.names if a.name.startswith("sgauto.core.")), None)
            if target and target.startswith("sgauto.core."):
                offenders.append(f"{path.relative_to(ROOT)}: {target}")
    assert not offenders, "Import core via `from sgauto.core import ...`:\n" + "\n".join(offenders)


def test_suites_are_complete_and_use_registered_markers() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    markers = pyproject["tool"]["pytest"]["ini_options"]["markers"]
    registered = {m.split(":")[0].split("(")[0] for m in markers}
    for path in sorted((CONFIG / "suites").glob("*.yaml")):
        suite = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert set(suite) == SUITE_KEYS, f"{path.name}: keys {sorted(set(suite) ^ SUITE_KEYS)}"
        assert suite["name"] == path.stem
        unknown = set(suite["include_markers"]) | set(suite["exclude_markers"])
        assert unknown <= registered, f"{path.name}: unregistered markers {unknown - registered}"


@pytest.mark.parametrize("path", sorted(CONFIG.rglob("*.yaml")), ids=lambda p: str(p.relative_to(CONFIG)))
def test_config_files_are_valid_yaml(path: Path) -> None:
    assert yaml.safe_load(path.read_text(encoding="utf-8")) is not None


def test_env_example_has_no_values_for_secrets() -> None:
    for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if any(word in key for word in ("PASSWORD", "TOKEN", "API_KEY", "DSN")):
            assert value == "", f".env.example must not hold a value for {key}"
