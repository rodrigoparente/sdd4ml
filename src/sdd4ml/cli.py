"""Command-line interface for sdd4ml."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sdd4ml import __version__
from sdd4ml.adapters import ADAPTERS
from sdd4ml.scaffold import (
    ActionResult,
    DoctorReport,
    ScaffoldError,
    doctor_project,
    init_project,
    update_project,
)


def _prompt_for_tool() -> str | None:
    if not sys.stdin.isatty():
        return None
    prompt = "Choose harness — [1] claude (Claude Code), [2] agy (Antigravity): "
    try:
        answer = input(prompt).strip().lower()
    except EOFError:
        return None
    if answer in ("1", "claude"):
        return "claude"
    if answer in ("2", "agy"):
        return "agy"
    return answer or None


def _print_action_result(heading: str, result: ActionResult) -> None:
    print(f"{heading} ({result.tool} -> {result.agent_dir}/)")
    print(
        f"  created={len(result.created)} updated={len(result.updated)} "
        f"removed={len(result.removed)} skipped={len(result.skipped)}"
    )
    for warning in result.warnings:
        print(f"WARNING: {warning}")
    for error in result.errors:
        print(f"ERROR: {error}", file=sys.stderr)


def _print_doctor_report(report: DoctorReport) -> None:
    label = report.tool or "unknown"
    print(f"sdd4ml doctor ({label})")
    for line in report.ok:
        print(f"  OK: {line}")
    for line in report.warnings:
        print(f"  WARNING: {line}")
    for line in report.errors:
        print(f"  ERROR: {line}", file=sys.stderr)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sdd4ml",
        description="Scaffold and maintain spec-driven DS/ML agent workflows (single harness per repo).",
    )
    parser.add_argument("--version", action="version", version=f"sdd4ml {__version__}")

    sub = parser.add_subparsers(dest="command", required=True)
    tool_choices = tuple(sorted(ADAPTERS))

    p_init = sub.add_parser("init", help="Initialize a DS project for one harness.")
    p_init.add_argument("path", nargs="?", default=".", help="Target directory (default: .)")
    p_init.add_argument(
        "--tool",
        choices=tool_choices,
        help="Agent harness to install (one per repository).",
    )
    p_init.add_argument(
        "--name",
        help="Project name for generated pyproject.toml (default: directory name).",
    )
    p_init.add_argument(
        "--no-sync",
        action="store_true",
        help="Skip running `uv sync` and `nbstripout --install`.",
    )
    p_init.add_argument(
        "--force",
        action="store_true",
        help="Overwrite existing managed files for the same harness.",
    )

    p_update = sub.add_parser("update", help="Refresh managed harness files and AGENTS.md block.")
    p_update.add_argument("path", nargs="?", default=".", help="Target directory (default: .)")
    p_update.add_argument(
        "--force",
        action="store_true",
        help="Overwrite locally modified managed files and AGENTS.md block.",
    )

    p_doctor = sub.add_parser("doctor", help="Check repository harness and DS tooling health.")
    p_doctor.add_argument("path", nargs="?", default=".", help="Target directory (default: .)")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    target = Path(args.path)

    if args.command == "init":
        tool = args.tool or _prompt_for_tool()
        if not tool:
            print(
                "Error: --tool is required in non-interactive mode "
                f"(choose one of: {', '.join(sorted(ADAPTERS))}).",
                file=sys.stderr,
            )
            return 2
        if tool not in ADAPTERS:
            print(
                f"Error: unsupported tool '{tool}'. Choose one of: {', '.join(sorted(ADAPTERS))}.",
                file=sys.stderr,
            )
            return 2
        try:
            res = init_project(
                target,
                tool,
                project_name=args.name,
                sync=not args.no_sync,
                force=args.force,
            )
        except (ScaffoldError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        _print_action_result("Initialized sdd4ml workspace", res)
        return 1 if res.errors else 0

    if args.command == "update":
        try:
            res = update_project(target, force=args.force)
        except (ScaffoldError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        _print_action_result("Updated sdd4ml workspace", res)
        return 1 if res.errors else 0

    if args.command == "doctor":
        report = doctor_project(target)
        _print_doctor_report(report)
        return 0 if report.healthy else 1

    parser.error(f"Unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
