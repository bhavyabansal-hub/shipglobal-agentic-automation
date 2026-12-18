"""`python -m sgauto new-module`: the same layout in every layer, checked before anything is written."""

from __future__ import annotations

import importlib.util
import shutil
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

from sgauto.cli import ScaffoldError, main, plan_module
from sgauto.core import init_settings, read_yaml, reset_settings

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def repo(repo_copy: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """config/ (from repo_copy) + the module templates and pyproject.toml; src/ and tests/ start empty."""
    (repo_copy / "docs" / "04-modules").mkdir(parents=True)
    shutil.copy(REPO / "docs" / "04-modules" / "_template.md", repo_copy / "docs" / "04-modules")
    shutil.copy(REPO / "pyproject.toml", repo_copy)
    monkeypatch.setenv("SG_ROOT", str(repo_copy))
    return repo_copy


def files_under(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


def test_dry_run_lists_and_writes_nothing(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    before = files_under(repo)
    assert main(["new-module", "authentication", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "would create config/modules/authentication.yaml" in out
    assert "would create src/sgauto/ui/pages/vendor/authentication/__init__.py" in out
    assert files_under(repo) == before


def test_a_new_module_is_complete_and_valid(repo: Path) -> None:
    assert main(["new-module", "authentication"]) == 0
    made = files_under(repo)
    for path in (
        "config/modules/authentication.yaml",
        "docs/04-modules/authentication.md",
        "src/sgauto/domain/constants/authentication/__init__.py",
        "src/sgauto/domain/oracles/authentication/__init__.py",
        "src/sgauto/domain/routes/authentication.py",
        "src/sgauto/domain/messages/authentication.py",
        "src/sgauto/generators/builders/authentication/__init__.py",
        "src/sgauto/provisioners/authentication/__init__.py",
        "src/sgauto/ui/pages/admin/authentication/__init__.py",
        "src/sgauto/ui/flows/vendor/authentication/__init__.py",
        "src/sgauto/ui/pages/franchise/authentication/__init__.py",
        "tests/ui/admin/authentication/__init__.py",
        "tests/ui/__init__.py",
        "tests/ui/workflows/authentication/__init__.py",
    ):
        assert path in made, path
    for init in repo.rglob("*.py"):
        assert init.read_text(encoding="utf-8").startswith('"""'), f"{init} needs a docstring"
    reset_settings()
    module = init_settings(root_dir=repo).modules["authentication"]  # the config file is valid
    assert (module.enabled, module.scripts, module.panels) == (
        False,
        "none",
        ["admin", "vendor", "franchise"],
    )
    doc = (repo / "docs" / "04-modules" / "authentication.md").read_text(encoding="utf-8")
    assert "# Module: authentication" in doc and "## 2. Business rules" in doc
    assert "knowledge/bible/authentication.md" in doc
    markers = tomllib.loads((repo / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["pytest"][
        "ini_options"
    ]
    assert "authentication: authentication module" in markers["markers"]


def test_panels_can_be_limited(repo: Path) -> None:
    assert main(["new-module", "kyc", "--panels", "vendor"]) == 0
    assert not (repo / "src" / "sgauto" / "ui" / "pages" / "admin" / "kyc").exists()
    assert (repo / "src" / "sgauto" / "ui" / "pages" / "vendor" / "kyc" / "__init__.py").is_file()


@pytest.mark.parametrize(
    ("name", "panels", "why"),
    [
        ("services", None, "already exists"),  # a module already in config/modules
        ("admin", None, "already exists"),  # a panel name
        ("smoke", None, "not allowed"),  # a reserved marker
        ("Auth-Module", None, "not allowed"),
        ("return", None, "keyword"),  # `import ...return` is a SyntaxError
        ("match", None, "keyword"),  # soft keyword
        ("json", None, "standard module"),  # would shadow `import json`
        ("skip", None, "not allowed"),  # pytest's own marker: every module test would be skipped
        ("xfail", None, "not allowed"),
        ("usefixtures", None, "not allowed"),
        ("billing", ["admin", "warehouse"], "unknown panels"),
    ],
)
def test_refused_names_write_nothing(repo: Path, name: str, panels: list[str] | None, why: str) -> None:
    before = files_under(repo)
    with pytest.raises(ScaffoldError, match=why):
        plan_module(name, panels=panels)
    assert files_under(repo) == before


def test_a_module_cannot_be_created_twice(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["new-module", "authentication"]) == 0
    reset_settings()
    assert main(["new-module", "authentication"]) == 2
    assert "already exists" in capsys.readouterr().out


def test_half_made_modules_are_refused(repo: Path) -> None:
    leftover = repo / "src" / "sgauto" / "ui" / "pages" / "admin" / "billing" / "__init__.py"
    leftover.parent.mkdir(parents=True)
    leftover.write_text('"""old"""\n', encoding="utf-8")
    with pytest.raises(ScaffoldError, match="ui/pages/admin/billing"):
        plan_module("billing")


def test_a_failed_write_leaves_nothing_behind(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A OneDrive lock half-way: every file made so far is removed, pyproject.toml restored, and
    a second try works."""
    before, pyproject = files_under(repo), (repo / "pyproject.toml").read_text(encoding="utf-8")
    real_write = Path.write_text

    def locked(self: Path, *args: object, **kwargs: object) -> int:
        if "ui" in self.parts:
            raise PermissionError(f"locked: {self.name}")
        return real_write(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "write_text", locked)
    assert main(["new-module", "authentication"]) == 2
    assert "nothing was left" in capsys.readouterr().out
    assert files_under(repo) == before
    assert not (repo / "src").exists()  # folders it made are gone too
    assert (repo / "pyproject.toml").read_text(encoding="utf-8") == pyproject
    monkeypatch.undo()
    monkeypatch.setenv("SG_ROOT", str(repo))
    reset_settings()
    assert main(["new-module", "authentication"]) == 0


def test_every_panel_in_root_yaml_is_a_marker(pytestconfig: pytest.Config) -> None:
    """D-54: a panel added in config/root.yaml only can be used as a marker (--strict-markers)."""
    markers = {line.split(":")[0] for line in pytestconfig.getini("markers")}
    root = read_yaml(REPO / "config" / "root.yaml")
    panels = {p for env in root["environments"].values() for p in env["panels"]}
    assert panels <= markers


def test_a_panel_added_in_root_yaml_only_becomes_a_marker(repo_copy: Path) -> None:
    root_yaml = repo_copy / "config" / "root.yaml"
    root_yaml.write_text(
        root_yaml.read_text(encoding="utf-8").replace("vendor: ''", "vendor: ''\n      warehouse: ''", 1),
        encoding="utf-8",
    )
    spec = importlib.util.spec_from_file_location("root_conftest", REPO / "tests" / "conftest.py")
    assert spec is not None and spec.loader is not None
    conftest = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(conftest)
    lines: list[str] = []
    fake = SimpleNamespace(addinivalue_line=lambda _name, line: lines.append(line))
    conftest.register_panel_markers(fake, repo_copy)
    assert {line.split(":")[0] for line in lines} == {"admin", "vendor", "franchise", "warehouse"}


def test_a_file_left_half_written_is_removed_too(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """write_text makes the file, then fails (disk full): that partial file goes as well."""
    before = files_under(repo)
    real_write = Path.write_text

    def half(self: Path, *args: object, **kwargs: object) -> int:
        if "ui" in self.parts:
            real_write(self, "partial", encoding="utf-8")
            raise OSError(f"disk full: {self.name}")
        return real_write(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "write_text", half)
    assert main(["new-module", "authentication"]) == 2
    assert files_under(repo) == before
