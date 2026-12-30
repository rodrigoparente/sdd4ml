"""Command-line interface for sdd4ml."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sdd4ml import __version__
from sdd4ml.adapters import ADAPTERS, HarnessAdapter
from sdd4ml.scaffold import (
    ActionResult,
    DoctorReport,
    ScaffoldError,
    doctor_project,
    init_project,
    update_project,
)

_MAX_CHANGED_PREVIEW = 15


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


def _resolve_init_tool(args: argparse.Namespace) -> tuple[str | None, str | None]:
    pos_tool: str | None = args.tool
    flag_tool: str | None = args.tool_flag
    if pos_tool and flag_tool and pos_tool != flag_tool:
        return (None, f"Conflicting tool arguments: '{pos_tool}' and '--tool {flag_tool}'.")
    tool = pos_tool or flag_tool or _prompt_for_tool()
    if not tool:
        return (
            None,
            "harness tool is required in non-interactive mode "
            "(run `sdd4ml init claude` or `sdd4ml init agy`).",
        )
    if tool not in ADAPTERS:
        return (
            None,
            f"unsupported tool '{tool}'. Choose one of: {', '.join(sorted(ADAPTERS))}.",
        )
    return (tool, None)


def _format_counts(result: ActionResult) -> str:
    return (
        f"created={len(result.created)} updated={len(result.updated)} "
        f"removed={len(result.removed)} skipped={len(result.skipped)}"
    )


def _summarize_root_files(result: ActionResult) -> str:
    items: list[str] = []
    for name in sorted(p for p in result.created if "/" not in p):
        items.append(name)
    for name in sorted(p for p in result.updated if "/" not in p):
        items.append(f"{name} (updated)")
    for name in sorted(p for p in result.skipped if "/" not in p):
        items.append(f"{name} (kept)")
    return ", ".join(items) if items else "none"


def _summarize_framework(result: ActionResult, adapter: HarnessAdapter) -> str:
    prefix = f"{result.agent_dir}/"
    all_paths = [*result.created, *result.updated, *result.skipped]
    rels = [p.removeprefix(prefix) for p in all_paths if p.startswith(prefix)]
    skills = {r.split("/", 2)[1] for r in rels if r.startswith("skills/") and r.count("/") >= 2}
    cards = [r for r in rels if r.startswith("playbook/references/") and r.endswith(".md")]
    hooks = [r for r in rels if r.startswith("hooks/") and r.endswith(".py")]
    tools = [r for r in rels if r.startswith("tools/") and r.endswith(".py")]
    cfg_name = Path(adapter.hook_config_rel).name
    return (
        f"{result.agent_dir}/ ({len(skills)} skills, {len(cards)} playbook cards, "
        f"{len(hooks)} hooks, {len(tools)} tools, {cfg_name})"
    )


def _print_verbose_files(result: ActionResult) -> None:
    groups = (
        ("Created", "+", result.created),
        ("Updated", "~", result.updated),
        ("Removed", "-", result.removed),
        ("Skipped", "=", result.skipped),
    )
    for label, marker, paths in groups:
        if not paths:
            continue
        print(f"  {label}:")
        for path in sorted(paths):
            print(f"    {marker} {path}")


def _print_changed_preview(result: ActionResult) -> None:
    changed: list[tuple[str, str]] = [
        *[("+", p) for p in sorted(result.created)],
        *[("~", p) for p in sorted(result.updated)],
        *[("-", p) for p in sorted(result.removed)],
    ]
    for marker, path in changed[:_MAX_CHANGED_PREVIEW]:
        print(f"  {marker} {path}")
    extra = len(changed) - _MAX_CHANGED_PREVIEW
    if extra > 0:
        print(f"  ... +{extra} more; pass --verbose to list all")


def _print_messages(result: ActionResult) -> None:
    for warning in result.warnings:
        print(f"WARNING: {warning}")
    for error in result.errors:
        print(f"ERROR: {error}", file=sys.stderr)


def _print_init_result(result: ActionResult, *, raw_path: str, synced: bool, verbose: bool) -> None:
    adapter = ADAPTERS[result.tool]
    print(f"Initialized sdd4ml workspace for {adapter.display_name} ({result.agent_dir}/)")
    print(f"  Root files:  {_summarize_root_files(result)}")
    print(f"  Framework:   {_summarize_framework(result, adapter)}")
    print(f"  Environment: {'; '.join(result.env_status)}")
    print(f"  Summary:     {_format_counts(result)}")
    if verbose:
        _print_verbose_files(result)
    _print_messages(result)
    if result.errors:
        return
    print()
    print("Next steps:")
    if raw_path == ".":
        print(
            f"  1. Open this repo in {adapter.display_name} and start in plain language "
            "or with /brainstorm, /spec, /code"
        )
    else:
        print(
            f"  1. cd {raw_path} and open it in {adapter.display_name} "
            "(start in plain language or with /brainstorm, /spec, /code)"
        )
    if synced:
        print("  2. Launch notebooks with: uv run jupyter lab")
    else:
        print(
            "  2. Run `uv sync` (and `uv run --no-sync nbstripout --install "
            "--attributes .gitattributes`), then `uv run jupyter lab`"
        )


def _print_update_result(result: ActionResult, *, verbose: bool) -> None:
    adapter = ADAPTERS[result.tool]
    print(f"Updated sdd4ml workspace for {adapter.display_name} ({result.agent_dir}/)")
    has_changes = bool(result.created or result.updated or result.removed)
    if not has_changes and not verbose:
        print(f"  Already up to date ({len(result.skipped)} managed files checked).")
    else:
        print(f"  Summary:     {_format_counts(result)}")
        if verbose:
            _print_verbose_files(result)
        else:
            _print_changed_preview(result)
    _print_messages(result)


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
    p_init.add_argument(
        "tool",
        nargs="?",
        choices=tool_choices,
        help="Agent harness to install (one per repository). Prompts if omitted.",
    )
    p_init.add_argument("path", nargs="?", default=".", help="Target directory (default: .)")
    p_init.add_argument(
        "--tool",
        dest="tool_flag",
        choices=tool_choices,
        help=argparse.SUPPRESS,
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
    p_init.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Show every created, updated, removed, and skipped file.",
    )

    p_update = sub.add_parser(
        "update",
        help="Refresh managed harness files and instructions block (CLAUDE.md / AGENTS.md).",
    )
    p_update.add_argument("path", nargs="?", default=".", help="Target directory (default: .)")
    p_update.add_argument(
        "--force",
        action="store_true",
        help="Overwrite locally modified managed files and instructions block.",
    )
    p_update.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Show every created, updated, removed, and skipped file.",
    )

    p_doctor = sub.add_parser("doctor", help="Check repository harness and DS tooling health.")
    p_doctor.add_argument("path", nargs="?", default=".", help="Target directory (default: .)")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    target = Path(args.path)

    if args.command == "init":
        tool, err = _resolve_init_tool(args)
        if err or tool is None:
            print(f"Error: {err}", file=sys.stderr)
            return 2
        on_status = None if args.no_sync else (lambda msg: print(msg, flush=True))
        try:
            res = init_project(
                target,
                tool,
                project_name=args.name,
                sync=not args.no_sync,
                force=args.force,
                on_status=on_status,
            )
        except (ScaffoldError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        _print_init_result(res, raw_path=args.path, synced=not args.no_sync, verbose=args.verbose)
        return 1 if res.errors else 0

    if args.command == "update":
        try:
            res = update_project(target, force=args.force)
        except (ScaffoldError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        _print_update_result(res, verbose=args.verbose)
        return 1 if res.errors else 0

    if args.command == "doctor":
        report = doctor_project(target)
        _print_doctor_report(report)
        return 0 if report.healthy else 1

    parser.error(f"Unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
