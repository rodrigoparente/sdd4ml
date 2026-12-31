"""Contract tests for the sdd4ml CLI, scaffolder, updater, and live hooks."""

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

    _assert_no_symlinks(proj)
    assert not (proj / ".agents").exists()
    assert not (proj / "AGENTS.md").exists()
    assert not (proj / "tests").exists()
    assert (proj / "CLAUDE.md").is_file()
    claude_txt = (proj / "CLAUDE.md").read_text(encoding="utf-8")
    assert claude_txt.startswith("# Data Science & ML Engineering Guidelines\n")
    assert "<!-- SDD4ML:" not in claude_txt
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
        ".sdd4ml-audit.md",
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
    assert manifest["sdd4ml_version"] == __version__
    assert isinstance(manifest["managed_files"], list)
    assert "CLAUDE.md" in manifest["managed_files"]
    assert not any(".agents/" in k for k in manifest["managed_files"])
    assert "instructions_block_hash" not in manifest


def test_init_agy_single_harness_layout(tmp_path: Path) -> None:
    proj = tmp_path / "forecasting-lab"
    res = scaffold.init_project(proj, "agy", sync=False)
    assert res.tool == "agy"
    assert res.agent_dir == ".agents"

    _assert_no_symlinks(proj)
    assert not (proj / ".claude").exists()
    assert not (proj / "CLAUDE.md").exists()
    assert not (proj / "tests").exists()
    assert not (proj / ".agents" / "tests").exists()

    agents_txt = (proj / "AGENTS.md").read_text(encoding="utf-8")
    assert agents_txt.startswith("# Data Science & ML Engineering Guidelines\n")
    assert "<!-- SDD4ML:" not in agents_txt
    assert ".agents/skills/<name>/SKILL.md" in agents_txt
    assert ".claude/" not in agents_txt
    assert "CLAUDE.md" not in agents_txt

    manifest = json.loads((proj / scaffold.MANIFEST_NAME).read_text(encoding="utf-8"))
    assert manifest["tool"] == "agy"
    assert "AGENTS.md" in manifest["managed_files"]

    pyproject_txt = (proj / "pyproject.toml").read_text(encoding="utf-8")
    assert 'name = "forecasting-lab"' in pyproject_txt
    assert 'extend-exclude = [".agents"]' in pyproject_txt
    gi_lines = {
        line.strip() for line in (proj / ".gitignore").read_text(encoding="utf-8").splitlines()
    }
    for entry in (".sdd4ml.json", ".sdd4ml-audit.md", ".agents/", "AGENTS.md"):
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

    # Re-initializing for the same tool also fails cleanly.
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
        ".sdd4ml-audit.md",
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
    assert agents.startswith("# Data Science & ML Engineering Guidelines\n")

    # Brownfield Claude repo never creates AGENTS.md.
    claude_proj = tmp_path / "existing-claude"
    claude_proj.mkdir()
    (claude_proj / "CLAUDE.md").write_text("# Repo Notes\n\nKeep diffs small.\n", encoding="utf-8")
    scaffold.init_project(claude_proj, "claude", sync=False)
    assert not (claude_proj / "AGENTS.md").exists()
    claude_md = (claude_proj / "CLAUDE.md").read_text(encoding="utf-8")
    assert claude_md.startswith("# Data Science & ML Engineering Guidelines\n")


