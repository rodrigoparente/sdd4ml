"""Tests for the read-only `sdd4ml audit` dossier generator and CLI command."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

import pytest

from sdd4ml import audit, cli, scaffold


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _build_rich_repo(root: Path) -> None:
    scaffold.init_project(root, "claude", sync=False)

    # Secrets and raw data that must NEVER be read into the audit dossier.
    _write_text(root / ".env", "SUPER_SECRET_TOKEN=never_leak_me_12345\n")
    _write_text(root / "data" / "secret.csv", "id,target\n1,TOP_SECRET_DATA_ROW\n")
    _write_text(root / "models" / "weights.bin", "SECRET_MODEL_BYTES")

    _write_text(
        root / "specs" / "context.md",
        "# Churn Demo\n\n> Predicts 30-day churn for subscription accounts.\n\n## Goal\nReduce churn.\n",
    )
    stale_spec = root / "specs" / "01-stale-draft.md"
    _write_text(
        stale_spec,
        "# 01-stale-draft\n\n- Status: draft\n\n## Goal\n[OPEN: target window]\nTBD\n",
    )
    old_mtime = time.time() - 20 * 86400
    os.utime(stale_spec, (old_mtime, old_mtime))

    _write_text(
        root / "specs" / "02-baseline.md",
        "# 02-baseline\n\n- Status: approved\n\n## Checks\n- [ ] Beat heuristic baseline\n",
    )
    _write_text(
        root / "specs" / "03-done.md",
        "# 03-done\n\n- Status: done\n\n## Checks\n- [x] Complete\n",
    )

    _write_text(
        root / "notebooks" / "py" / "02-baseline.py",
        "\n".join(
            [
                "# %% [markdown]",
                "# # 02-baseline",
                "# **Overview:** baseline churn model.",
                "",
                "# %%",
                "import pandas as pd",
                "from sklearn.model_selection import train_test_split",
                "df = pd.DataFrame({'a': [1, 2, 3, 4]})",
                "train, val = train_test_split(df)",
                "",
                "# %% [markdown]",
                "# ## Verified Finding",
                "# On 200/1000 validation rows (20.0%), the logistic baseline achieved 0.81 AUC.",
                "",
                "# %%",
                "x = 1",
                "",
            ]
        ),
    )
    ipynb_payload = {
        "cells": [
            {
                "cell_type": "markdown",
                "source": ["# 02-baseline\n"],
            },
            {
                "cell_type": "code",
                "execution_count": 3,
                "source": ["print('hello')"],
                "outputs": [
                    {"output_type": "stream", "text": ["hello\n"]},
                    {"output_type": "display_data", "data": {"image/png": "AAAA"}},
                ],
            },
            {
                "cell_type": "code",
                "execution_count": 1,
                "source": ["raise ValueError('boom')"],
                "outputs": [
                    {
                        "output_type": "error",
                        "ename": "ValueError",
                        "evalue": "boom",
                        "traceback": ["ValueError: boom"],
                    }
                ],
            },
        ],
        "metadata": {},
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    _write_text(root / "notebooks" / "02-baseline.ipynb", json.dumps(ipynb_payload))
    # Orphan notebook with no matching spec
    _write_text(
        root / "notebooks" / "py" / "99-scratch.py",
        "# %% [markdown]\n# # Scratch\n\n# %%\nx = 1\n",
    )
    (root / "docs" / "figures").mkdir(parents=True, exist_ok=True)
    (root / "docs" / "figures" / "02-baseline_roc.png").write_bytes(b"\x89PNG\r\n\x1a\n")

    _write_text(
        root / "src" / "features.py",
        "from datetime import datetime\n\ndef stamp():\n    return datetime.now()\n",
    )
    _write_text(root / "tests" / "test_features.py", "def test_ok():\n    assert True\n")

    _write_text(
        root / "docs" / "reports" / "02-baseline.md",
        "\n".join(
            [
                "# 02-baseline",
                "",
                "## TL;DR",
                "- **Decision:** Iterate",
                "",
                "![ROC](../figures/02-baseline_roc.png)",
                "![Missing](../figures/does_not_exist.png)",
                "",
            ]
        ),
    )

    deck_spec = {
        "title": "Churn Baseline Readout",
        "notes": False,
        "slides": [
            {"type": "summary", "bullets": ["Baseline reaches 81% AUC"]},
            {"type": "title"},  # invalid type -> triggers deck warning
            {"title": "Short-tenure accounts drive most misses", "bullets": ["62/100 errors"]},
        ],
    }
    _write_text(
        root / "docs" / "presentations" / "json" / "churn-readout.json",
        json.dumps(deck_spec),
    )

    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=root,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test User"],
        cwd=root,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "add", "specs/02-baseline.md"], cwd=root, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "commit", "-m", "Add baseline spec"],
        cwd=root,
        check=True,
        capture_output=True,
    )
    subprocess.run(["git", "add", "src/features.py"], cwd=root, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "Implement features without spec update"],
        cwd=root,
        check=True,
        capture_output=True,
    )


def test_audit_empty_non_sdd4ml_project(tmp_path: Path) -> None:
    empty = tmp_path / "empty-proj"
    empty.mkdir()

    report = audit.audit_project(empty)
    assert report.summary.harness == "not initialized"
    assert report.summary.notebook_count == 0
    assert report.summary.src_file_count == 0
    assert report.summary.report_count == 0
    assert report.summary.deck_count == 0
    assert "# SDD4ML Project Audit Rubric" in report.markdown
    assert "## Scorecard" in report.markdown
    assert "No `.git` repository detected." in report.markdown


def test_audit_rich_repo_signals_and_no_secret_leak(tmp_path: Path) -> None:
    proj = tmp_path / "churn-repo"
    _build_rich_repo(proj)

    report = audit.audit_project(proj)
    s = report.summary
    md = report.markdown

    # Security: secrets and data/ must never appear.
    assert "never_leak_me_12345" not in md
    assert "TOP_SECRET_DATA_ROW" not in md
    assert "SECRET_MODEL_BYTES" not in md

    assert s.harness == "claude"
    assert s.spec_counts == {"draft": 1, "approved": 1, "done": 1}
    assert s.stale_drafts == 1
    assert s.notebook_count == 2
    assert s.orphan_notebooks == 1
    assert s.notebook_warnings >= 1  # unseeded train_test_split
    assert s.src_file_count == 1
    assert s.src_warnings == 1  # datetime.now()
    assert s.report_count == 1
    assert s.deck_count == 1
    assert s.deck_warnings >= 1  # invalid slide type "title"
    assert s.git_commits == 2
    assert s.git_bypass_commits == 1

    # Key sections present.
    assert "01-stale-draft.md" in md
    assert "draft (stale)" in md
    assert "OOO" in md  # execution_count [3, 1]
    assert "does_not_exist.png" in md
    assert "Horizontal Title Test" in md
    assert "4. [content] Short-tenure accounts drive most misses" in md
    assert "Implement features without spec update" in md
    assert "02-baseline_roc.png" in md
    assert "datetime.now()" in md


def test_audit_truncates_oversized_artifacts(tmp_path: Path) -> None:
    proj = tmp_path / "big-repo"
    huge_spec = "# 01-big\n\n- Status: approved\n\n## Checks\n- ok\n\n" + ("word " * 1200)
    huge_report = "# 01-big\n\n" + ("detail " * 1500)
    _write_text(proj / "specs" / "01-big.md", huge_spec)
    _write_text(proj / "docs" / "reports" / "01-big.md", huge_report)

    report = audit.audit_project(proj)
    assert "... [truncated," in report.markdown
    assert report.markdown.count("... [truncated,") >= 2


def test_cli_audit_default_custom_and_missing_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    proj = tmp_path / "demo"
    _write_text(proj / "specs" / "01-x.md", "# 01-x\n\n- Status: draft\n")

    # Default output path inside target directory.
    assert cli.main(["audit", str(proj)]) == 0
    out_text = capsys.readouterr().out
    default_file = proj / audit.DEFAULT_AUDIT_NAME
    assert default_file.is_file()
    assert str(default_file) in out_text

    # Custom output path.
    custom_out = tmp_path / "audits" / "custom.md"
    monkeypatch.chdir(tmp_path)
    assert cli.main(["audit", str(proj), "-o", str(custom_out)]) == 0
    assert custom_out.is_file()
    assert "SDD4ML Project Audit Rubric" in custom_out.read_text(encoding="utf-8")
    capsys.readouterr()

    # Nonexistent target returns exit code 1.
    assert cli.main(["audit", str(tmp_path / "nope")]) == 1
    assert "Error:" in capsys.readouterr().err


def test_audit_rubric_not_scaffolded_into_target_repo(tmp_path: Path) -> None:
    proj = tmp_path / "clean"
    scaffold.init_project(proj, "claude", sync=False)
    matches = list(proj.rglob("audit_rubric.md"))
    assert matches == []
