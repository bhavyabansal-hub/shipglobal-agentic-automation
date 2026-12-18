"""Architecture guards that import-linter cannot express."""

from __future__ import annotations

import ast
import importlib
import pkgutil
import re
import tomllib
from pathlib import Path

import pytest

import sgauto
from sgauto.core import RESERVED_MARKERS, read_yaml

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


def registered_markers() -> set[str]:
    """Markers pytest knows: pyproject.toml + one per panel of root.yaml (tests/conftest.py)."""
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    listed = {m.split(":")[0].split("(")[0] for m in pyproject["tool"]["pytest"]["ini_options"]["markers"]}
    return listed | PANELS


def test_framework_markers_are_all_reserved() -> None:
    """Every marker in pyproject.toml that is not a module is in RESERVED_MARKERS, so no panel or
    module can take its name (the two lists cannot drift apart)."""
    modules = {p.stem for p in (CONFIG / "modules").glob("*.yaml") if not p.name.startswith("_")}
    assert registered_markers() - ROOT_PANELS - modules <= RESERVED_MARKERS  # combined included


def test_suites_are_complete_and_use_registered_markers() -> None:
    registered = registered_markers()
    for path in sorted((CONFIG / "suites").glob("*.yaml")):
        suite = read_yaml(path)
        assert set(suite) == SUITE_KEYS, f"{path.name}: keys {sorted(set(suite) ^ SUITE_KEYS)}"
        assert suite["name"] == path.stem
        unknown = set(suite["include_markers"]) | set(suite["exclude_markers"])
        assert unknown <= registered, f"{path.name}: unregistered markers {unknown - registered}"


@pytest.mark.parametrize("path", sorted(CONFIG.rglob("*.yaml")), ids=lambda p: str(p.relative_to(CONFIG)))
def test_config_files_are_valid_yaml(path: Path) -> None:
    assert read_yaml(path) is not None


def test_env_example_has_no_values_for_secrets() -> None:
    for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if any(word in key for word in ("PASSWORD", "TOKEN", "API_KEY", "DSN")):
            assert value == "", f".env.example must not hold a value for {key}"


# --- Test cases are the test functions (D-51) ----------------------------------------------------
LEVELS = {"smoke", "sanity", "regression"}
# panel markers: every panel of config/root.yaml (D-54) + "combined" (several actors / panels)
ROOT_PANELS = {
    panel
    for environment in read_yaml(ROOT / "config" / "root.yaml")["environments"].values()
    for panel in environment["panels"]
}
PANELS = ROOT_PANELS | {"combined"}  # panel markers a test may carry: a product panel, or combined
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
    registered = registered_markers()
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
        if marks & {"xfail", "known_bug"}:
            missing.append("no xfail / known_bug: a bug fails the test (D-58)")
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


# --- DB: static SQL in table models only (db-access.md layers 4 and 5) ------------------------------
DB_CALLS = {"fetch_one", "fetch_all", "fetch_value"}
MODELS = SRC / "domain" / "db" / "models"


def test_sql_is_static_and_only_in_table_models() -> None:
    """No f-strings / + / .format / % building SQL in models; fetch_* only from table models."""
    problems = []
    for path in sorted(SRC.rglob("*.py")):
        if path.is_relative_to(SRC / "core"):
            continue
        in_models = path.is_relative_to(MODELS)
        tree = ast.parse(path.read_text(encoding="utf-8"))
        where = path.relative_to(ROOT)
        for node in ast.walk(tree):
            is_call = isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            if is_call and node.func.attr in DB_CALLS:  # type: ignore[union-attr]
                if not in_models:
                    problems.append(f"{where}:{node.lineno}: DB queries belong in domain/db/models")
                elif node.args and not isinstance(node.args[0], ast.Attribute | ast.Name):
                    problems.append(f"{where}:{node.lineno}: SQL must be a class constant, not built here")
            if in_models:
                if isinstance(node, ast.JoinedStr):
                    problems.append(f"{where}:{node.lineno}: no f-strings in table models")
                if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add | ast.Mod):
                    sides = (node.left, node.right)
                    if any(isinstance(s, ast.Constant) and isinstance(s.value, str) for s in sides):
                        problems.append(f"{where}:{node.lineno}: no string building in table models")
                if is_call and node.func.attr == "format":  # type: ignore[union-attr]
                    problems.append(f"{where}:{node.lineno}: no .format() in table models")
    assert not problems, "Unsafe SQL handling:\n" + "\n".join(problems)


