"""Run the import-linter contracts from pyproject.toml on a laptop where Windows Smart App Control
blocks import-linter 2.x (its `grimp` Rust module).

Uses a pure-Python import-linter 1.10 / grimp 2.5 in a separate environment (`.venv-lint`, git-ignored)
and translates the contracts for it: a layer group "a | b | c" (siblings) becomes one layers contract
per sibling plus an independence contract for the group, which checks the same rules.
Jenkins/Docker run the real `lint-imports`; this is only the laptop stand-in.

One-time setup:
    python -m venv .venv-lint
    .venv-lint\\Scripts\\python -m pip install "grimp<3" "import-linter<1.12"
Run:
    .venv-lint\\Scripts\\python scripts\\lint_imports_laptop.py
"""

from __future__ import annotations

import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _ini_value(value: object) -> str:
    if isinstance(value, list):
        return "\n" + "\n".join(f"    {v}" for v in value)
    if isinstance(value, bool):
        return "True" if value else "False"
    return str(value)


def _section(key: str, contract: dict[str, object]) -> str:
    lines = [f"[importlinter:contract:{key}]"]
    lines += [f"{name} = {_ini_value(value)}" for name, value in contract.items()]
    return "\n".join(lines) + "\n"


def translate(config: dict[str, object]) -> str:
    """The [tool.importlinter] table as an import-linter 1.x INI file."""
    settings = {k: v for k, v in config.items() if k != "contracts"}
    out = ["[importlinter]\n" + "\n".join(f"{k} = {_ini_value(v)}" for k, v in settings.items()) + "\n"]
    contracts: list[dict[str, object]] = config["contracts"]  # type: ignore[assignment]
    for n, contract in enumerate(contracts):
        layers = contract.get("layers")
        groups = [layer for layer in layers if "|" in layer] if isinstance(layers, list) else []
        if not groups:
            out.append(_section(f"c{n}", contract))
            continue
        if len(groups) > 1:
            raise SystemExit(f"contract '{contract['name']}': only one sibling group is supported")
        siblings = [s.strip() for s in groups[0].split("|")]
        for i, sibling in enumerate(siblings):
            single = [sibling if layer == groups[0] else layer for layer in layers]  # type: ignore[union-attr]
            out.append(
                _section(
                    f"c{n}s{i}", {**contract, "name": f"{contract['name']} ({sibling})", "layers": single}
                )
            )
        independent = {
            "name": f"{contract['name']} (siblings independent)",
            "type": "independence",
            "modules": siblings,
        }
        out.append(_section(f"c{n}i", independent))
    return "\n".join(out)


def main() -> int:
    try:
        from importlinter.cli import lint_imports  # noqa: PLC0415 - only in .venv-lint
    except ImportError:
        print("import-linter not found: run this with .venv-lint (see the docstring)", file=sys.stderr)
        return 2
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["importlinter"]
    sys.path.insert(0, str(ROOT / "src"))
    with tempfile.TemporaryDirectory() as folder:
        ini = Path(folder) / ".importlinter"
        ini.write_text(translate(config), encoding="utf-8")
        return int(lint_imports(config_filename=str(ini)))


if __name__ == "__main__":
    sys.exit(main())
