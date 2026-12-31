"""Command-line interface for sdd4ml."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sdd4ml import __version__
from sdd4ml.adapters import ADAPTERS, HarnessAdapter
from sdd4ml.audit import AuditSummary, write_audit
from sdd4ml.scaffold import (
    ActionResult,
    ScaffoldError,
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


def _resolve_init_tool(tool_arg: str | None) -> tuple[str | None, str | None]:
    tool = tool_arg or _prompt_for_tool()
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
        print(f"  ... +{extra} more")


def _print_warnings(result: ActionResult) -> None:
    for warning in result.warnings:
        print(f"WARNING: {warning}")


def _print_init_result(result: ActionResult) -> None:
    adapter = ADAPTERS[result.tool]
    print(f"Initialized sdd4ml workspace for {adapter.display_name} ({result.agent_dir}/)")
    print(f"  Root files:  {_summarize_root_files(result)}")
    print(f"  Framework:   {_summarize_framework(result, adapter)}")
    print(f"  Environment: {'; '.join(result.env_status)}")
    print(f"  Summary:     {_format_counts(result)}")
    _print_warnings(result)
    print()
    print("Next steps:")
    print(
        f"  1. Open this repo in {adapter.display_name} and start in plain language "
        "or with /brainstorm, /spec, /code"
    )
    print("  2. Launch notebooks with: uv run jupyter lab")


def _print_update_result(result: ActionResult) -> None:
    adapter = ADAPTERS[result.tool]
    print(f"Updated sdd4ml workspace for {adapter.display_name} ({result.agent_dir}/)")
    has_changes = bool(result.created or result.updated or result.removed)
    if not has_changes:
        print(f"  Already up to date ({len(result.skipped)} managed files checked).")
    else:
        print(f"  Summary:     {_format_counts(result)}")
        _print_changed_preview(result)
    _print_warnings(result)


def _print_audit_result(summary: AuditSummary, out_path: Path) -> None:
    specs_total = sum(summary.spec_counts.values())
    spec_parts = ", ".join(f"{k}={v}" for k, v in sorted(summary.spec_counts.items())) or "none"
    print(f"Audited {summary.project_name} ({summary.target_path})")
    print(f"  Harness:     {summary.harness} ({summary.sdd4ml_version})")
    print(f"  Specs:       {specs_total} ({spec_parts}; stale drafts={summary.stale_drafts})")
    print(
        f"  Notebooks:   {summary.notebook_count} "
        f"(orphans={summary.orphan_notebooks}, errors={summary.notebook_errors}, "
        f"warnings={summary.notebook_warnings})"
    )
    print(
        f"  Docs/Code:   {summary.src_file_count} src files ({summary.src_warnings} AST warnings), "
        f"{summary.report_count} reports, {summary.deck_count} decks ({summary.deck_warnings} warnings)"
    )
    if summary.git_commits:
        print(
            f"  Git:         {summary.git_commits} commits scanned "
            f"({summary.git_bypass_commits} code-without-spec)"
        )
    print(f"  Wrote:       {out_path}")
    print(f'Next step: open Claude Code or Antigravity and ask: "Analyze {out_path}"')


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

    sub.add_parser(
        "update",
        help="Refresh managed harness files and instructions (CLAUDE.md / AGENTS.md).",
    )

    p_audit = sub.add_parser(
        "audit",
        help="Generate a self-contained Markdown audit dossier for a DS project.",
    )
    p_audit.add_argument(
        "path",
        nargs="?",
        default=None,
        help="Project directory to audit (defaults to current directory).",
    )
    p_audit.add_argument(
        "-o",
        "--out",
        default=None,
        help="Output Markdown path (defaults to <path>/.sdd4ml-audit.md).",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    target = Path.cwd()

    if args.command == "init":
        tool, err = _resolve_init_tool(args.tool)
        if err or tool is None:
            print(f"Error: {err}", file=sys.stderr)
            return 2
        try:
            res = init_project(
                target,
                tool,
                on_status=lambda msg: print(msg, flush=True),
            )
        except (ScaffoldError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        _print_init_result(res)
        return 0

    if args.command == "update":
        try:
            res = update_project(target)
        except (ScaffoldError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        _print_update_result(res)
        return 0

    if args.command == "audit":
        audit_target = Path(args.path) if args.path else target
        out_path = Path(args.out) if args.out else None
        try:
            report, dest = write_audit(audit_target, out_path)
        except (FileNotFoundError, OSError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        _print_audit_result(report.summary, dest)
        return 0

    parser.error(f"Unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