# --- DB: one model per table, queries only on its own table (owner rule, D-52) -----------------------
_FROM = re.compile(r"\bFROM\s+`?(\w+)`?", re.IGNORECASE)


def _model_files() -> list[Path]:
    return [p for p in sorted(MODELS.rglob("*.py")) if p.name != "__init__.py"]


def test_one_model_file_per_table_with_queries_on_that_table_only() -> None:
    """domain/db/models/<table>_model.py (flat): TABLE = "<table>", one DbModel class, and every
    query reads FROM that table first (joins only from its own table)."""
    problems, seen = [], {}
    for path in _model_files():
        where = path.relative_to(ROOT)
        if path.parent != MODELS:
            problems.append(f"{where}: put table models directly in domain/db/models (no subfolders)")
        if not path.stem.endswith("_model"):
            problems.append(f"{where}: name it <table>_model.py")
            continue
        table = path.stem.removesuffix("_model")
        if table in seen:
            problems.append(f"{where}: table '{table}' already has a model in {seen[table]}")
        seen[table] = where
        tree = ast.parse(path.read_text(encoding="utf-8"))
        models = [
            n
            for n in tree.body
            if isinstance(n, ast.ClassDef)
            and any(isinstance(b, ast.Name) and b.id == "DbModel" for b in n.bases)
        ]
        if len(models) != 1:
            problems.append(f"{where}: exactly one DbModel class per file (found {len(models)})")
            continue
        consts = {
            t.id: n.value.value
            for n in models[0].body
            if isinstance(n, ast.Assign)
            and isinstance(n.value, ast.Constant)
            and isinstance(n.value.value, str)
            for t in n.targets
            if isinstance(t, ast.Name)
        }
        if consts.get("TABLE") != table:
            problems.append(f'{where}: {models[0].name} needs TABLE = "{table}"')
        for name, sql in consts.items():
            if name == "TABLE" or not sql.lstrip().upper().startswith(("SELECT", "WITH")):
                continue
            first = _FROM.search(sql)
            if not first or first.group(1) != table:
                problems.append(f"{where}: {name} must read FROM {table} (found {first and first.group(1)})")
    assert not problems, "Table model rules broken:\n" + "\n".join(problems)


# --- locators and steps (locators.md section 1, agent-hooks.md H1) -----------------------------

_BUILDERS = {"Fingerprint", "Scope"}


def _calls(tree: ast.AST) -> set[str]:
    return {
        node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
    }


def _outside_core() -> list[Path]:
    return [p for p in SRC.rglob("*.py") if "core" not in p.relative_to(SRC).parts[:1]]


def test_locators_live_only_in_locator_files_and_are_named() -> None:
    problems = []
    for path in _outside_core():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        builds = _calls(tree) & _BUILDERS
        name = path.relative_to(ROOT).as_posix()
        if builds and not path.name.endswith("_locators.py"):
            problems.append(f"{name}: builds {sorted(builds)} outside a *_locators.py file")
        if path.name.endswith("_locators.py") and "name_fingerprints" not in _calls(tree):
            problems.append(f"{name}: must end with name_fingerprints(globals())")
    assert not problems, "\n".join(problems)


