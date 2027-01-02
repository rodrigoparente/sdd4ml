#!/usr/bin/env python3
"""PreToolUse hook: blocks coding agents from accessing secrets or raw .ipynb files."""

from __future__ import annotations

import re
import shlex
import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
_AGENT_DIR = Path(__file__).resolve().parents[1].name
_INSTRUCTIONS_FILE = "CLAUDE.md" if _AGENT_DIR == ".claude" else "AGENTS.md"
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
from common import (  # noqa: E402
    SPEC_FILE_RE,
    HookContext,
    emit_pre_tool_decision,
    parse_format_arg,
    parse_payload,
    parse_spec_status,
)

ALLOWED_ENV_TEMPLATES = {".env.example", ".env.template"}
_ALLOWED_ENV_GLOB_RE = re.compile(r"^(?:\*\*/)?\.env\.(?:example|template)$")
_SHELL_SEP_RE = re.compile(r"&&|\|\||[;|\n]")
_DESTRUCTIVE_GIT_PATTERNS = (
    (
        re.compile(
            r"\bgit\s+(?:-\S+\s+)*push\b[^\n;|&]*(?:\s--force(?![-\w])\b|\s-[a-zA-Z]*f[a-zA-Z]*\b)"
        ),
        "git push --force",
    ),
    (re.compile(r"\bgit\s+(?:-\S+\s+)*reset\b[^\n;|&]*\s--hard\b"), "git reset --hard"),
    (
        re.compile(r"\bgit\s+(?:-\S+\s+)*clean\b[^\n;|&]*(?:\s--force\b|\s-[a-zA-Z]*f[a-zA-Z]*\b)"),
        "git clean -f",
    ),
)
_SSH_CMD_RE = re.compile(r"(?:~|\$HOME|\$\{HOME\}|/)\.ssh(?:/|\b)")
_ENV_TOKEN_RE = re.compile(r"(?:^|[\s\"'=/])(\.env[^\s\"'`;|&<>()]*)")
_NB_CMD_RE = re.compile(r"notebooks/[^\s\"'`;|&<>()]*\.ipynb\b", re.IGNORECASE)
_ALLOWED_NB_TOOL_RE = re.compile(r"\b(?:nb_summary\.py|jupytext|nbstripout|jupyter|git)\b")
_DANGEROUS_RM_TARGETS = frozenset(
    {
        "/",
        "/*",
        "~",
        "~/*",
        "$HOME",
        "${HOME}",
        ".",
        "..",
        "*",
        ".git",
        "specs",
        "src",
        "data",
        "models",
        "notebooks",
    }
)
_WRITE_TOOLS = frozenset(
    {
        "Edit",
        "Write",
        "edit_file",
        "write_file",
        "write_to_file",
        "replace_file_content",
        "multi_replace_file_content",
    }
)


def _is_secret_env(name: str) -> bool:
    low = name.lower()
    return low.startswith(".env") and low not in ALLOWED_ENV_TEMPLATES


def _has_secret_env_part(path: Path) -> str | None:
    for part in path.parts:
        if _is_secret_env(part):
            return part
    return None


def _is_blocked_glob(glob_pattern: str) -> str | None:
    low = glob_pattern.lower().strip()
    if ".env" in low and not _ALLOWED_ENV_GLOB_RE.match(low):
        return f"Blocked glob pattern targeting secret files: {glob_pattern} (per {_INSTRUCTIONS_FILE})."
    if ".ipynb" in low:
        return (
            f"Blocked glob pattern targeting raw notebooks: {glob_pattern}. "
            "Search notebooks/py/ or inspect outputs via nb_summary.py."
        )
    return None


def _is_blocked_notebook_path(rel: str, *, is_dir: bool = False) -> bool:
    rel_low = rel.lower().rstrip("/")
    if not rel_low:
        return False
    if rel_low.startswith("notebooks/") and rel_low.endswith(".ipynb"):
        return True
    if rel_low == "notebooks":
        return True
    # Block non-`py` subdirectories under `notebooks/` (allow `notebooks/py` and `notebooks/py/...`).
    if rel_low.startswith("notebooks/") and not (
        rel_low == "notebooks/py" or rel_low.startswith("notebooks/py/")
    ):
        return is_dir or Path(rel_low).suffix == ""
    return False


def _blocked_glob_reason(raw_tool_input: dict[str, object]) -> str:
    patterns: list[str] = []
    for key in ("glob", "pattern", "Pattern"):
        pat = raw_tool_input.get(key)
        if isinstance(pat, str):
            patterns.append(pat)
    includes = raw_tool_input.get("Includes")
    if isinstance(includes, list):
        patterns.extend(pat for pat in includes if isinstance(pat, str))
    for pat in patterns:
        if reason := _is_blocked_glob(pat):
            return reason
    return ""


def _split_shell_segments(command: str) -> list[str]:
    return [seg.strip() for seg in _SHELL_SEP_RE.split(command) if seg.strip()]


def _blocked_destructive_git(command: str) -> str:
    for pattern, label in _DESTRUCTIVE_GIT_PATTERNS:
        if pattern.search(command):
            return f"Blocked destructive git command ({label}) (per {_INSTRUCTIONS_FILE})."
    return ""


