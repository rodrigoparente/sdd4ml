"""Contract tests for the sdd4ml CLI, scaffolder, updater, doctor, and live hooks."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from sdd4ml import __version__, cli, scaffold


def _assert_no_symlinks(root: Path) -> None:
    symlinks = [p for p in root.rglob("*") if p.is_symlink()]
    assert symlinks == [], f"Unexpected symlinks: {symlinks}"


def test_init_claude_single_harness_layout(tmp_path: Path) -> None:
    proj = tmp_path / "My Churn_App!"
    res = scaffold.init_project(proj, "claude", sync=False)
    assert res.tool == "claude"
    assert res.agent_dir == ".claude"
    assert res.errors == []

    _assert_no_symlinks(proj)
    assert not (proj / ".agents").exists()
    assert not (proj / "AGENTS.md").exists()
    assert not (proj / "tests").exists()
    assert (proj / "CLAUDE.md").is_file()
    claude_txt = (proj / "CLAUDE.md").read_text(encoding="utf-8")
    assert scaffold.MANAGED_START in claude_txt
    assert scaffold.MANAGED_END in claude_txt
    assert "Managed by sdd4ml" in claude_txt
    assert ".claude/skills/<name>/SKILL.md" in claude_txt
    assert ".agents/" not in claude_txt
    assert "AGENTS.md" not in claude_txt

    pyproject_txt = (proj / "pyproject.toml").read_text(encoding="utf-8")
    assert 'name = "my-churn-app"' in pyproject_txt
    assert 'extend-exclude = [".claude"]' in pyproject_txt
    assert (proj / "jupytext.toml").is_file()
    assert (proj / ".gitattributes").is_file()
    gi_lines = {
        line.strip() for line in (proj / ".gitignore").read_text(encoding="utf-8").splitlines()
    }
    for entry in (
        ".sdd4ml.json",
        ".claude/",
        "CLAUDE.md",
        "CLAUDE.local.md",
        ".venv/",
        "*.pyc",
        ".ruff_cache/",
        ".pytest_cache/",
        ".ipynb_checkpoints/",
    ):
        assert entry in gi_lines

    settings = json.loads((proj / ".claude" / "settings.json").read_text(encoding="utf-8"))
    for groups in settings["hooks"].values():
        for group in groups:
            for handler in group["hooks"]:
                assert ".claude/hooks/" in handler["command"]
                assert ".agents/" not in handler["command"]
    assert settings["hooks"]["PreToolUse"][0]["hooks"][0]["timeout"] >= 10
    assert settings["hooks"]["SessionStart"][0]["hooks"][0]["timeout"] >= 15
    assert settings["hooks"]["PostToolUse"][0]["hooks"][0]["timeout"] >= 90
    pre_matcher = settings["hooks"]["PreToolUse"][0]["matcher"]
    assert "Glob" in pre_matcher
    assert "Bash" in pre_matcher

    for name in scaffold.CORE_HOOKS:
        assert (proj / ".claude" / "hooks" / name).is_file()
    for name in scaffold.CORE_TOOLS:
        assert (proj / ".claude" / "tools" / name).is_file()
    for name in scaffold.CORE_SKILLS:
        assert (proj / ".claude" / "skills" / name / "SKILL.md").is_file()
    assert len(list((proj / ".claude" / "playbook" / "references").glob("*.md"))) == 9

    manifest = json.loads((proj / scaffold.MANIFEST_NAME).read_text(encoding="utf-8"))
    assert manifest["tool"] == "claude"
    assert manifest["agent_dir"] == ".claude"
    assert manifest["instructions_file"] == "CLAUDE.md"
    assert manifest["instructions_block_hash"].startswith("sha256:")
    assert manifest["sdd4ml_version"] == __version__
    assert not any(".agents/" in k for k in manifest["managed_files"])
    assert "CLAUDE.md" not in manifest["managed_files"]


def test_init_agy_single_harness_layout(tmp_path: Path) -> None:
    proj = tmp_path / "forecasting-lab"
    res = scaffold.init_project(proj, "agy", sync=False)
    assert res.tool == "agy"
    assert res.agent_dir == ".agents"
    assert res.errors == []

    _assert_no_symlinks(proj)
    assert not (proj / ".claude").exists()
    assert not (proj / "CLAUDE.md").exists()
    assert not (proj / "tests").exists()
    assert not (proj / ".agents" / "tests").exists()

    agents_txt = (proj / "AGENTS.md").read_text(encoding="utf-8")
    assert "Managed by sdd4ml" in agents_txt
    assert ".agents/skills/<name>/SKILL.md" in agents_txt
    assert ".claude/" not in agents_txt
    assert "CLAUDE.md" not in agents_txt

    pyproject_txt = (proj / "pyproject.toml").read_text(encoding="utf-8")
    assert 'name = "forecasting-lab"' in pyproject_txt
    assert 'extend-exclude = [".agents"]' in pyproject_txt
    gi_lines = {
        line.strip() for line in (proj / ".gitignore").read_text(encoding="utf-8").splitlines()
    }
    for entry in (".sdd4ml.json", ".agents/", "AGENTS.md"):
        assert entry in gi_lines
    assert ".claude/" not in gi_lines
    assert "CLAUDE.md" not in gi_lines
    assert "CLAUDE.local.md" not in gi_lines

    hooks_json = json.loads((proj / ".agents" / "hooks.json").read_text(encoding="utf-8"))
    cfg = hooks_json["ds-workflow-guardrails"]
    for event in ("PreToolUse", "PostToolUse"):
        for group in cfg[event]:
            for handler in group["hooks"]:
                rel = handler["command"].split()[1]
                assert (proj / ".agents" / rel).is_file()
    for handler in cfg["SessionStart"]:
        rel = handler["command"].split()[1]
        assert (proj / ".agents" / rel).is_file()
    assert cfg["PreToolUse"][0]["hooks"][0]["timeout"] >= 10
    assert cfg["SessionStart"][0]["timeout"] >= 15
    assert cfg["PostToolUse"][0]["hooks"][0]["timeout"] >= 90
    assert "run_command" in cfg["PreToolUse"][0]["matcher"]

    for name in scaffold.CORE_SKILLS:
        assert (proj / ".agents" / "skills" / name / "SKILL.md").is_file()
    assert len(list((proj / ".agents" / "playbook" / "references").glob("*.md"))) == 9


def test_single_harness_blocks_mixing(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    scaffold.init_project(proj, "claude", sync=False)

    with pytest.raises(scaffold.ScaffoldError, match="Mixing harnesses is not allowed"):
        scaffold.init_project(proj, "agy", sync=False)
    assert not (proj / ".agents").exists()

    # Pre-existing unmanaged harness files also block mixing.
    other = tmp_path / "other"
    (other / ".claude").mkdir(parents=True)
    (other / ".claude" / "settings.json").write_text("{}", encoding="utf-8")
    with pytest.raises(scaffold.ScaffoldError, match="Claude Code"):
        scaffold.init_project(other, "agy", sync=False)
    assert not (other / ".agents").exists()

    third = tmp_path / "third"
    (third / ".agents").mkdir(parents=True)
    (third / ".agents" / "hooks.json").write_text("{}", encoding="utf-8")
    with pytest.raises(scaffold.ScaffoldError, match="Antigravity"):
        scaffold.init_project(third, "claude", sync=False)
    assert not (third / ".claude").exists()

    # Re-initializing for the same tool without --force also fails cleanly.
    with pytest.raises(scaffold.ScaffoldError, match="already initialized"):
        scaffold.init_project(proj, "claude", sync=False)


def test_brownfield_preserves_existing_files(tmp_path: Path) -> None:
    proj = tmp_path / "existing"
    proj.mkdir()
    orig_pyproject = '[project]\nname = "custom-repo"\nrequires-python = ">=3.12"\n'
    (proj / "pyproject.toml").write_text(orig_pyproject, encoding="utf-8")
    (proj / ".gitignore").write_text("*.log\n.env*\n.venv\n", encoding="utf-8")
    (proj / ".gitattributes").write_text("* text=auto\n", encoding="utf-8")
    (proj / "AGENTS.md").write_text("# Team Rules\n\nKeep code tidy.\n", encoding="utf-8")

    res = scaffold.init_project(proj, "agy", sync=False)
    assert "pyproject.toml" in res.skipped
    assert any("Existing pyproject.toml preserved" in w for w in res.warnings)
    assert (proj / "pyproject.toml").read_text(encoding="utf-8") == orig_pyproject

    gi = (proj / ".gitignore").read_text(encoding="utf-8")
    gi_lines = {line.strip() for line in gi.splitlines()}
    assert "*.log" in gi_lines
    assert gi.count(".env*") == 1
    assert ".venv" in gi_lines
    assert ".venv/" not in gi_lines
    for entry in (
        "__pycache__/",
        "*.pyc",
        ".ruff_cache/",
        ".pytest_cache/",
        ".ipynb_checkpoints/",
        ".sdd4ml.json",
        ".agents/",
        "AGENTS.md",
        "data/",
        "models/",
    ):
        assert entry in gi_lines

    ga = (proj / ".gitattributes").read_text(encoding="utf-8")
    assert "* text=auto" in ga
    assert "*.ipynb filter=nbstripout" in ga

    agents = (proj / "AGENTS.md").read_text(encoding="utf-8")
    assert agents.startswith("# Team Rules\n\nKeep code tidy.\n\n")
    assert scaffold.MANAGED_START in agents
    assert scaffold.MANAGED_END in agents

    # Brownfield Claude repo preserves custom notes in CLAUDE.md and never creates AGENTS.md.
    claude_proj = tmp_path / "existing-claude"
    claude_proj.mkdir()
    (claude_proj / "CLAUDE.md").write_text("# Repo Notes\n\nKeep diffs small.\n", encoding="utf-8")
    scaffold.init_project(claude_proj, "claude", sync=False)
    assert not (claude_proj / "AGENTS.md").exists()
    claude_md = (claude_proj / "CLAUDE.md").read_text(encoding="utf-8")
    assert claude_md.startswith("# Repo Notes\n\nKeep diffs small.\n\n")
    assert scaffold.MANAGED_START in claude_md
    assert scaffold.MANAGED_END in claude_md


def test_update_idempotent_protects_edits_and_prunes_obsolete(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    scaffold.init_project(proj, "claude", sync=False)

    # Add user content outside managed CLAUDE.md block.
    claude_path = proj / "CLAUDE.md"
    claude_path.write_text(
        "# Custom Header\n\n" + claude_path.read_text(encoding="utf-8") + "\n# Custom Footer\n",
        encoding="utf-8",
    )

    # First update is a no-op and keeps custom CLAUDE.md text verbatim.
    res1 = scaffold.update_project(proj)
    assert res1.created == []
    assert res1.updated == []
    assert res1.removed == []
    assert res1.warnings == []
    claude_after = claude_path.read_text(encoding="utf-8")
    assert claude_after.startswith("# Custom Header\n\n")
    assert claude_after.endswith("\n# Custom Footer\n")

    # Second update produces identical output.
    res2 = scaffold.update_project(proj)
    assert res2.updated == []
    assert claude_path.read_text(encoding="utf-8") == claude_after

    # Locally modify a managed skill -> skipped with warning unless --force.
    skill_path = proj / ".claude" / "skills" / "spec" / "SKILL.md"
    orig_skill = skill_path.read_text(encoding="utf-8")
    skill_path.write_text(orig_skill + "\n<!-- local edit -->\n", encoding="utf-8")

    res_skip = scaffold.update_project(proj)
    assert any(
        "Skipped locally modified file: .claude/skills/spec/SKILL.md" in w
        for w in res_skip.warnings
    )
    assert "<!-- local edit -->" in skill_path.read_text(encoding="utf-8")

    res_force = scaffold.update_project(proj, force=True)
    assert ".claude/skills/spec/SKILL.md" in res_force.updated
    assert skill_path.read_text(encoding="utf-8") == orig_skill

    # Obsolete unmodified file recorded in manifest is pruned on update.
    obsolete_rel = ".claude/skills/old/SKILL.md"
    obsolete_path = proj / obsolete_rel
    obsolete_path.parent.mkdir(parents=True)
    obsolete_bytes = b"old skill"
    obsolete_path.write_bytes(obsolete_bytes)
    manifest_path = proj / scaffold.MANIFEST_NAME
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["managed_files"][obsolete_rel] = scaffold.sha256_bytes(obsolete_bytes)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    res_prune = scaffold.update_project(proj)
    assert obsolete_rel in res_prune.removed
    assert not obsolete_path.exists()


def test_update_legacy_claude_migrates_pointer_without_deleting(tmp_path: Path) -> None:
    proj = tmp_path / "legacy-claude"
    scaffold.init_project(proj, "claude", sync=False)

    # Simulate legacy layout: CLAUDE.md is "@AGENTS.md" and listed in managed_files.
    legacy_claude = proj / "CLAUDE.md"
    legacy_claude.write_text("@AGENTS.md\n", encoding="utf-8")
    (proj / "AGENTS.md").write_text("# Old managed block\n", encoding="utf-8")

    manifest_path = proj / scaffold.MANIFEST_NAME
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    old_hash = manifest.pop("instructions_block_hash")
    manifest.pop("instructions_file", None)
    manifest["agents_md_block_hash"] = old_hash
    manifest["managed_files"]["CLAUDE.md"] = scaffold.sha256_bytes(b"@AGENTS.md\n")
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    res = scaffold.update_project(proj)
    assert "CLAUDE.md" in res.updated
    assert "CLAUDE.md" not in res.removed
    assert legacy_claude.is_file()
    new_claude_txt = legacy_claude.read_text(encoding="utf-8")
    assert scaffold.MANAGED_START in new_claude_txt
    assert "@AGENTS.md" not in new_claude_txt
    assert any("legacy AGENTS.md can be removed" in w for w in res.warnings)

    updated_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert updated_manifest["instructions_file"] == "CLAUDE.md"
    assert "CLAUDE.md" not in updated_manifest["managed_files"]


@pytest.mark.parametrize(
    "tool,filename",
    [("agy", "AGENTS.md"), ("claude", "CLAUDE.md")],
)
def test_update_corrupted_instructions_markers_fail_loudly(
    tmp_path: Path, tool: str, filename: str
) -> None:
    proj = tmp_path / f"proj-{tool}"
    scaffold.init_project(proj, tool, sync=False)
    (proj / filename).write_text(f"{scaffold.MANAGED_START}\nbroken\n", encoding="utf-8")
    with pytest.raises(scaffold.ScaffoldError, match=f"{filename} has an incomplete"):
        scaffold.update_project(proj)


def test_doctor_reports_healthy_and_detects_problems(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    scaffold.init_project(proj, "agy", sync=False)
    report = scaffold.doctor_project(proj)
    assert report.healthy is True
    assert report.tool == "agy"
    # --no-sync leaves .venv absent, reported as warning (not error).
    assert any(".venv" in w for w in report.warnings)

    # Opposing harness file makes doctor fail loudly.
    (proj / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")
    bad_report = scaffold.doctor_project(proj)
    assert bad_report.healthy is False
    assert any("Mixing harnesses" in e for e in bad_report.errors)

    # Missing manifest fails loudly.
    empty = tmp_path / "empty"
    empty.mkdir()
    missing_report = scaffold.doctor_project(empty)
    assert missing_report.healthy is False


def test_cli_flags_and_non_interactive_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out

    class _NonTTY:
        def isatty(self) -> bool:
            return False

    monkeypatch.setattr(sys, "stdin", _NonTTY())
    assert cli.main(["init", "--no-sync"]) == 2
    capsys.readouterr()

    with pytest.raises(SystemExit) as exc_bad:
        cli.main(["init", "codex", "--no-sync"])
    assert exc_bad.value.code == 2

    assert cli.main(["init", "claude", "--tool", "agy", "--no-sync"]) == 2
    assert "Conflicting tool arguments" in capsys.readouterr().err

    # Positional tool + path with compact grouped summary output.
    claude_dir = tmp_path / "p-claude"
    assert cli.main(["init", "claude", str(claude_dir), "--no-sync"]) == 0
    out_claude = capsys.readouterr().out
    assert "Root files:" in out_claude
    assert "Framework:" in out_claude
    assert "Environment:" in out_claude
    assert "Next steps:" in out_claude
    assert ".claude/skills/spec/SKILL.md" not in out_claude

    # Verbose output lists individual created files.
    agy_dir = tmp_path / "p-agy"
    assert cli.main(["init", "agy", str(agy_dir), "--no-sync", "-v"]) == 0
    out_agy = capsys.readouterr().out
    assert "+ AGENTS.md" in out_agy
    assert "+ .agents/hooks.json" in out_agy

    # Backwards-compatible --tool flag without explicit path.
    compat_dir = tmp_path / "p-compat"
    compat_dir.mkdir()
    monkeypatch.chdir(compat_dir)
    assert cli.main(["init", "--tool", "claude", "--no-sync"]) == 0
    assert (compat_dir / "CLAUDE.md").is_file()
    capsys.readouterr()

    assert cli.main(["doctor", str(claude_dir)]) == 0
    capsys.readouterr()
    assert cli.main(["update", str(claude_dir)]) == 0
    assert "Already up to date" in capsys.readouterr().out


def test_git_status_ignores_local_agent_files(tmp_path: Path) -> None:
    for tool, ignored in (
        ("claude", (".claude", "CLAUDE.md", ".sdd4ml.json")),
        ("agy", (".agents", "AGENTS.md", ".sdd4ml.json")),
    ):
        proj = tmp_path / f"git-{tool}"
        proj.mkdir()
        subprocess.run(["git", "init"], cwd=proj, check=True, capture_output=True)
        scaffold.init_project(proj, tool, sync=False)
        status = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=proj,
            check=True,
            capture_output=True,
            text=True,
        )
        untracked = {line[3:].strip().rstrip("/") for line in status.stdout.splitlines()}
        for item in ignored:
            assert item not in untracked, f"Expected {item} to be git-ignored for {tool}"


def test_scaffolded_hooks_run_independently_for_both_harnesses(tmp_path: Path) -> None:
    # Claude scaffolded hooks (under .claude/hooks/, zero .agents/ directory).
    claude_proj = tmp_path / "claude_proj"
    scaffold.init_project(claude_proj, "claude", sync=False)
    res_block_nb = subprocess.run(
        [sys.executable, str(claude_proj / ".claude" / "hooks" / "pre_tool.py")],
        input=json.dumps(
            {"cwd": str(claude_proj), "tool_input": {"file_path": "notebooks/01.ipynb"}}
        ),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_block_nb.returncode == 2
    assert ".claude/tools/nb_summary.py" in res_block_nb.stderr
    assert ".agents/" not in res_block_nb.stderr

    res_claude_env = subprocess.run(
        [sys.executable, str(claude_proj / ".claude" / "hooks" / "pre_tool.py")],
        input=json.dumps({"cwd": str(claude_proj), "tool_input": {"file_path": ".env"}}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_claude_env.returncode == 2
    assert "(per CLAUDE.md)" in res_claude_env.stderr

    (claude_proj / "specs").mkdir()
    (claude_proj / "specs" / "01-demo.md").write_text(
        "# 01-demo\n\n- Status: approved\n\n## Goal\nTBD\n", encoding="utf-8"
    )
    res_post = subprocess.run(
        [sys.executable, str(claude_proj / ".claude" / "hooks" / "post_edit.py")],
        input=json.dumps(
            {"cwd": str(claude_proj), "tool_input": {"file_path": "specs/01-demo.md"}}
        ),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_post.returncode == 0
    payload = json.loads(res_post.stdout)
    assert "TBD" in payload["hookSpecificOutput"]["additionalContext"]

    # Antigravity scaffolded hooks (under .agents/hooks/, zero .claude/ directory).
    agy_proj = tmp_path / "agy_proj"
    scaffold.init_project(agy_proj, "agy", sync=False)
    res_agy_nb = subprocess.run(
        [sys.executable, str(agy_proj / ".agents" / "hooks" / "pre_tool.py"), "--format", "agy"],
        input=json.dumps(
            {
                "workspacePaths": [str(agy_proj)],
                "toolCall": {"name": "read_file", "args": {"Path": "notebooks/01.ipynb"}},
            }
        ),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_agy_nb.returncode == 0
    agy_out = json.loads(res_agy_nb.stdout)
    assert agy_out["decision"] == "deny"
    assert ".agents/tools/nb_summary.py" in agy_out["reason"]

    res_agy_env = subprocess.run(
        [sys.executable, str(agy_proj / ".agents" / "hooks" / "pre_tool.py"), "--format", "agy"],
        input=json.dumps(
            {
                "workspacePaths": [str(agy_proj)],
                "toolCall": {"name": "read_file", "args": {"Path": ".env"}},
            }
        ),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_agy_env.returncode == 0
    assert "(per AGENTS.md)" in json.loads(res_agy_env.stdout)["reason"]

    (agy_proj / "specs").mkdir()
    (agy_proj / "specs" / "01-demo.md").write_text(
        "# 01-demo\n\n- Status: approved\n\n## Goal\nTBD\n", encoding="utf-8"
    )
    res_agy_post = subprocess.run(
        [sys.executable, str(agy_proj / ".agents" / "hooks" / "post_edit.py"), "--format", "agy"],
        input=json.dumps(
            {
                "workspacePaths": [str(agy_proj)],
                "toolCall": {"name": "edit_file", "args": {"Path": "specs/01-demo.md"}},
            }
        ),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_agy_post.returncode == 0
    assert "TBD" in json.loads(res_agy_post.stdout)["overwriteResult"]