def _step_decorator(fn: ast.FunctionDef) -> ast.Call | None:
    for deco in fn.decorator_list:
        if isinstance(deco, ast.Call) and getattr(deco.func, "id", getattr(deco.func, "attr", "")) == "step":
            return deco
    return None


def _has_keyword(call: ast.Call, name: str) -> bool:
    return any(k.arg == name for k in call.keywords)


def _keyword_is_true(call: ast.Call, name: str) -> bool:
    return any(
        k.arg == name and isinstance(k.value, ast.Constant) and k.value.value is True for k in call.keywords
    )


def test_every_page_and_flow_action_is_a_step() -> None:
    problems = []
    for path in SRC.joinpath("ui").rglob("*.py"):
        kind = (
            "flow" if path.name.endswith("_flow.py") else "page" if path.name.endswith("_page.py") else None
        )
        if kind is None:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for cls in (n for n in tree.body if isinstance(n, ast.ClassDef)):
            for fn in (n for n in cls.body if isinstance(n, ast.FunctionDef)):
                if fn.name.startswith("_") or any(
                    getattr(d, "id", "") == "property" for d in fn.decorator_list
                ):
                    continue
                where = f"{path.relative_to(ROOT).as_posix()}::{cls.name}.{fn.name}"
                deco = _step_decorator(fn)
                if deco is None:
                    problems.append(f"{where}: public {kind} method without @step(does=, result=)")
                elif (kind == "flow" or _keyword_is_true(deco, "skill")) and not _has_keyword(deco, "effect"):
                    problems.append(f"{where}: skill step without effect= (flows and skill=True steps)")
    assert not problems, "\n".join(problems)


def test_panel_markers_count_as_registered() -> None:
    """Panels are registered from root.yaml at runtime (tests/conftest.py), not in pyproject: the
    marker checks above must still accept `@pytest.mark.admin` and suites using it."""
    assert registered_markers() >= ROOT_PANELS


# --- Three faces, one place each (D-57) ---------------------------------------------------------
ROOT_APIS = {
    api
    for environment in read_yaml(ROOT / "config" / "root.yaml")["environments"].values()
    for api in environment.get("apis", {})
}
API_PATH = re.compile(r"(^|/)api/v\d+(/|$)")  # how ShipGlobal API paths look: /api/v1/...


def _contracts() -> list[dict[str, object]]:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    contracts: list[dict[str, object]] = pyproject["tool"]["importlinter"]["contracts"]
    return contracts


def _independent(modules: set[str]) -> bool:
    return any(
        c["type"] == "independence" and set(c["modules"]) == modules  # type: ignore[arg-type]
        for c in _contracts()
    )


def _forbids(source: str, forbidden: set[str]) -> bool:
    return any(
        c["type"] == "forbidden"
        and source in c["source_modules"]  # type: ignore[operator]
        and forbidden <= set(c["forbidden_modules"])  # type: ignore[arg-type]
        for c in _contracts()
    )


def test_every_face_has_its_own_folders_and_endpoint_file() -> None:
    """D-57: admin, vendor, franchise each get their own pages, flows, UI tests (per panel of
    root.yaml) and their own API clients, endpoint FILE and API tests (per API of root.yaml): never
    one shared file where admin and vendor paths could be mixed up. Nothing extra either."""
    assert ROOT_APIS == ROOT_PANELS, "every panel has its API and back (admin, vendor, franchise)"
    missing = [
        str(path.relative_to(ROOT))
        for panel in sorted(ROOT_PANELS)
        for path in (
            SRC / "ui" / "pages" / panel / "common" / "__init__.py",
            SRC / "ui" / "flows" / panel / "common" / "__init__.py",
            ROOT / "tests" / "ui" / panel / "README.md",
        )
        if not path.is_file()
    ] + [
        str(path.relative_to(ROOT))
        for api in sorted(ROOT_APIS)
        for path in (
            SRC / "api" / api / "__init__.py",
            SRC / "api" / "endpoints" / f"{api}.py",
            ROOT / "tests" / "api" / api / "README.md",
        )
        if not path.is_file()
    ]
    assert not missing, f"missing per-face files: {missing}"
    endpoint_files = {p.stem for p in (SRC / "api" / "endpoints").glob("*.py")} - {"__init__"}
    client_dirs = {p.name for p in (SRC / "api").iterdir() if p.is_dir()} - {"endpoints", "__pycache__"}
    assert endpoint_files == ROOT_APIS, f"endpoint files must be exactly one per API: {endpoint_files}"
    assert client_dirs == ROOT_APIS, f"API client folders must be exactly one per API: {client_dirs}"