def test_update_idempotent_overwrites_edits_and_prunes_obsolete(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    scaffold.init_project(proj, "claude", sync=False)

    # Immediate update is a no-op.
    res1 = scaffold.update_project(proj)
    assert res1.created == []
    assert res1.updated == []
    assert res1.removed == []
    assert res1.warnings == []

    # Locally modify a managed skill and CLAUDE.md -> overwritten back to upstream.
    skill_path = proj / ".claude" / "skills" / "spec" / "SKILL.md"
    orig_skill = skill_path.read_text(encoding="utf-8")
    skill_path.write_text(orig_skill + "\n<!-- local edit -->\n", encoding="utf-8")

    claude_path = proj / "CLAUDE.md"
    orig_claude = claude_path.read_text(encoding="utf-8")
    claude_path.write_text("# Custom Header\n\n" + orig_claude, encoding="utf-8")

    # Unmanaged custom skill is left untouched.
    custom_skill = proj / ".claude" / "skills" / "custom" / "SKILL.md"
    custom_skill.parent.mkdir(parents=True)
    custom_skill.write_text("# Custom\n", encoding="utf-8")

    res_refresh = scaffold.update_project(proj)
    assert ".claude/skills/spec/SKILL.md" in res_refresh.updated
    assert "CLAUDE.md" in res_refresh.updated
    assert res_refresh.warnings == []
    assert skill_path.read_text(encoding="utf-8") == orig_skill
    assert claude_path.read_text(encoding="utf-8") == orig_claude
    assert custom_skill.read_text(encoding="utf-8") == "# Custom\n"

    # Obsolete file recorded in manifest is pruned along with its empty parent dir.
    obsolete_rel = ".claude/skills/old/SKILL.md"
    obsolete_path = proj / obsolete_rel
    obsolete_path.parent.mkdir(parents=True)
    obsolete_path.write_bytes(b"old skill")
    manifest_path = proj / scaffold.MANIFEST_NAME
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["managed_files"].append(obsolete_rel)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    res_prune = scaffold.update_project(proj)
    assert obsolete_rel in res_prune.removed
    assert not obsolete_path.exists()
    assert not obsolete_path.parent.exists()


def test_update_migrates_legacy_dict_manifest(tmp_path: Path) -> None:
    proj = tmp_path / "legacy-claude"
    scaffold.init_project(proj, "claude", sync=False)

    legacy_claude = proj / "CLAUDE.md"
    legacy_claude.write_text("@AGENTS.md\n", encoding="utf-8")
    obsolete_rel = ".claude/skills/old/SKILL.md"
    obsolete_path = proj / obsolete_rel
    obsolete_path.parent.mkdir(parents=True)
    obsolete_path.write_bytes(b"old")

    manifest_path = proj / scaffold.MANIFEST_NAME
    legacy_manifest = {
        "schema_version": 1,
        "sdd4ml_version": "0.1.0",
        "tool": "claude",
        "agents_md_block_hash": "sha256:old",
        "managed_files": {
            "CLAUDE.md": "sha256:old",
            obsolete_rel: "sha256:old",
        },
    }
    manifest_path.write_text(json.dumps(legacy_manifest, indent=2), encoding="utf-8")

    res = scaffold.update_project(proj)
    assert "CLAUDE.md" in res.updated
    assert "CLAUDE.md" not in res.removed
    assert obsolete_rel in res.removed
    assert not obsolete_path.exists()
    assert legacy_claude.read_text(encoding="utf-8").startswith(
        "# Data Science & ML Engineering Guidelines\n"
    )

    updated_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert isinstance(updated_manifest["managed_files"], list)
    assert updated_manifest["managed_files"] == sorted(updated_manifest["managed_files"])
    assert "CLAUDE.md" in updated_manifest["managed_files"]
    assert "agents_md_block_hash" not in updated_manifest


def test_cli_init_update_and_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def _fake_env_setup(
        target: Path,
        result: scaffold.ActionResult,
        *,
        on_status: object = None,
    ) -> None:
        result.env_status.append("skipped (test)")

    monkeypatch.setattr(scaffold, "_run_env_setup", _fake_env_setup)

    with pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out

    class _NonTTY:
        def isatty(self) -> bool:
            return False

    monkeypatch.setattr(sys, "stdin", _NonTTY())
    assert cli.main(["init"]) == 2
    capsys.readouterr()

    removed_or_invalid_invocations = (
        ["init", "codex"],
        ["init", "claude", "--no-sync"],
        ["init", "claude", "--force"],
        ["init", "claude", "--name", "x"],
        ["init", "claude", "-v"],
        ["init", "claude", str(tmp_path)],
        ["init", "--tool", "claude"],
        ["update", "--force"],
        ["update", str(tmp_path)],
        ["doctor"],
    )
    for argv in removed_or_invalid_invocations:
        with pytest.raises(SystemExit) as exc_bad:
            cli.main(argv)
        assert exc_bad.value.code == 2, f"Expected exit 2 for {argv}"
        capsys.readouterr()

    claude_dir = tmp_path / "p-claude"
    claude_dir.mkdir()
    monkeypatch.chdir(claude_dir)
    assert cli.main(["init", "claude"]) == 0
    out_claude = capsys.readouterr().out
    assert "Root files:" in out_claude
    assert "Framework:" in out_claude
    assert "Environment:" in out_claude
    assert "Next steps:" in out_claude
    assert (claude_dir / "CLAUDE.md").is_file()
    assert (claude_dir / ".claude" / "settings.json").is_file()

    assert cli.main(["update"]) == 0
    assert "Already up to date" in capsys.readouterr().out

    assert cli.main(["init", "claude"]) == 1
    assert "sdd4ml update" in capsys.readouterr().err

    agy_dir = tmp_path / "p-agy"
    agy_dir.mkdir()
    monkeypatch.chdir(agy_dir)
    assert cli.main(["init", "agy"]) == 0
    capsys.readouterr()
    assert (agy_dir / "AGENTS.md").is_file()
    assert (agy_dir / ".agents" / "hooks.json").is_file()


def test_git_status_ignores_local_agent_files(tmp_path: Path) -> None:
    for tool, ignored in (
        ("claude", (".claude", "CLAUDE.md", ".sdd4ml.json", ".sdd4ml-audit.md")),
        ("agy", (".agents", "AGENTS.md", ".sdd4ml.json", ".sdd4ml-audit.md")),
    ):
        proj = tmp_path / f"git-{tool}"
        proj.mkdir()
        subprocess.run(["git", "init"], cwd=proj, check=True, capture_output=True)
        scaffold.init_project(proj, tool, sync=False)
        (proj / ".sdd4ml-audit.md").write_text("# audit\n", encoding="utf-8")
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
