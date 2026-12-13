"""One command for laptops, Jenkins and the TCMS runner.

The command surface is fixed now so Jenkinsfiles and TCMS can rely on it. Commands not built yet
exit with code 2 and say which phase builds them (docs/01-overview/roadmap.md).
"""

from __future__ import annotations

import argparse
from importlib.metadata import version

EXIT_STAGE_FAILURE = 2

PLANNED: dict[str, tuple[str, str]] = {
    "run": ("Phase 2", "Run a suite or TCMS case ids through the orchestrator."),
    "runner": ("Phase 3", "Live TCMS runner: poll TCMS for jobs and run them headed on this machine."),
    "doctor": ("Phase 0b", "Check .env keys (names only), hosts, DB read-only, browsers installed."),
    "new-module": ("Phase 1", "Create a module folder in every layer from templates/module/."),
    "tcms-sync": ("Phase 3", "Send the list of automated cases (@pytest.mark.tcms) to TCMS."),
    "agent": ("Phase 5", "Run the AI agent: heal, explore, visual, read, review."),
    "load": ("Phase 6", "Run a Locust load profile."),
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sgauto", description="ShipGlobal agentic automation")
    parser.add_argument("--version", action="store_true", help="print the framework version")
    sub = parser.add_subparsers(dest="command")

    run = sub.add_parser("run", help=PLANNED["run"][1])
    run.add_argument("--suite")
    run.add_argument("--cases", help="comma list of TCMS case ids")
    run.add_argument("--module", default="all")
    run.add_argument("--panel", choices=["admin", "vendor", "all"], default="all")
    run.add_argument("--browser", default="chromium")
    run.add_argument("--headed", action="store_true")
    run.add_argument("--setup", choices=["ui", "api"], help="override config/setup.yaml")
    run.add_argument("--shard", help="e.g. 1/4")
    run.add_argument("--agent", action="store_true")
    run.add_argument("--env-file", help="path to a .env file (Jenkins secret file)")

    runner = sub.add_parser("runner", help=PLANNED["runner"][1])
    runner.add_argument("--env-file")

    sub.add_parser("doctor", help=PLANNED["doctor"][1]).add_argument("--env-file")
    sub.add_parser("new-module", help=PLANNED["new-module"][1]).add_argument("name")
    sub.add_parser("tcms-sync", help=PLANNED["tcms-sync"][1]).add_argument("--env-file")

    agent = sub.add_parser("agent", help=PLANNED["agent"][1])
    agent.add_argument("mode", choices=["run", "heal", "explore", "visual", "read", "review"])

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
    phase, what = PLANNED[args.command]
    print(f"'{args.command}' is not built yet ({phase}): {what}")
    return EXIT_STAGE_FAILURE