def test_the_import_contracts_cover_every_face() -> None:
    """A new face (or franchise) with folders but no contract would never be checked: the
    contracts must list exactly the faces of root.yaml."""
    assert _independent({f"sgauto.ui.pages.{p}" for p in ROOT_PANELS}), "pages: faces independent"
    assert _independent({f"sgauto.ui.flows.{p}" for p in ROOT_PANELS}), "flows: faces independent"
    assert _independent({f"sgauto.api.{a}" for a in ROOT_APIS}), "API clients: faces independent"
    assert _independent({f"sgauto.api.endpoints.{a}" for a in ROOT_APIS}), "endpoint files independent"
    for api in ROOT_APIS:  # vendor clients use vendor endpoints only: no admin path by mistake
        others = {f"sgauto.api.endpoints.{a}" for a in ROOT_APIS - {api}}
        assert _forbids(f"sgauto.api.{api}", others), f"sgauto.api.{api} may use only its own endpoints"
    assert _forbids("sgauto.api.endpoints", {f"sgauto.api.{a}" for a in ROOT_APIS}), "endpoints are a leaf"


def _api_paths_outside_endpoints(files: list[Path]) -> list[str]:
    found = []
    for path in files:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and API_PATH.search(node.value):
                found.append(f"{path.relative_to(ROOT)}:{node.lineno}: {node.value!r}")
    return found


def test_api_paths_live_only_in_the_endpoint_files() -> None:
    """D-57: an API path ("/api/v1/...") is written once, in api/endpoints/<face>.py. Clients,
    tests, provisioners and load tests name the Endpoint, never the path. (Framework unit tests in
    tests/unit may use fake paths.)"""
    endpoints = SRC / "api" / "endpoints"
    files = [p for p in SRC.rglob("*.py") if endpoints not in p.parents]
    files += [p for p in (ROOT / "tests").rglob("*.py") if (ROOT / "tests" / "unit") not in p.parents]
    files += list((ROOT / "loadtests").rglob("*.py"))
    found = _api_paths_outside_endpoints(files)
    assert not found, "API paths outside api/endpoints/:\n" + "\n".join(found)


_YAML_LOADS = {"load", "safe_load", "full_load", "unsafe_load", "load_all", "safe_load_all"}


def test_config_yaml_is_read_only_through_the_safe_reader() -> None:
    """root.yaml holds test accounts (D-56): any other YAML reader prints the account line in its
    error (pytest, Jenkins). Everything reads config through `read_yaml` (sgauto.core)."""
    loader = SRC / "core" / "config" / "loader.py"
    files = [p for p in SRC.rglob("*.py") if p != loader]
    for folder in ("tests", "loadtests", "scripts"):
        files += list((ROOT / folder).rglob("*.py"))
    found = [
        f"{path.relative_to(ROOT)}:{node.lineno}"
        for path in files
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Attribute)
        and node.attr in _YAML_LOADS
        and isinstance(node.value, ast.Name)
        and node.value.id == "yaml"
    ]
    assert not found, "use sgauto.core.read_yaml instead of yaml loads:\n" + "\n".join(found)


