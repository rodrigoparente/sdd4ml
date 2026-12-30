"""Harness adapter definitions for supported AI coding agents."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class HarnessAdapter:
    name: str
    display_name: str
    agent_dir: str
    hook_config_rel: str
    hook_config_template: str
    extra_root_files: tuple[tuple[str, str], ...]
    gitignore_lines: tuple[str, ...]
    detection_markers: tuple[str, ...]


ADAPTERS: dict[str, HarnessAdapter] = {
    "claude": HarnessAdapter(
        name="claude",
        display_name="Claude Code",
        agent_dir=".claude",
        hook_config_rel=".claude/settings.json",
        hook_config_template="claude_settings.json.tmpl",
        extra_root_files=(("CLAUDE.md", "CLAUDE.md.tmpl"),),
        gitignore_lines=(".claude/settings.local.json", "CLAUDE.local.md"),
        detection_markers=(
            ".claude/settings.json",
            ".claude/skills",
            ".claude/hooks",
            "CLAUDE.md",
        ),
    ),
    "agy": HarnessAdapter(
        name="agy",
        display_name="Antigravity (agy)",
        agent_dir=".agents",
        hook_config_rel=".agents/hooks.json",
        hook_config_template="agy_hooks.json.tmpl",
        extra_root_files=(),
        gitignore_lines=(),
        detection_markers=(
            ".agents/hooks.json",
            ".agents/skills",
            ".agents/hooks",
        ),
    ),
}


def get_adapter(name: str) -> HarnessAdapter:
    """Return the adapter matching `name`, or raise ValueError listing supported tools."""
    key = name.strip().lower()
    if key not in ADAPTERS:
        supported = ", ".join(sorted(ADAPTERS))
        raise ValueError(f"Unsupported tool '{name}'. Supported tools: {supported}.")
    return ADAPTERS[key]
