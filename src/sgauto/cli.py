"""One command for laptops, Jenkins and the TCMS runner.

The command surface is fixed now so Jenkinsfiles and TCMS can rely on it. Commands not built yet
exit with code 2 and say which phase builds them (docs/01-overview/roadmap.md).
"""

from __future__ import annotations

import argparse
import ast
import keyword
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

PLANNED: dict[str, tuple[str, str]] = {
    "run": ("Phase 2", "Run a suite or TCMS case ids through the orchestrator."),
    "runner": ("Phase 3", "Live TCMS runner: poll TCMS for jobs and run them headed on this machine."),
    "doctor": ("Phase 1", "Check .env keys (names only), hosts, DB read-only, browsers installed."),
    "new-module": ("Phase 1", "Create a module folder in every layer from templates/module/."),
    "test": ("Phase 6", "Test a module: run its scripts, then the agent explores new edge cases."),
    "tcms-sync": ("Phase 3", "Send every test (tcms id, name, docstrings) to TCMS."),
    "agent": (
        "Phase 5b",
        "Run an AI agent mode: bootstrap, build, triage, fix, explore, visual, read, review, eval.",
    ),
    "load": ("Phase 9", "Run a Locust load profile."),
    "bugs": ("Phase 1", "List the open app bugs (per module / panel / ui|api) and run their tests again."),
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sgauto", description="ShipGlobal agentic automation")
    parser.add_argument("--version", action="store_true", help="print the framework version")
    sub = parser.add_subparsers(dest="command")

    run = sub.add_parser("run", help=PLANNED["run"][1])
    run.add_argument("--suite")
    run.add_argument("--cases", help="comma list of TCMS case ids")
    run.add_argument("--module", default="all")
    run.add_argument("--panel", default="all", help="a panel from config/root.yaml, or all")
    run.add_argument("--browser", default="chromium")
    run.add_argument("--headed", action="store_true")
    run.add_argument("--setup", choices=["ui", "api"], help="override the module setup (ui | api)")
    run.add_argument("--shard", help="e.g. 1/4")
    run.add_argument("--agent", action="store_true")
    run.add_argument("--resume", metavar="RUN_ID", help="re-run tests stopped by a human")
    run.add_argument("--env-file", help="path to a .env file (Jenkins secret file)")

    runner = sub.add_parser("runner", help=PLANNED["runner"][1])
    runner.add_argument("--env-file")

    test = sub.add_parser("test", help=PLANNED["test"][1])
    test.add_argument("module")
    test.add_argument("--headed", action="store_true")
    test.add_argument("--env-file")

    doctor = sub.add_parser("doctor", help=PLANNED["doctor"][1])
    doctor.add_argument("--env-file")
    doctor.add_argument("--no-browser", action="store_true", help="skip starting the browser")
    doctor.add_argument("--no-db", action="store_true", help="skip the database check")
    doctor.add_argument("--agent", action="store_true", help="also check the agent keys")
    new_module = sub.add_parser("new-module", help=PLANNED["new-module"][1])
    new_module.add_argument("name", help="lower_snake_case, e.g. authentication")
    new_module.add_argument("--panels", help="comma list (default: every panel in config/root.yaml)")
    new_module.add_argument("--dry-run", action="store_true", help="only list what would be created")
    sub.add_parser("tcms-sync", help=PLANNED["tcms-sync"][1]).add_argument("--env-file")

    agent = sub.add_parser("agent", help=PLANNED["agent"][1])
    agent.add_argument(
        "mode",
        choices=["bootstrap", "build", "triage", "fix", "explore", "visual", "read", "review", "eval"],
    )
    agent.add_argument("--module")

    bugs = sub.add_parser("bugs", help=PLANNED["bugs"][1])
    bugs.add_argument("--module", help="only this module's bugs")
    bugs.add_argument("--panel", help="only this panel's bugs (a panel from config/root.yaml)")
    bugs.add_argument("--layer", choices=["ui", "api"], help="only UI or only API bugs")
    bugs.add_argument("--rerun", action="store_true", help="run their tests again with pytest")

    load = sub.add_parser("load", help=PLANNED["load"][1])
    load.add_argument("--profile", default="light")
    load.add_argument("--env-file")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.version:
        print(version("shipglobal-agentic-automation"))
        return 0
    if args.command is None:
        parser.print_help()
        return 0
    built = BUILT.get(args.command)
    if built is not None:
        return built(args)
    phase, what = PLANNED[args.command]
    print(f"'{args.command}' is not built yet ({phase}): {what}")
    return _stage_failure()


def _stage_failure() -> int:
    from sgauto.core import ExitCode  # noqa: PLC0415 - sgauto.core is slow to import: fast --help

    return int(ExitCode.STAGE_FAILURE)


def _doctor(args: argparse.Namespace) -> int:
    """Check this machine's setup; print every finding (key NAMES only, never values)."""
    from sgauto.orchestrator.stages.preflight import exit_code, preflight  # noqa: PLC0415 - fast --help

    findings = preflight(
        Path(args.env_file) if args.env_file else None,
        browser=not args.no_browser,
        db=not args.no_db,
        agent=args.agent,
    )
    for finding in findings:
        print(finding.line())
    code = exit_code(findings)
    print("all good" if code == 0 else f"exit {int(code)}: fix the FAIL lines above")
    return int(code)


def _new_module(args: argparse.Namespace) -> int:
    """Create a module in every layer (docs/04-modules/README.md §1). Nothing is written when any
    file already exists or the name is not allowed."""
    panels = [p.strip() for p in args.panels.split(",")] if args.panels else None
    try:
        plan = plan_module(args.name, panels=panels)
    except ScaffoldError as exc:
        print(f"new-module: {exc}")
        return _stage_failure()
    for path in plan.files:
        print(("would create " if args.dry_run else "create ") + path.relative_to(plan.root).as_posix())
    if not args.dry_run:
        try:
            write_module(plan)
        except ScaffoldError as exc:
            print(f"new-module: {exc}")
            return _stage_failure()
        print(f"module '{plan.module}' created; next: fill docs/04-modules/{plan.module}.md (Business rules)")
    return 0


# --- new-module: the module layout in every layer ---------------------------------------------------

# folder / suite words a module may not take (plus every marker name: RESERVED_MARKERS)
_FOLDER_WORDS = frozenset({"common", "workflows", "cross_module", "all"})
_MODULE_NAME = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
_MARKERS_ANCHOR = "    # modules (new-module adds its marker here)\n"


class ScaffoldError(Exception):
    """The module cannot be created (bad name, unknown panel, already exists)."""


@dataclass(frozen=True)
class ModulePlan:
    root: Path
    module: str
    panels: tuple[str, ...]
    files: dict[Path, str]  # new file -> its content
    marker: str  # line added to pyproject.toml


def plan_module(name: str, *, panels: list[str] | None = None, root: Path | None = None) -> ModulePlan:
    """Every file of a new module, checked: nothing exists yet, name and panels are valid."""
    from sgauto.core import RESERVED_MARKERS, init_settings  # noqa: PLC0415 - keep --help fast

    if not _MODULE_NAME.fullmatch(name) or name in RESERVED_MARKERS | _FOLDER_WORDS:
        raise ScaffoldError(f"'{name}' is not allowed: lower_snake_case, 2-40 chars, not a reserved word")
    if keyword.iskeyword(name) or keyword.issoftkeyword(name) or name in sys.stdlib_module_names:
        # `from sgauto.domain.routes import return` is a SyntaxError; a stdlib name shadows imports
        raise ScaffoldError(
            f"'{name}' is a Python keyword or standard module: use e.g. '{name}s' or '{name}_flow'"
        )
    s = init_settings(root_dir=root)
    if name in s.modules or name in s.panels:
        raise ScaffoldError(f"'{name}' already exists (as a module or a panel)")
    chosen = tuple(panels) if panels else s.panels
    if unknown := sorted(set(chosen) - set(s.panels)):
        raise ScaffoldError(f"unknown panels {unknown} (panels in config/root.yaml: {', '.join(s.panels)})")
    base, src = s.root_dir, s.root_dir / "src" / "sgauto"
    title = name.replace("_", " ")
    files: dict[Path, str] = {
        base / "config" / "modules" / f"{name}.yaml": _module_yaml(base, name, chosen),
        base / "docs" / "04-modules" / f"{name}.md": _module_doc(base, name, chosen),
        src / "domain" / "constants" / name / "__init__.py": _doc(
            f"Enums (= DB / UI values) and dangerous interactions of {title}."
        ),
        src / "domain" / "oracles" / name / "__init__.py": _doc(
            f"Business rules of {title} as code (docs/04-modules/{name}.md §2)."
        ),
        src / "domain" / "routes" / f"{name}.py": _doc(
            f"Routes + page signatures of {title}, one Route per page."
        ),
        src / "domain" / "messages" / f"{name}.py": _doc(f"Expected toasts and validation texts of {title}."),
        src / "generators" / "builders" / name / "__init__.py": _doc(
            f"Builders of valid unique {title} data."
        ),
        src / "provisioners" / name / "__init__.py": _doc(
            f"Prerequisite data for {title}: UI cook (later API cook)."
        ),
    }
    for panel in chosen:
        for layer, what in (("pages", "page objects + *_locators.py"), ("flows", "flows (agent skills)")):
            files[src / "ui" / layer / panel / name / "__init__.py"] = _doc(
                f"{panel.capitalize()} {title}: {what}."
            )
            panel_init = src / "ui" / layer / panel / "__init__.py"
            if not panel_init.exists():
                files[panel_init] = _doc(f"{panel.capitalize()} panel {layer}.")
        files.update(_test_package(base, ("ui", panel, name), f"{panel} {title} tests"))
    files.update(_test_package(base, ("ui", "workflows", name), f"{title} tests across panels"))
    # the module's own files must all be new; shared parent __init__.py files are only added if missing
    own = [p for p in files if name in p.parts or p.stem == name]
    if clash := [p for p in own if p.exists()]:
        raise ScaffoldError("already exists: " + ", ".join(p.relative_to(base).as_posix() for p in clash))
    files = {p: c for p, c in files.items() if not p.exists()}
    pyproject = (base / "pyproject.toml").read_text(encoding="utf-8")
    if _MARKERS_ANCHOR not in pyproject:
        raise ScaffoldError("pyproject.toml has no '# modules (new-module adds its marker here)' line")
    return ModulePlan(base, name, chosen, files, f'    "{name}: {title} module",\n')


def write_module(plan: ModulePlan) -> None:
    """Write every file, or none: on any error (a OneDrive lock, no permission, disk full) all
    files and folders made so far are removed and pyproject.toml is restored, so a retry works."""
    pyproject = plan.root / "pyproject.toml"
    original = pyproject.read_text(encoding="utf-8")
    made_files: list[Path] = []
    made_dirs: list[Path] = []
    try:
        for path, content in plan.files.items():
            for folder in reversed([path.parent, *path.parent.parents]):
                if not folder.exists():
                    folder.mkdir()
                    made_dirs.append(folder)
            made_files.append(path)  # before writing: a write that fails half way leaves a file
            path.write_text(content, encoding="utf-8")
        pyproject.write_text(
            original.replace(_MARKERS_ANCHOR, _MARKERS_ANCHOR + plan.marker, 1), encoding="utf-8"
        )
    except OSError as exc:
        left = _undo(made_files, made_dirs, pyproject, original)
        note = (
            f"; could not remove: {', '.join(p.as_posix() for p in left)}" if left else "; nothing was left"
        )
        raise ScaffoldError(f"writing the module failed ({exc}){note}") from exc


def _undo(files: list[Path], dirs: list[Path], pyproject: Path, original: str) -> list[Path]:
    left: list[Path] = []
    for path in [*reversed(files), *reversed(dirs)]:
        if not path.exists():  # its write failed before the file was made
            continue
        try:
            path.unlink() if path.is_file() else path.rmdir()
        except OSError:
            left.append(path)
    try:
        if pyproject.read_text(encoding="utf-8") != original:
            pyproject.write_text(original, encoding="utf-8")
    except OSError:
        left.append(pyproject)
    return left


def _doc(text: str) -> str:
    return f'"""{text}"""\n'


def _test_package(base: Path, parts: tuple[str, ...], what: str) -> dict[Path, str]:
    """tests/<parts>/__init__.py plus any missing parent __init__.py (unique test module names)."""
    out: dict[Path, str] = {}
    folder = base / "tests"
    for part in parts:
        folder /= part
        init = folder / "__init__.py"
        if not init.exists():
            out[init] = _doc(what if part == parts[-1] else f"{part} tests.")
    return out


def _module_yaml(base: Path, name: str, panels: tuple[str, ...]) -> str:
    text = (base / "config" / "modules" / "_template.yaml").read_text(encoding="utf-8")
    text = text.replace("module: <module>       # must equal the file name", f"module: {name}")
    text = text.replace("enabled: true", "enabled: false        # true once it has scripts")
    text = text.replace("panels: [admin, vendor]", f"panels: [{', '.join(panels)}]")
    if f"module: {name}" not in text:
        raise ScaffoldError("config/modules/_template.yaml changed: update the new-module generator")
    head = "# Copy to config/modules/<module>.yaml: the SETTINGS of one module (no test cases, no secrets).\n"
    return text.replace(
        head,
        f"# Settings of the {name} module (created by new-module). Rules: config-reference.md\n",
    )


def _module_doc(base: Path, name: str, panels: tuple[str, ...]) -> str:
    text = (base / "docs" / "04-modules" / "_template.md").read_text(encoding="utf-8")
    text = text.replace("# Module: <name>", f"# Module: {name}")
    text = text.replace("Panels: admin / vendor", f"Panels: {' + '.join(panels)}")
    bible = f"knowledge/bible/{name}.md"
    return text.replace(
        "## 1. What this module covers\n",
        f"## 1. What this module covers\n<Background: `{bible}` (D-53); rules count once approved.>\n",
    )


def _bugs(args: argparse.Namespace) -> int:
    """The open app bugs from the bug register (D-58), and running their tests again: a run that
    finds one again keeps it open, a pass marks it fixed (when the run's report is recorded)."""
    from sgauto.core import BugRegister, ExitCode, TestLayer, settings  # noqa: PLC0415 - fast --help

    cfg = settings()
    for kind, value, known in (("module", args.module, cfg.modules), ("panel", args.panel, cfg.panels)):
        if value is not None and value not in known:  # a typo must never read as "no open bugs"
            print(f"bugs: unknown {kind} '{value}' (known: {', '.join(sorted(known))})")
            return int(ExitCode.STAGE_FAILURE)
    register = BugRegister(cfg.root_dir / cfg.root.defaults.reporting.bugs_dir)
    layer = TestLayer(args.layer) if args.layer else None
    found = register.open(module=args.module, panel=args.panel, layer=layer)
    if not found:
        print("no open bugs" + "".join(f" {k}={v}" for k, v in vars(args).items() if k in _BUG_FILTERS and v))
        return int(ExitCode.OK)
    for bug in found:
        print(f"[{bug.module or '-'}] {bug.test_id}  ({bug.summary})")
    print(f"{len(found)} open bug(s); details for developers: {register.page}")
    if not args.rerun:
        return int(ExitCode.OK)
    nodes = list(dict.fromkeys(b.node for b in found))  # a function with several bugs runs once
    gone = [n for n in nodes if not _runnable(cfg.root_dir, n)]
    for node in gone:  # pytest would stop at it and run none of the others
        print(f"cannot run {node}: its test was moved, renamed or deleted (the bug stays open: check it)")
    if not (nodes := [n for n in nodes if n not in gone]):
        return int(ExitCode.STAGE_FAILURE)
    command = [sys.executable, "-m", "pytest", *nodes]
    code = subprocess.run(command, cwd=cfg.root_dir, check=False).returncode  # ids are repo-relative
    return code or (int(ExitCode.STAGE_FAILURE) if gone else code)  # a test gone is never green


def _runnable(root: Path, node: str) -> bool:
    """Does the node's file still hold its class / function (`file::Class::test[case]`)?"""
    file, *names = node.split("::")
    path = root / file
    if not path.is_file() or not names:
        return False
    body: list[ast.stmt] = ast.parse(path.read_text(encoding="utf-8")).body
    for name in (*names[:-1], names[-1].split("[", 1)[0]):
        found = next(
            (n for n in body if isinstance(n, ast.ClassDef | ast.FunctionDef) and n.name == name), None
        )
        if found is None:
            return False
        body = found.body
    return True


_BUG_FILTERS = ("module", "panel", "layer")

BUILT: dict[str, Callable[[argparse.Namespace], int]] = {
    "doctor": _doctor,
    "new-module": _new_module,
    "bugs": _bugs,
}