def _parse_rm_call(segment: str) -> tuple[bool, bool, list[str]]:
    try:
        tokens = shlex.split(segment)
    except ValueError:
        tokens = segment.split()
    idx = 0
    while idx < len(tokens) and "=" in tokens[idx] and not tokens[idx].startswith("-"):
        idx += 1
    if idx >= len(tokens) or tokens[idx] != "rm":
        return False, False, []
    recursive = force = end_opts = False
    targets: list[str] = []
    for tok in tokens[idx + 1 :]:
        if not end_opts and tok == "--":
            end_opts = True
        elif not end_opts and tok.startswith("--"):
            recursive = recursive or tok == "--recursive"
            force = force or tok == "--force"
        elif not end_opts and tok.startswith("-") and len(tok) > 1:
            flags = tok[1:]
            recursive = recursive or "r" in flags or "R" in flags
            force = force or "f" in flags
        else:
            targets.append(tok)
    return recursive, force, targets


def _blocked_rm_segment(segment: str) -> str:
    recursive, force, targets = _parse_rm_call(segment)
    if not (recursive and force):
        return ""
    for raw in targets:
        norm = raw if raw == "/" else raw.rstrip("/")
        if norm in _DANGEROUS_RM_TARGETS:
            return f"Blocked destructive command `rm -rf {raw}` (per {_INSTRUCTIONS_FILE})."
    return ""


def _blocked_env_in_command(command: str) -> str:
    for match in _ENV_TOKEN_RE.findall(command):
        name = Path(match).name
        if _is_secret_env(name):
            return f"Blocked shell access to secret file {name} (per {_INSTRUCTIONS_FILE})."
    return ""


def _blocked_notebook_in_segment(segment: str) -> str:
    if not _NB_CMD_RE.search(segment):
        return ""
    low = _NB_CMD_RE.sub(" ", segment).lower()
    if _ALLOWED_NB_TOOL_RE.search(low):
        return ""
    return (
        "Blocked direct shell access to raw notebook (.ipynb). "
        f"Edit notebooks/py/<NN-name>.py or inspect outputs via {_AGENT_DIR}/tools/nb_summary.py."
    )


def _blocked_command_reason(command: str) -> str:
    if not command.strip():
        return ""
    if reason := _blocked_destructive_git(command):
        return reason
    if _SSH_CMD_RE.search(command):
        return f"Blocked shell access to ~/.ssh (per {_INSTRUCTIONS_FILE})."
    if reason := _blocked_env_in_command(command):
        return reason
    for seg in _split_shell_segments(command):
        if reason := _blocked_rm_segment(seg):
            return reason
        if reason := _blocked_notebook_in_segment(seg):
            return reason
    return ""


def _blocked_done_spec_reason(ctx: HookContext) -> str:
    if ctx.tool_name not in _WRITE_TOOLS:
        return ""
    rel = ctx.rel_path() or ctx.raw_rel_path()
    if not (rel.startswith("specs/") and SPEC_FILE_RE.match(Path(rel).name)):
        return ""
    abs_p = ctx.abs_path()
    if abs_p is None or not abs_p.is_file():
        return ""
    try:
        text = abs_p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""
    if parse_spec_status(text) == "done":
        return (
            f"Blocked edit to {rel}: Status: done specs are immutable (per {_INSTRUCTIONS_FILE}). "
            "Create a new numbered spec with `Builds on:` for follow-up work."
        )
    return ""


def denial_reason(ctx: HookContext) -> str:
    """Return a denial message if `ctx` targets a restricted path or pattern, else empty."""
    if ctx.parse_error:
        return "Blocked tool call: malformed PreToolUse hook payload."

    if reason := _blocked_command_reason(ctx.command):
        return reason

    if reason := _blocked_glob_reason(ctx.raw_tool_input):
        return reason

    raw_p = ctx.raw_path()
    abs_p = ctx.abs_path()
    if raw_p is None or abs_p is None:
        return ""

    if secret := _has_secret_env_part(raw_p) or _has_secret_env_part(abs_p):
        return f"Blocked access to secret file {secret} (per {_INSTRUCTIONS_FILE})."

    try:
        ssh_dir = (Path.home() / ".ssh").resolve()
    except RuntimeError:
        return "Blocked tool call: cannot resolve HOME to verify ~/.ssh restriction."
    if abs_p.is_relative_to(ssh_dir):
        return f"Blocked access to ~/.ssh (per {_INSTRUCTIONS_FILE})."

    is_dir = raw_p.is_dir() or abs_p.is_dir()
    for rel in (ctx.rel_path(), ctx.raw_rel_path()):
        if _is_blocked_notebook_path(rel, is_dir=is_dir):
            return (
                f"Blocked direct access to {rel}. Edit notebooks/py/<NN-name>.py "
                f"or inspect outputs via `uv run --no-sync python {_AGENT_DIR}/tools/nb_summary.py`."
            )
    if reason := _blocked_done_spec_reason(ctx):
        return reason
    return ""


def main(argv: list[str] | None = None) -> None:
    fmt = parse_format_arg(argv)
    ctx = parse_payload(fmt)
    emit_pre_tool_decision(denial_reason(ctx), fmt=fmt)


if __name__ == "__main__":
    main()