def test_no_test_hides_a_bug_with_xfail() -> None:
    """D-58: no known bugs. `pytest.xfail(...)` inside a test would hide a bug like the marker:
    refused in every UI / API / smoke test file."""
    found = [
        f"{path.relative_to(ROOT)}:{node.lineno}"
        for folder in SCRIPT_DIRS
        for path in sorted((ROOT / "tests" / folder).rglob("*.py"))
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Attribute) and node.attr == "xfail"
    ]
    assert not found, "xfail is not allowed (D-58):\n" + "\n".join(found)


_PLAIN_NUMBERS = frozenset({0, 1, -1})  # counting and indexing, not values


def _bare_numbers(tree: ast.AST) -> list[int]:
    """Lines with a number literal (other than 0, 1, -1) that is not a named constant: a module /
    class-level UPPER_CASE assignment, a class field or a default argument."""
    named: set[int] = set()
    for node in ast.walk(tree):
        owned: list[ast.AST] = []
        if isinstance(node, ast.Assign | ast.AnnAssign):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if all(isinstance(t, ast.Name) and t.id.lstrip("_").isupper() for t in targets):
                owned.append(node)
        elif isinstance(node, ast.ClassDef):
            owned += [st for st in node.body if isinstance(st, ast.Assign | ast.AnnAssign)]
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            owned += [d for d in (*node.args.defaults, *node.args.kw_defaults) if d is not None]
        named |= {id(sub) for part in owned for sub in ast.walk(part)}
    return [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and type(node.value) in (int, float)
        and node.value not in _PLAIN_NUMBERS
        and id(node) not in named
    ]


def test_no_hard_coded_numbers_in_logic() -> None:
    """Owner's checklist 11: a value comes from config (root.yaml) or a named constant / enum,
    never a bare number in logic. Framework code and the UI / API / smoke tests."""
    files = [*(ROOT / "src" / "sgauto").rglob("*.py")]
    files += [p for folder in SCRIPT_DIRS for p in (ROOT / "tests" / folder).rglob("*.py")]
    found = [
        f"{path.relative_to(ROOT)}:{line}"
        for path in sorted(files)
        for line in _bare_numbers(ast.parse(path.read_text(encoding="utf-8")))
    ]
    assert not found, "bare numbers (name them, or put them in config/root.yaml):\n" + "\n".join(found)


def test_the_bare_number_check_finds_ints_and_floats_but_not_named_ones() -> None:
    code = (
        "LIMIT = 500\n"  # 1: named
        "_GRACE_S = 2.0\n"  # 2: named
        "def look(timeout=3000):\n"  # 3: a default argument names it
        "    poll(interval_s=0.2)\n"  # 4: bare float
        "    return items[:12] + [i * 1000 for i in range(1)]\n"  # 5: two bare ints (0, 1 fine)
        "class Box:\n"
        "    size = 40\n"  # 7: a class field
    )
    assert _bare_numbers(ast.parse(code)) == [4, 5, 5]


_RAW_VERBS = frozenset({"request", "get", "post", "put", "patch", "delete"})


def _endpoint_names(source: str) -> set[str]:
    """`NAME = Endpoint(...)` constants of one face's endpoint file."""
    return {
        target.id
        for node in ast.parse(source).body
        if isinstance(node, ast.Assign)
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        and node.value.func.id == "Endpoint"
        for target in node.targets
        if isinstance(target, ast.Name)
    }


