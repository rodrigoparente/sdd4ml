"""Metadata and convention checks for bundled and rendered skills, playbook, and hooks."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from sdd4ml import scaffold

REPO_ROOT = Path(__file__).resolve().parents[1]
ASSETS_DIR = REPO_ROOT / "src" / "sdd4ml" / "assets"
SKILLS_DIR = ASSETS_DIR / "skills"
PLAYBOOK_DIR = ASSETS_DIR / "playbook"


def _parse_frontmatter(text: str) -> dict[str, str]:
    assert text.startswith("---\n"), "Missing YAML frontmatter opening"
    end = text.index("\n---\n", 4)
    block = text[4:end]
    out: dict[str, str] = {}
    for line in block.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip().strip('"')
    return out


EXPECTED_PLAYBOOK_CARDS = [
    "01-problem-framing.md",
    "02-data-audit.md",
    "03-data-preparation.md",
    "04-modeling.md",
    "05-evaluation-triage.md",
    "06-experimentation.md",
    "07-system-design.md",
    "08-reliability-delivery.md",
    "09-observability-maintenance.md",
]

STALE_TOKENS = (
    "crisp-ml",
    "ds-playbook",
    "data-detective",
    "ds-reviewer",
    "ds-hat.md",
    "mle-hat.md",
    "spec-template.md",
    ".claude/agents/",
    ".claude/skills/ml-playbook",
    ".agents/tests/",
    "AskUserQuestion",
    "`diagnose`",
    ".cursor/",
    "plans/",
    "plan-template.md",
)


def test_all_skills_frontmatter_and_description_length() -> None:
    skill_files = sorted(SKILLS_DIR.glob("*/SKILL.md"))
    assert {p.parent.name for p in skill_files} == set(scaffold.CORE_SKILLS)
    for path in skill_files:
        txt = path.read_text(encoding="utf-8")
        fm = _parse_frontmatter(txt)
        assert fm.get("name") == path.parent.name
        desc = fm.get("description", "")
        assert 10 < len(desc) <= 250, f"{path} description is {len(desc)} chars (>250)"
        assert ".cursor/" not in txt, f"Dead agent dir in {path}"
        if fm.get("user-invocable") != "false":
            headings = [line.strip() for line in txt.splitlines() if line.startswith("## ")]
            assert headings in (
                ["## Process", "## Handoff"],
                ["## Process", "## Standards", "## Handoff"],
            ), f"{path} has non-standard section headings: {headings}"


def test_ml_playbook_structure() -> None:
    playbook_readme = PLAYBOOK_DIR / "README.md"
    assert playbook_readme.is_file()
    assert not (SKILLS_DIR / "ml-playbook").exists()
    readme_txt = playbook_readme.read_text(encoding="utf-8")
    assert not readme_txt.startswith("---\n"), "Playbook README should not carry skill frontmatter"

    refs_dir = PLAYBOOK_DIR / "references"
    actual_refs = sorted(p.name for p in refs_dir.glob("*.md"))
    assert actual_refs == EXPECTED_PLAYBOOK_CARDS
    for ref_name in EXPECTED_PLAYBOOK_CARDS:
        assert ref_name in readme_txt, f"{ref_name} missing from playbook/README.md"
        card_text = (refs_dir / ref_name).read_text(encoding="utf-8")
        first_line = card_text.splitlines()[0]
        assert first_line.startswith(f"# {ref_name[:2]} — "), (
            f"{ref_name} title `{first_line}` does not match filename prefix"
        )
        for heading in ("## Key Questions", "## Standards & Traps", "## Spec & Checks"):
            assert heading in card_text, f"{ref_name} missing uniform heading `{heading}`"


def test_review_skill_runs_forked_readonly() -> None:
    review_path = SKILLS_DIR / "review" / "SKILL.md"
    txt = review_path.read_text(encoding="utf-8")
    fm = _parse_frontmatter(txt)
    assert fm.get("context") == "fork"
    assert fm.get("user-invocable") == "true"
    assert "read-only" in fm.get("description", "").lower()
    allowed = {t.strip() for t in fm.get("allowed-tools", "").split(",") if t.strip()}
    assert {"Read", "Grep", "Glob", "Bash"}.issubset(allowed)
    assert not ({"Edit", "Write", "NotebookEdit"} & allowed)


def test_skill_frontmatter_envelope_and_trigger_descriptions() -> None:
    for path in sorted(SKILLS_DIR.glob("*/SKILL.md")):
        fm = _parse_frontmatter(path.read_text(encoding="utf-8"))
        invocable = fm.get("user-invocable")
        assert invocable in {"true", "false"}, f"{path} missing explicit user-invocable flag"
        desc = fm.get("description", "")
        assert "Not for" in desc, f"{path} description missing 'Not for' boundary"
        if invocable == "true":
            assert fm.get("argument-hint"), f"{path} missing argument-hint"
            assert "Use " in desc, f"{path} description missing 'Use ' trigger"


def test_brainstorm_code_and_spec_assets_exist() -> None:
    brainstorm_dir = SKILLS_DIR / "brainstorm"
    assert {p.name for p in (brainstorm_dir / "references").glob("*.md")} == {"challenge.md"}
    assert not (brainstorm_dir / "assets").exists()
    assert "references/challenge.md" in (brainstorm_dir / "SKILL.md").read_text(encoding="utf-8")

    code_dir = SKILLS_DIR / "code"
    assert (code_dir / "references" / "notebooks.md").is_file()
    assert "references/notebooks.md" in (code_dir / "SKILL.md").read_text(encoding="utf-8")

    spec_dir = SKILLS_DIR / "spec"
    spec_assets = spec_dir / "assets"
    spec_skill_text = (spec_dir / "SKILL.md").read_text(encoding="utf-8")
    for name in ("spec-ds.md", "spec-eng.md"):
        assert (spec_assets / name).is_file()
        assert f"assets/{name}" in spec_skill_text
    assert (spec_assets / "context-template.md").is_file()
    assert "## Roadmap" not in (spec_assets / "context-template.md").read_text(encoding="utf-8")


def test_teach_skill_assets_and_research_boundary() -> None:
    teach_dir = SKILLS_DIR / "teach"
    assert (teach_dir / "references" / "pedagogy.md").is_file()
    teach_txt = (teach_dir / "SKILL.md").read_text(encoding="utf-8")
    assert "references/pedagogy.md" in teach_txt

    teach_fm = _parse_frontmatter(teach_txt)
    research_txt = (SKILLS_DIR / "research" / "SKILL.md").read_text(encoding="utf-8")
    research_fm = _parse_frontmatter(research_txt)

    teach_not_for = teach_fm["description"].split("Not for", 1)[1].lower()
    research_not_for = research_fm["description"].split("Not for", 1)[1].lower()
    assert "research" in teach_not_for
    assert "teach" in research_not_for

    assert "`learn`" not in research_txt
    assert "`teach`" not in research_txt
    storyline_txt = (SKILLS_DIR / "research" / "references" / "storyline.md").read_text(
        encoding="utf-8"
    )
    assert "`learn`" not in storyline_txt
    assert "`teach`" not in storyline_txt


def _assert_hook_config(proj: Path, tool: str, agent_root: Path) -> None:
    if tool == "claude":
        settings = json.loads((proj / ".claude" / "settings.json").read_text(encoding="utf-8"))
        assert "MultiEdit" not in json.dumps(settings)
        deny = settings["permissions"]["deny"]
        assert {"Read(~/.ssh/**)", "Edit(~/.ssh/**)"}.issubset(set(deny))
        assert not any(rule.startswith("Write(") for rule in deny)
        for groups in settings["hooks"].values():
            for group in groups:
                for hook in group["hooks"]:
                    assert ".claude/hooks/" in hook["command"]
        return

    agy_hooks = json.loads((proj / ".agents" / "hooks.json").read_text(encoding="utf-8"))
    cfg = agy_hooks["ds-workflow-guardrails"]
    for event in ("PreToolUse", "PostToolUse"):
        for group in cfg[event]:
            for handler in group["hooks"]:
                assert (agent_root / handler["command"].split()[1]).is_file()
    for handler in cfg["SessionStart"]:
        assert (agent_root / handler["command"].split()[1]).is_file()


def _assert_doc_refs(
    proj: Path,
    skills_root: Path,
    docs: list[Path],
    other_dir: str,
    other_instructions_file: str,
) -> None:
    root_ref_re = re.compile(r"`(\.(?:agents|claude)/[^`<>*\s]+)`")
    local_ref_re = re.compile(r"`((?:assets|references|scripts)/[^`<>*\s]+)`")
    unresolved_re = re.compile(r"\{\{[A-Z_]+\}\}")

    for doc in docs:
        text = doc.read_text(encoding="utf-8")
        assert not unresolved_re.search(text), f"Unresolved placeholder in {doc}"
        assert other_dir not in text, f"Cross-harness leak `{other_dir}` in {doc}"
        assert other_instructions_file not in text, (
            f"Cross-harness leak `{other_instructions_file}` in {doc}"
        )
        for token in STALE_TOKENS:
            assert token not in text, f"Stale ref `{token}` in {doc}"
        for raw_ref in root_ref_re.findall(text):
            ref = raw_ref.rstrip(".,;:)")
            assert (proj / ref).exists(), f"Broken ref `{ref}` in {doc}"
        if doc.is_relative_to(skills_root):
            skill_dir = skills_root / doc.relative_to(skills_root).parts[0]
            for raw_ref in local_ref_re.findall(text):
                ref = raw_ref.rstrip(".,;:)")
                assert (skill_dir / ref).exists(), f"Broken skill-local ref `{ref}` in {doc}"


@pytest.mark.parametrize(
    "tool,agent_dir,other_dir,instructions_file,other_instructions_file",
    [
        ("claude", ".claude", ".agents", "CLAUDE.md", "AGENTS.md"),
        ("agy", ".agents", ".claude", "AGENTS.md", "CLAUDE.md"),
    ],
)
def test_rendered_project_refs_no_stale_tokens_and_no_cross_harness_leak(
    tmp_path: Path,
    tool: str,
    agent_dir: str,
    other_dir: str,
    instructions_file: str,
    other_instructions_file: str,
) -> None:
    proj = tmp_path / f"proj-{tool}"
    scaffold.init_project(proj, tool, sync=False)
    agent_root = proj / agent_dir
    skills_root = agent_root / "skills"
    playbook_root = agent_root / "playbook"

    assert (proj / instructions_file).is_file()
    assert not (proj / other_instructions_file).exists()

    _assert_hook_config(proj, tool, agent_root)

    docs = [
        proj / instructions_file,
        playbook_root / "README.md",
        *sorted((playbook_root / "references").glob("*.md")),
        *sorted(skills_root.glob("*/SKILL.md")),
        *sorted(skills_root.glob("*/references/*.md")),
        *sorted(skills_root.glob("*/assets/*.md")),
    ]
    _assert_doc_refs(proj, skills_root, docs, other_dir, other_instructions_file)

    unresolved_re = re.compile(r"\{\{[A-Z_]+\}\}")
    for py_file in sorted(agent_root.rglob("*.py")):
        text = py_file.read_text(encoding="utf-8")
        assert not unresolved_re.search(text), f"Unresolved placeholder in {py_file}"
        if py_file.name != "discover.py":
            assert f"{other_dir}/" not in text, f"Cross-harness leak `{other_dir}/` in {py_file}"
