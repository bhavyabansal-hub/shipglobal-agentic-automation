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


# --- Test cases are the test functions (D-51) ----------------------------------------------------
LEVELS = {"smoke", "sanity", "regression"}
PANELS = {"admin", "vendor", "combined"}
SCRIPT_DIRS = ("ui", "api", "smoke")


def _marker_names(node: ast.FunctionDef | ast.ClassDef) -> set[str]:
    names = set()
    for deco in node.decorator_list:
        target = deco.func if isinstance(deco, ast.Call) else deco
        if (
            isinstance(target, ast.Attribute)
            and isinstance(target.value, ast.Attribute)
            and target.value.attr == "mark"
        ):
            names.add(target.attr)
    return names


def _script_tests() -> list[tuple[str, ast.FunctionDef, set[str]]]:
    """Every test function in tests/ui, tests/api, tests/smoke with its markers (incl. class ones)."""
    found = []
    for folder in SCRIPT_DIRS:
        for path in sorted((ROOT / "tests" / folder).rglob("test_*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            module_marks = set()
            for node in tree.body:
                if isinstance(node, ast.Assign) and any(
                    isinstance(t, ast.Name) and t.id == "pytestmark" for t in node.targets
                ):
                    module_marks |= {n.attr for n in ast.walk(node.value) if isinstance(n, ast.Attribute)}
            for node in tree.body:
                items = [(node, set())] if isinstance(node, ast.FunctionDef) else []
                if isinstance(node, ast.ClassDef):
                    items = [(f, _marker_names(node)) for f in node.body if isinstance(f, ast.FunctionDef)]
                for func, class_marks in items:
                    if func.name.startswith("test_"):
                        marks = module_marks | class_marks | _marker_names(func)
                        found.append((f"{path.relative_to(ROOT)}::{func.name}", func, marks))
    return found


def test_every_test_is_a_proper_test_case() -> None:
    """D-51: a test function IS the test case: docstring, TCMS id, level, ui/api, panel, module."""
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    registered = {
        m.split(":")[0].split("(")[0] for m in pyproject["tool"]["pytest"]["ini_options"]["markers"]
    }
    modules = {p.stem for p in (CONFIG / "modules").glob("*.yaml") if not p.name.startswith("_")}
    problems = []
    for name, func, marks in _script_tests():
        missing = []
        if not ast.get_docstring(func):
            missing.append("docstring (what it checks)")
        if "tcms" not in marks:
            missing.append("@pytest.mark.tcms(id)")
        if len(marks & LEVELS) != 1:
            missing.append("exactly one level marker")
        if not marks & {"ui", "api"}:
            missing.append("ui or api marker")
        if not marks & PANELS:
            missing.append("panel marker")
        if not marks & modules:
            missing.append("module marker")
        if unknown := marks - registered - {"parametrize", "usefixtures", "skip", "skipif", "xfail"}:
            missing.append(f"unregistered markers {sorted(unknown)}")
        if missing:
            problems.append(f"{name}: {', '.join(missing)}")
    assert not problems, "Test cases are incomplete:\n" + "\n".join(problems)


def test_every_module_doc_has_business_rules() -> None:
    """The Rules section is what the agent treats as correct (D-51)."""
    for module in sorted(p.stem for p in (CONFIG / "modules").glob("*.yaml") if not p.name.startswith("_")):
        doc = ROOT / "docs" / "04-modules" / f"{module}.md"
        assert doc.exists(), f"docs/04-modules/{module}.md is missing"
        assert "## 2. Business rules" in doc.read_text(encoding="utf-8"), (
            f"{doc.name}: no Business rules section"
        )