def _api_problems(endpoints: set[str], clients: dict[str, str]) -> list[str]:
    """Owner's checklist 2 for one face: every public client function makes exactly ONE
    `client.call(...)` with exactly ONE of the face's endpoints; every endpoint has exactly one
    function; private helpers call nothing; raw client.get/post/... is refused."""
    problems, users = [], {name: [] for name in endpoints}  # type: dict[str, list[str]]
    for where, source in clients.items():
        for fn in (n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef)):
            name = f"{where}::{fn.name}"
            used = {
                n.id if isinstance(n, ast.Name) else n.attr
                for n in ast.walk(fn)
                if isinstance(n, ast.Name | ast.Attribute)
            } & endpoints
            calls = [n for n in ast.walk(fn) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)]
            sends = sum(c.func.attr == "call" for c in calls)  # type: ignore[attr-defined]
            if raw := sorted({c.func.attr for c in calls} & _RAW_VERBS):  # type: ignore[attr-defined]
                problems.append(f"{name}: raw client.{'/'.join(raw)}: use client.call(ENDPOINT, ...)")
            want = 0 if fn.name.startswith("_") else 1
            if (sends, len(used)) != (want, want):
                problems.append(
                    f"{name}: {sends} call(s), {len(used)} endpoint(s); a client function has 1 and 1"
                )
            for endpoint in used:
                users[endpoint].append(name)
    problems += [
        f"endpoint {e}: used by {len(u)} functions {u}, needs exactly 1"
        for e, u in users.items()
        if len(u) != 1
    ]
    return problems


def test_one_function_per_endpoint_and_one_endpoint_per_function() -> None:
    """Owner's checklist 2 (D-57) on the real api package (empty until Phase 8)."""
    api = ROOT / "src" / "sgauto" / "api"
    problems = []
    for face_file in sorted((api / "endpoints").glob("*.py")):
        if face_file.stem == "__init__":
            continue
        clients = {
            str(p.relative_to(ROOT)): p.read_text(encoding="utf-8")
            for p in sorted((api / face_file.stem).rglob("*.py"))
        }
        problems += _api_problems(_endpoint_names(face_file.read_text(encoding="utf-8")), clients)
    assert not problems, "\n".join(problems)


_ENDPOINTS = (
    "LIST_ORDERS = Endpoint(HttpMethod.GET, '/v1/orders')\n"
    "GET_ORDER = Endpoint(HttpMethod.GET, '/v1/orders/{id}')\n"
)
_GOOD = (
    "def list_orders(client):\n    return client.call(ep.LIST_ORDERS, expect=HTTPStatus.OK)\n"
    "def get_order(client, id):\n"
    "    return client.call(ep.GET_ORDER, path_params={'id': _key(id)}, expect=HTTPStatus.OK)\n"
    "def _key(value):\n    return str(value).strip()\n"
)


@pytest.mark.parametrize(
    ("client", "problem"),
    [
        (_GOOD, None),
        (
            _GOOD
            + "def both(client):\n    client.call(ep.LIST_ORDERS)\n    return client.call(ep.GET_ORDER)\n",
            "2 call(s)",
        ),
        (
            _GOOD.replace(
                "def list_orders(client):\n", "def list_orders(client):\n    client.call(ep.LIST_ORDERS)\n"
            ),
            "list_orders: 2 call(s), 1 endpoint(s)",
        ),
        (
            _GOOD.replace(
                "def _key(value):\n    return",
                "def _key(value):\n    client.call(ep.LIST_ORDERS)\n    return",
            ),
            "_key: 1 call(s)",
        ),
        (
            _GOOD + "def raw(client):\n    return client.post('/v1/orders', expect=HTTPStatus.OK)\n",
            "raw client.post",
        ),
        (
            _GOOD + "def again(client):\n    return client.call(ep.LIST_ORDERS, expect=HTTPStatus.OK)\n",
            "endpoint LIST_ORDERS: used by 2",
        ),
        (_GOOD.split("def get_order", maxsplit=1)[0], "endpoint GET_ORDER: used by 0"),
        (
            _GOOD + "def none(client):\n    return client.call(build(), expect=HTTPStatus.OK)\n",
            "none: 1 call(s), 0 endpoint(s)",
        ),
    ],
)
def test_the_one_endpoint_check_catches_every_mistake(client: str, problem: str | None) -> None:
    found = _api_problems(_endpoint_names(_ENDPOINTS), {"api/admin/orders.py": client})
    if problem is None:
        assert found == []
    else:
        assert any(problem in p for p in found), found
