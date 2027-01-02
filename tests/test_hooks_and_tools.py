"""Unit tests for bundled hooks and tools (`src/sdd4ml/assets/{hooks,tools}/`)."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
ASSETS_DIR = REPO_ROOT / "src" / "sdd4ml" / "assets"
sys.path.insert(0, str(ASSETS_DIR / "hooks"))
sys.path.insert(0, str(ASSETS_DIR / "tools"))

import ast_checks  # noqa: E402
import check_notebook  # noqa: E402
import common  # noqa: E402
import nb_summary  # noqa: E402
import post_edit  # noqa: E402
import pre_tool  # noqa: E402
import session_start  # noqa: E402


# --- pre_tool.py ---
@pytest.mark.parametrize(
    "path",
    [
        ".env",
        ".env.local",
        ".envrc",
        ".env_prod",
        ".env-dev",
        "subdir/.env/keys.json",
        "notebooks/01-eda.ipynb",
        "notebooks/sub/02-model.ipynb",
    ],
)
def test_pre_tool_blocks_restricted_paths(path: str, tmp_path: Path) -> None:
    ctx = common.HookContext(root=tmp_path, file_path=path)
    assert pre_tool.denial_reason(ctx) != ""


@pytest.mark.parametrize(
    "path",
    [
        ".env.example",
        ".env.template",
        "notebooks/py/01-eda.py",
        "src/features.py",
    ],
)
def test_pre_tool_allows_safe_paths(path: str, tmp_path: Path) -> None:
    ctx = common.HookContext(root=tmp_path, file_path=path)
    assert pre_tool.denial_reason(ctx) == ""


def test_pre_tool_blocks_symlinked_ipynb(tmp_path: Path) -> None:
    outside = tmp_path.parent / "external_nb_target.ipynb"
    outside.write_text("{}", encoding="utf-8")
    try:
        nb_dir = tmp_path / "notebooks"
        nb_dir.mkdir()
        link = nb_dir / "linked.ipynb"
        link.symlink_to(outside)
        ctx = common.HookContext(root=tmp_path, file_path="notebooks/linked.ipynb")
        assert pre_tool.denial_reason(ctx) != ""
        traversal_ctx = common.HookContext(root=tmp_path, file_path="src/../notebooks/linked.ipynb")
        assert pre_tool.denial_reason(traversal_ctx) != ""
    finally:
        outside.unlink(missing_ok=True)


def test_pre_tool_blocks_ssh_and_grep_globs(tmp_path: Path) -> None:
    ssh_ctx = common.HookContext(root=tmp_path, file_path="~/.ssh/id_rsa")
    assert "ssh" in pre_tool.denial_reason(ssh_ctx).lower()

    grep_env = common.HookContext(root=tmp_path, raw_tool_input={"glob": "*.env"})
    assert pre_tool.denial_reason(grep_env) != ""

    grep_nb = common.HookContext(root=tmp_path, raw_tool_input={"glob": "*.ipynb"})
    assert pre_tool.denial_reason(grep_nb) != ""

    grep_nb_dir = common.HookContext(root=tmp_path, file_path="notebooks")
    assert pre_tool.denial_reason(grep_nb_dir) != ""

    grep_nb_sub = common.HookContext(root=tmp_path, file_path="notebooks/sub")
    assert pre_tool.denial_reason(grep_nb_sub) != ""

    grep_nb_py = common.HookContext(root=tmp_path, file_path="notebooks/py")
    assert pre_tool.denial_reason(grep_nb_py) == ""

    grep_nb_py_sub = common.HookContext(root=tmp_path, file_path="notebooks/py/sub")
    assert pre_tool.denial_reason(grep_nb_py_sub) == ""

    grep_compound_env = common.HookContext(
        root=tmp_path, raw_tool_input={"glob": "{.env,.env.example}"}
    )
    assert pre_tool.denial_reason(grep_compound_env) != ""

    grep_env_tpl = common.HookContext(root=tmp_path, raw_tool_input={"glob": "**/.env.template"})
    assert pre_tool.denial_reason(grep_env_tpl) == ""


def test_parse_payload_fails_closed_on_malformed_json(monkeypatch: pytest.MonkeyPatch) -> None:
    for bad in ("{not json", "[]", "null", "123"):
        monkeypatch.setattr(sys, "stdin", io.StringIO(bad))
        ctx = common.parse_payload()
        assert ctx.parse_error is True
        assert pre_tool.denial_reason(ctx) != ""


# --- common.py ---
def test_run_ruff_preserves_syntax_error_diagnostic(tmp_path: Path) -> None:
    bad_file = tmp_path / "broken.py"
    bad_file.write_text("def foo(:\n    pass\n", encoding="utf-8")
    fatal, errs = common.run_ruff(REPO_ROOT, str(bad_file))
    assert fatal is True
    assert len(errs) == 1
    assert "SyntaxError" in errs[0] or "invalid-syntax" in errs[0] or "Expected" in errs[0]


def test_emit_post_tool_feedback_keeps_warnings_with_errors(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exc:
        common.emit_post_tool_feedback("ERR_MSG", "WARN_MSG")
    assert exc.value.code == 2
    stderr = capsys.readouterr().err
    assert "ERR_MSG" in stderr
    assert "WARN_MSG" in stderr


def test_post_edit_warns_when_ruff_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "src" / "app.py"
    target.parent.mkdir()
    target.write_text("from datetime import datetime\nx = datetime.now()\n", encoding="utf-8")
    monkeypatch.setattr(post_edit, "find_project_tool", lambda root, tool: None)
    ctx = common.HookContext(root=tmp_path, file_path="src/app.py")
    err, warn = post_edit.check_edited_file(ctx)
    assert err == ""
    assert "ruff is not installed" in warn
    assert "datetime.now()" in warn


def test_parse_spec_status() -> None:
    assert common.parse_spec_status("- Status: draft\n## Goal") == "draft"
    assert common.parse_spec_status("Status: approved · Owner: me\n## Goal") == "approved"
    assert common.parse_spec_status("Status: done\n## Goal") == "done"
    assert common.parse_spec_status("Status: in-progress\n## Goal") is None
    assert common.parse_spec_status("# No status\n## Goal") is None


def test_common_public_root_and_stream_helpers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    assert common.detect_root({"cwd": str(tmp_path)}) == tmp_path.resolve()
    assert isinstance(common.detect_root(), Path)
    assert common.join_streams("a", "", "  ", "b\n") == "a\nb"


# --- check_notebook.py ---
def test_check_notebook_pep701_multiline_fstring() -> None:
    src = (
        "# %% [markdown]\n"
        "# # Test\n"
        "# %%\n"
        "x = 1\n"
        'msg = f"""hello {x}\n'
        "# %%\n"
        "# %pip install fake\n"
        '"""\n'
    )
    errors, _ = check_notebook.problems_in(src, path=str(REPO_ROOT / "notebooks/py/01.py"))
    assert errors == []


def test_check_notebook_catches_makedirs_and_ignores_dataframe_prefix() -> None:
    src = (
        "# %% [markdown]\n"
        "# # Demo\n"
        "# %%\n"
        "import os\n"
        'os.makedirs("models", exist_ok=True)\n'
        'a = "./dataframe.csv"\n'
        'b = "../datasets/x.csv"\n'
        'c = "data/raw.csv"\n'
    )
    errors, warnings = check_notebook.problems_in(
        src, path=str(REPO_ROOT / "notebooks/py/01.py"), root=REPO_ROOT
    )
    assert errors == []
    assert any("models" in w for w in warnings)
    assert any("data/raw.csv" in w for w in warnings)
    assert not any("dataframe" in w for w in warnings)
    assert not any("datasets" in w for w in warnings)


def test_check_notebook_revalidates_and_resyncs_after_sync_pull(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nb_py = tmp_path / "notebooks" / "py" / "01-demo.py"
    nb_py.parent.mkdir(parents=True)
    nb_py.write_text("# %% [markdown]\n# # Demo\n# %%\nx = 1\n", encoding="utf-8")

    sync_calls = 0

    def fake_run_ruff(
        root: Path,
        target: str,
        ruff_exe: str | None = None,
        *,
        check_only: bool = False,
    ) -> tuple[bool, list[str]]:
        if sync_calls == 1:
            Path(target).write_text(
                "# %% [markdown]\n# # Demo\n# %%\nx = 2  # formatted\n", encoding="utf-8"
            )
        return (False, [])

    def fake_sync(nb_path: Path, root: Path) -> list[str]:
        nonlocal sync_calls
        sync_calls += 1
        if sync_calls == 1:
            nb_path.write_text("# %% [markdown]\n# # Demo\n# %%\nx=2\n", encoding="utf-8")
        return []

    monkeypatch.setattr(check_notebook, "run_ruff", fake_run_ruff)
    monkeypatch.setattr(check_notebook, "_sync_ipynb", fake_sync)
    errors, warnings = check_notebook.check_one_notebook(str(nb_py), root=tmp_path)
    assert errors == []
    assert warnings == []
    assert sync_calls == 2
    assert "# formatted" in nb_py.read_text(encoding="utf-8")


def test_check_notebook_missing_installs_scoped_to_cell_one_no_dup() -> None:
    src = (
        "# %% [markdown]\n"
        "# # Demo\n"
        "# %%\n"
        "import nonexistent_pkg_xyz\n"
        "# %%\n"
        "# # %pip install -q nonexistent_pkg_xyz\n"
    )
    _, warnings = check_notebook.problems_in(src, path="/tmp/nb.py", root=REPO_ROOT)
    pip_warns = [w for w in warnings if "nonexistent_pkg_xyz" in w]
    assert len(pip_warns) == 1


def test_check_notebook_catches_live_pip_in_preamble_and_code_cell() -> None:
    preamble_src = "# %pip install pandas\n# %% [markdown]\n# # Demo\n"
    errors_pre, _ = check_notebook.problems_in(preamble_src, path="/tmp/nb.py", root=REPO_ROOT)
    assert len(errors_pre) == 1
    assert "double-hash" in errors_pre[0]

    code_src = "# %% [markdown]\n# # Demo\n# %%\n# %pip install pandas\n"
    errors_code, _ = check_notebook.problems_in(code_src, path="/tmp/nb.py", root=REPO_ROOT)
    assert errors_code == errors_pre


def test_check_notebook_cli_help() -> None:
    res = subprocess.run(
        [sys.executable, str(ASSETS_DIR / "tools" / "check_notebook.py"), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0
    assert "usage:" in res.stdout.lower()


# --- nb_summary.py ---
def test_nb_summary_ansi_error_truncation_and_data_null(tmp_path: Path) -> None:
    nb = {
        "cells": [
            {
                "cell_type": "code",
                "execution_count": 1,
                "source": ["x = 1"],
                "outputs": [
                    {
                        "output_type": "stream",
                        "text": ["\x1b[?25lhello\x1b[0m\n"],
                    },
                    {
                        "output_type": "display_data",
                        "data": None,
                    },
                    {
                        "output_type": "error",
                        "ename": "ValueError",
                        "evalue": "E" * 200,
                        "traceback": ["\x1b[31m" + "T" * 200 + "\x1b[0m"],
                    },
                ],
            }
        ]
    }
    nb_path = tmp_path / "sample.ipynb"
    nb_path.write_text(json.dumps(nb), encoding="utf-8")
    out = nb_summary.summarize_notebook(str(nb_path), show_code=True, limit=40)
    assert "\x1b[" not in out
    assert "[truncated," in out
    assert "Ctrl+S" not in out  # all code cells ran


def test_nb_summary_rejects_negative_max() -> None:
    res = subprocess.run(
        [sys.executable, str(ASSETS_DIR / "tools" / "nb_summary.py"), "x.ipynb", "--max", "-1"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode != 0


def test_nb_summary_errors_only_cell_range_and_figures(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
    fig_dir = tmp_path / "docs" / "figures"
    fig_dir.mkdir(parents=True)
    (fig_dir / "01-demo_dist.png").write_bytes(b"png")
    (fig_dir / "02-other_dist.png").write_bytes(b"png")

    nb_dir = tmp_path / "notebooks"
    nb_dir.mkdir()
    nb = {
        "cells": [
            {"cell_type": "markdown", "source": ["# Title"]},
            {
                "cell_type": "code",
                "execution_count": 1,
                "source": ["a = 1"],
                "outputs": [{"output_type": "stream", "text": ["ok_out\n"]}],
            },
            {
                "cell_type": "code",
                "execution_count": 2,
                "source": ["1 / 0"],
                "outputs": [
                    {
                        "output_type": "error",
                        "ename": "ZeroDivisionError",
                        "evalue": "division by zero",
                        "traceback": ["Traceback..."],
                    }
                ],
            },
        ]
    }
    nb_path = nb_dir / "01-demo.ipynb"
    nb_path.write_text(json.dumps(nb), encoding="utf-8")

    full = nb_summary.summarize_notebook(str(nb_path))
    assert "ERRORS: 1 cell(s) raised exceptions (cells: 2)." in full
    assert "docs/figures/01-demo_dist.png" in full
    assert "02-other_dist.png" not in full

    err_only = nb_summary.summarize_notebook(str(nb_path), errors_only=True)
    assert "ZeroDivisionError" in err_only
    assert "ok_out" not in err_only
    assert "# Title" not in err_only

    sliced = nb_summary.summarize_notebook(str(nb_path), cell_range=(1, 1))
    assert "ok_out" in sliced
    assert "ZeroDivisionError" not in sliced
    assert "# Title" not in sliced


def test_check_notebook_ds_ast_warnings_and_clean_cases() -> None:
    bad_src = (
        "# %% [markdown]\n"
        "# # Demo\n"
        "# %%\n"
        "df1.merge(df2, on='id')\n"
        "try:\n"
        "    risky()\n"
        "except Exception:\n"
        "    pass\n"
        "train_test_split(X, y)\n"
        "df1.sample(10)\n"
        "fig, ax = plt.subplots()\n"
        "plt.show()\n"
        "fig.savefig(FIGURES / '01_a.png')\n"
    )
    errors, warnings = check_notebook.problems_in(
        bad_src, path=str(REPO_ROOT / "notebooks/py/01-demo.py"), root=REPO_ROOT
    )
    assert errors == []
    assert any("validate=" in w for w in warnings)
    assert any("Silent except" in w for w in warnings)
    assert any("train_test_split() without random_state=" in w for w in warnings)
    assert any("sample() without random_state=" in w for w in warnings)
    assert any("savefig() called after plt.show()" in w for w in warnings)

    clean_src = (
        "# %% [markdown]\n"
        "# # Demo\n"
        "# %%\n"
        "import random\n"
        "df1.merge(df2, on='id', validate='m:1')\n"
        "try:\n"
        "    risky()\n"
        "except ValueError:\n"
        "    raise\n"
        "train_test_split(X, y, random_state=42)\n"
        "df1.sample(10, random_state=42)\n"
        "random.sample([1, 2, 3], 2)\n"
        "fig1, ax1 = plt.subplots()\n"
        "fig1.savefig(FIGURES / '01_a.png')\n"
        "plt.show()\n"
        "fig2, ax2 = plt.subplots()\n"
        "fig2.savefig(FIGURES / '01_b.png')\n"
        "plt.show()\n"
    )
    errors_ok, warnings_ok = check_notebook.problems_in(
        clean_src, path=str(REPO_ROOT / "notebooks/py/01-demo.py"), root=REPO_ROOT
    )
    assert errors_ok == []
    assert warnings_ok == []


def test_post_edit_spec_lint(tmp_path: Path) -> None:
    specs_dir = tmp_path / "specs"
    specs_dir.mkdir()

    bad_spec = specs_dir / "01-eda.md"
    bad_spec.write_text(
        "# 01-eda\n\n- Status: approved\n\n"
        "<!-- Ignore [OPEN: comment] *(proposed)* TBD -->\n"
        "## Goal\n- [OPEN: target] *(proposed)* TBD\n\n## Checks\n\n",
        encoding="utf-8",
    )
    err, warn = post_edit.check_edited_file(
        common.HookContext(root=tmp_path, file_path="specs/01-eda.md")
    )
    assert err == ""
    assert "[OPEN]" in warn
    assert "*(proposed)*" in warn
    assert "## Checks" in warn
    assert "TBD" in warn

    bare_open_spec = specs_dir / "03-bare-open.md"
    bare_open_spec.write_text(
        "# 03-bare-open\n\n- Status: approved\n\n"
        "## Goal\nPending [OPEN]\n\n## Checks\n- Key unique · nb · assert\n",
        encoding="utf-8",
    )
    err_bare, warn_bare = post_edit.check_edited_file(
        common.HookContext(root=tmp_path, file_path="specs/03-bare-open.md")
    )
    assert err_bare == ""
    assert "[OPEN]" in warn_bare

    clean_spec = specs_dir / "02-clean.md"
    clean_spec.write_text(
        "# 02-clean\n\n- Status: approved\n\n"
        "<!-- Template note with [OPEN: ...] and TBD -->\n"
        "## Goal\nConcrete goal.\n\n## Checks\n- Key unique · nb · assert\n",
        encoding="utf-8",
    )
    err2, warn2 = post_edit.check_edited_file(
        common.HookContext(root=tmp_path, file_path="specs/02-clean.md")
    )
    assert err2 == ""
    assert warn2 == ""

    done_spec = specs_dir / "04-done.md"
    done_spec.write_text(
        "# 04-done\n\n- Status: done\n\n## Goal\nDone.\n\n## Checks\n- Key unique · nb · assert\n",
        encoding="utf-8",
    )
    err_done, warn_done = post_edit.check_edited_file(
        common.HookContext(root=tmp_path, file_path="specs/04-done.md")
    )
    assert err_done == ""
    assert warn_done == ""

    bad_done_spec = specs_dir / "06-bad-done.md"
    bad_done_spec.write_text(
        "# 06-bad-done\n\n- Status: done\n\n"
        "## Goal\n- [OPEN: target] *(proposed)* TBD\n\n## Checks\n\n",
        encoding="utf-8",
    )
    err_bd, warn_bd = post_edit.check_edited_file(
        common.HookContext(root=tmp_path, file_path="specs/06-bad-done.md")
    )
    assert err_bd == ""
    assert "Status: done" in warn_bd
    assert "[OPEN]" in warn_bd
    assert "*(proposed)*" in warn_bd
    assert "## Checks" in warn_bd
    assert "TBD" in warn_bd

    missing_status_spec = specs_dir / "05-missing-status.md"
    missing_status_spec.write_text("# 05-missing\n\n## Goal\nOops.\n", encoding="utf-8")
    err_ms, warn_ms = post_edit.check_edited_file(
        common.HookContext(root=tmp_path, file_path="specs/05-missing-status.md")
    )
    assert err_ms == ""
    assert "missing a valid Status header" in warn_ms


def test_session_start_open_and_executed_specs(tmp_path: Path) -> None:
    (tmp_path / "specs").mkdir()
    (tmp_path / "notebooks").mkdir()
    (tmp_path / "docs" / "reports").mkdir(parents=True)

    (tmp_path / "specs" / "01-run.md").write_text("- Status: approved\n## Goal\n", encoding="utf-8")
    (tmp_path / "specs" / "02-reported.md").write_text(
        "- Status: approved\n## Goal\n", encoding="utf-8"
    )
    (tmp_path / "specs" / "03-unrun.md").write_text(
        "- Status: approved\n## Goal\n", encoding="utf-8"
    )
    (tmp_path / "specs" / "04-done.md").write_text("- Status: done\n## Goal\n", encoding="utf-8")

    executed_nb = {"cells": [{"cell_type": "code", "execution_count": 1, "outputs": []}]}
    unrun_nb = {"cells": [{"cell_type": "code", "execution_count": None, "outputs": []}]}
    (tmp_path / "notebooks" / "01-run.ipynb").write_text(json.dumps(executed_nb), encoding="utf-8")
    (tmp_path / "notebooks" / "02-reported.ipynb").write_text(
        json.dumps(executed_nb), encoding="utf-8"
    )
    (tmp_path / "notebooks" / "03-unrun.ipynb").write_text(json.dumps(unrun_nb), encoding="utf-8")
    (tmp_path / "docs" / "reports" / "02-reported.md").write_text("# Report\n", encoding="utf-8")

    summaries, approved = session_start._open_specs(tmp_path)
    assert len(summaries) == 3
    assert all("04-done" not in s for s in summaries)
    assert session_start._executed_open_specs(tmp_path, approved) == ["01-run", "02-reported"]


def test_code_skeleton_passes_notebook_checks() -> None:
    skeleton_path = ASSETS_DIR / "skills" / "code" / "assets" / "skeleton.py"
    skeleton_text = skeleton_path.read_text(encoding="utf-8")
    assert check_notebook.problems_in(skeleton_text, "notebooks/py/01-x.py", root=REPO_ROOT) == (
        [],
        [],
    )


def test_ast_checks_merge_asof_and_wall_clock() -> None:
    bad_asof = (
        "pd.merge_asof(a, b, on='ts')\n"
        "pd.merge_asof(a, b, on='ts', direction='forward')\n"
        "pd.merge_asof(a, b, on='ts', direction='nearest')\n"
        "pd.merge_asof(a, b, on='ts', direction=None)\n"
    )
    warns = ast_checks.check_python_source(bad_asof, include_src_checks=False)
    assert len(warns) == 4
    assert all('merge_asof() without direction="backward"' in w for w in warns)

    bad_none_and_ignore = (
        "df.merge(b, on='id', validate=None)\n"
        "train_test_split(X, y, random_state=None)\n"
        "df.sample(5, random_state=None)\n"
        "repo.merge(branch)  # ast-checks: ignore\n"
    )
    none_warns = ast_checks.check_python_source(bad_none_and_ignore, include_src_checks=False)
    assert len(none_warns) == 3
    assert any("validate=" in w for w in none_warns)
    assert any("train_test_split() without random_state=" in w for w in none_warns)
    assert any("sample() without random_state=" in w for w in none_warns)

    ok_asof = (
        "pd.merge_asof(a, b, on='ts', direction='backward')\n"
        "pd.merge_asof(a, b, on='ts', direction=dir_var)\n"
        "pd.merge_asof(a, b, **kwargs)\n"
    )
    assert ast_checks.check_python_source(ok_asof, include_src_checks=False) == []

    clock_src = (
        "from datetime import datetime as dt_cls\n"
        "x = datetime.now()\n"
        "y = dt.datetime.utcnow()\n"
        "z = date.today()\n"
        "a = dt_cls.now()\n"
        "b = pd.Timestamp.now()\n"
        "c = datetime.today()\n"
    )
    assert ast_checks.check_python_source(clock_src, include_src_checks=False) == []
    clock_warns = ast_checks.check_python_source(clock_src, include_src_checks=True)
    assert len(clock_warns) == 6
    assert any("datetime.now()" in w for w in clock_warns)
    assert any("datetime.utcnow()" in w for w in clock_warns)
    assert any("date.today()" in w for w in clock_warns)
    assert any("dt_cls.now()" in w for w in clock_warns)
    assert any("Timestamp.now()" in w for w in clock_warns)
    assert any("datetime.today()" in w for w in clock_warns)


def test_post_edit_ast_checks_on_src_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(post_edit, "find_project_tool", lambda root, tool: "/fake/ruff")
    monkeypatch.setattr(post_edit, "run_ruff", lambda root, target, ruff_exe=None: (False, []))

    bad_src = tmp_path / "src" / "job.py"
    bad_src.parent.mkdir()
    bad_src.write_text(
        "from datetime import date, datetime\n"
        "import pandas as pd\n"
        "def run(a, b):\n"
        "    d = datetime.now()\n"
        "    t = date.today()\n"
        "    m = a.merge(b, on='id')\n"
        "    n = pd.merge_asof(a, b, on='ts')\n"
        "    try:\n"
        "        s = a.sample(5)\n"
        "    except Exception:\n"
        "        pass\n"
        "    return d, t, m, n, s\n",
        encoding="utf-8",
    )
    err, warn = post_edit.check_edited_file(
        common.HookContext(root=tmp_path, file_path="src/job.py")
    )
    assert err == ""
    assert "Code warnings in src/job.py:" in warn
    assert "datetime.now()" in warn
    assert "date.today()" in warn
    assert "validate=" in warn
    assert 'merge_asof() without direction="backward"' in warn
    assert "sample() without random_state=" in warn
    assert "Silent except" in warn

    clean_src = tmp_path / "src" / "clean.py"
    clean_src.write_text(
        "import pandas as pd\n"
        "def run(a, b, run_date):\n"
        "    m = a.merge(b, on='id', validate='m:1')\n"
        "    n = pd.merge_asof(a, b, on='ts', direction='backward')\n"
        "    s = a.sample(5, random_state=42)\n"
        "    return run_date, m, n, s\n",
        encoding="utf-8",
    )
    err_clean, warn_clean = post_edit.check_edited_file(
        common.HookContext(root=tmp_path, file_path="src/clean.py")
    )
    assert err_clean == ""
    assert warn_clean == ""

    test_file = tmp_path / "tests" / "test_job.py"
    test_file.parent.mkdir()
    test_file.write_text("from datetime import datetime\nx = datetime.now()\n", encoding="utf-8")
    err_t, warn_t = post_edit.check_edited_file(
        common.HookContext(root=tmp_path, file_path="tests/test_job.py")
    )
    assert err_t == ""
    assert warn_t == ""


def test_ast_checks_cli(tmp_path: Path) -> None:
    script = str(ASSETS_DIR / "tools" / "ast_checks.py")

    clean_dir = tmp_path / "clean"
    clean_dir.mkdir()
    (clean_dir / "ok.py").write_text("x = 1\n", encoding="utf-8")
    res_ok = subprocess.run(
        [sys.executable, script, str(clean_dir)], capture_output=True, text=True, check=False
    )
    assert res_ok.returncode == 0
    assert "ok (1 file(s) checked)" in res_ok.stdout

    warn_dir = tmp_path / "warn"
    warn_dir.mkdir()
    (warn_dir / "job.py").write_text(
        "from datetime import datetime\nx = datetime.now()\n", encoding="utf-8"
    )
    res_warn = subprocess.run(
        [sys.executable, script, str(warn_dir)], capture_output=True, text=True, check=False
    )
    assert res_warn.returncode == 0
    assert "WARNING:" in res_warn.stdout
    assert "datetime.now()" in res_warn.stdout

    res_strict = subprocess.run(
        [sys.executable, script, "--strict", str(warn_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_strict.returncode == 1

    res_no_src = subprocess.run(
        [sys.executable, script, "--no-src-checks", "--strict", str(warn_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_no_src.returncode == 0
    assert "ok (1 file(s) checked)" in res_no_src.stdout

    res_missing = subprocess.run(
        [sys.executable, script, str(tmp_path / "does_not_exist.py")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_missing.returncode == 1
    assert "Path not found" in res_missing.stderr

    nb_file = tmp_path / "notebooks" / "py" / "01-eda.py"
    nb_file.parent.mkdir(parents=True)
    nb_file.write_text(
        "from datetime import datetime\nx = datetime.now()\ndf.merge(b, on='id')\n",
        encoding="utf-8",
    )
    res_nb = subprocess.run(
        [sys.executable, script, str(nb_file)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_nb.returncode == 0
    assert "datetime.now()" not in res_nb.stdout
    assert "validate=" in res_nb.stdout

    res_nb_forced = subprocess.run(
        [sys.executable, script, "--src-checks", str(nb_file)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_nb_forced.returncode == 0
    assert "datetime.now()" in res_nb_forced.stdout
    assert "validate=" in res_nb_forced.stdout


# --- Antigravity (agy) hook format ---
def test_agy_parse_payload_and_workspace_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    for key, path in (
        ("Path", ".env"),
        ("TargetFile", "notebooks/01-eda.ipynb"),
        ("AbsolutePath", "src/mod.py"),
    ):
        payload = {
            "workspacePaths": [str(tmp_path)],
            "toolCall": {"name": "read_file", "args": {key: path}},
            "error": "exit status 1",
        }
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
        ctx = common.parse_payload(fmt="agy")
        assert ctx.root == tmp_path.resolve()
        assert ctx.file_path == path
        assert ctx.tool_error == "exit status 1"


def test_agy_pre_tool_cli_contracts(tmp_path: Path) -> None:
    script = str(ASSETS_DIR / "hooks" / "pre_tool.py")
    blocked_cases = [
        {"toolCall": {"name": "read_file", "args": {"Path": ".env"}}},
        {"toolCall": {"name": "read_file", "args": {"Path": "~/.ssh/id_rsa"}}},
        {"toolCall": {"name": "read_file", "args": {"Path": "notebooks/01-eda.ipynb"}}},
        {
            "workspacePaths": [str(tmp_path)],
            "toolCall": {"name": "grep_search", "args": {"Includes": ["*.env"]}},
        },
    ]
    for payload in blocked_cases:
        res = subprocess.run(
            [sys.executable, script, "--format", "agy"],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0
        out = json.loads(res.stdout)
        assert out["decision"] == "deny"
        assert out["reason"]

    for safe_path in ("src/app.py", "notebooks/py/01-eda.py"):
        payload = {
            "workspacePaths": [str(tmp_path)],
            "toolCall": {"name": "read_file", "args": {"Path": safe_path}},
        }
        res = subprocess.run(
            [sys.executable, script, "--format", "agy"],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0
        assert json.loads(res.stdout) == {}


def test_agy_post_edit_and_session_start_cli_contracts(tmp_path: Path) -> None:
    post_script = str(ASSETS_DIR / "hooks" / "post_edit.py")
    session_script = str(ASSETS_DIR / "hooks" / "session_start.py")

    (tmp_path / "specs").mkdir()
    bad_spec = tmp_path / "specs" / "01-bad.md"
    bad_spec.write_text("# 01-bad\n\n- Status: approved\n\n## Goal\nTBD\n", encoding="utf-8")

    err_payload = {
        "workspacePaths": [str(tmp_path)],
        "toolCall": {"name": "edit_file", "args": {"Path": "specs/01-bad.md"}},
        "error": "edit failed",
    }
    res_err = subprocess.run(
        [sys.executable, post_script, "--format", "agy"],
        input=json.dumps(err_payload),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_err.returncode == 0
    assert json.loads(res_err.stdout) == {}

    warn_payload = {
        "workspacePaths": [str(tmp_path)],
        "toolCall": {"name": "edit_file", "args": {"Path": "specs/01-bad.md"}},
    }
    res_warn = subprocess.run(
        [sys.executable, post_script, "--format", "agy"],
        input=json.dumps(warn_payload),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_warn.returncode == 0
    out_warn = json.loads(res_warn.stdout)
    assert "overwriteResult" in out_warn
    assert "TBD" in out_warn["overwriteResult"]

    (tmp_path / "specs" / "context.md").write_text("# Proj\n", encoding="utf-8")
    res_sess = subprocess.run(
        [sys.executable, session_script, "--format", "agy"],
        input=json.dumps({"workspacePaths": [str(tmp_path)]}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_sess.returncode == 0
    sess_out = json.loads(res_sess.stdout)
    msg = sess_out["injectSteps"][0]["systemMessage"]["systemMessage"]
    assert "Project overview: specs/context.md" in msg
    assert "Open specs: 01-bad (approved)" in msg

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    res_empty = subprocess.run(
        [sys.executable, session_script, "--format", "agy"],
        input=json.dumps({"workspacePaths": [str(empty_dir)]}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_empty.returncode == 0
    empty_out = json.loads(res_empty.stdout)
    if empty_out:
        assert "injectSteps" in empty_out


def test_post_edit_check_notebook_resolves_relative_to_hook(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured_cmd: list[str] = []

    class _FakeResult:
        returncode = 0
        stdout = ""
        stderr = ""

    def fake_run(cmd, **kwargs):
        captured_cmd.extend(cmd)
        return _FakeResult()

    monkeypatch.setattr(post_edit, "find_project_tool", lambda root, tool: "/fake/jupytext")
    monkeypatch.setattr(post_edit, "find_venv_tool", lambda root, tool: "/fake/python")
    monkeypatch.setattr(post_edit.subprocess, "run", fake_run)

    nb_py = tmp_path / "notebooks" / "py" / "01-demo.py"
    nb_py.parent.mkdir(parents=True)
    nb_py.write_text("# %%\nx = 1\n", encoding="utf-8")
    ctx = common.HookContext(root=tmp_path, file_path="notebooks/py/01-demo.py")
    err, warn = post_edit._check_notebook(ctx, "notebooks/py/01-demo.py", nb_py, "/fake/ruff")
    assert err == ""
    assert warn == ""
    expected = str(Path(post_edit.__file__).resolve().parents[1] / "tools" / "check_notebook.py")
    assert captured_cmd[1] == expected


def test_check_notebook_read_only_check_mode(tmp_path: Path) -> None:
    nb_py = tmp_path / "notebooks" / "py" / "01-demo.py"
    nb_py.parent.mkdir(parents=True)
    raw_content = "# %% [markdown]\n# # Demo\n# %%\nx=1+2\ndf.merge(b, on='id')\n"
    nb_py.write_text(raw_content, encoding="utf-8")

    errors, warnings = check_notebook.check_one_notebook(str(nb_py), root=tmp_path, check_only=True)
    assert any("ruff format" in e for e in errors)
    assert any("validate=" in w for w in warnings)
    # Strictly read-only: file untouched, no .ipynb created.
    assert nb_py.read_text(encoding="utf-8") == raw_content
    assert not (tmp_path / "notebooks" / "01-demo.ipynb").exists()


def test_check_notebook_pip_install_is_opt_in() -> None:
    src = "# %% [markdown]\n# # Demo\n# %%\nimport nonexistent_pkg_xyz\n"
    errors, warnings = check_notebook.problems_in(src, path="/tmp/nb.py", root=REPO_ROOT)
    assert errors == []
    assert warnings == []


def test_session_start_nbstripout_warning_uses_no_sync(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(session_start, "find_project_tool", lambda root, tool: f"/fake/{tool}")
    monkeypatch.setattr(session_start, "_has_nbstripout_filter", lambda root, git_exe: False)
    warns = session_start._toolchain_warnings(tmp_path)
    assert any("uv run --no-sync nbstripout --install" in w for w in warns)


@pytest.mark.parametrize(
    "cmd",
    [
        "git push --force origin main",
        "git push -f",
        "git push -uf origin main",
        "git reset --hard HEAD~1",
        "git clean -fd",
        "rm -rf /",
        "rm -rf .",
        "rm -r -f src/",
        "rm -rf models",
        "cat .env",
        "head .env.local",
        "cat ~/.ssh/id_rsa",
        "cat notebooks/01-eda.ipynb",
        "cat notebooks/01-git-log.ipynb",
        "head notebooks/02-jupyter-demo.ipynb",
    ],
)
def test_pre_tool_blocks_dangerous_commands(cmd: str, tmp_path: Path) -> None:
    ctx = common.HookContext(root=tmp_path, tool_name="Bash", command=cmd)
    assert pre_tool.denial_reason(ctx) != ""


@pytest.mark.parametrize(
    "cmd",
    [
        "git push --force-with-lease origin feat",
        "cat .env.example",
        "ENV=1 uv run --no-sync pytest",
        "uv run --no-sync python .claude/tools/nb_summary.py notebooks/01-eda.ipynb",
        "git diff notebooks/01-eda.ipynb",
        "uv run jupytext --sync notebooks/py/01-eda.py",
        "rm -rf /tmp/preview-123",
        'rm -f "$OUT"/*.pdf "$OUT"/slide*.png',
    ],
)
def test_pre_tool_allows_safe_commands(cmd: str, tmp_path: Path) -> None:
    ctx = common.HookContext(root=tmp_path, tool_name="Bash", command=cmd)
    assert pre_tool.denial_reason(ctx) == ""


def test_pre_tool_glob_pattern_and_done_spec_immutability(tmp_path: Path) -> None:
    assert (
        pre_tool.denial_reason(
            common.HookContext(root=tmp_path, tool_name="Glob", raw_tool_input={"pattern": "*.env"})
        )
        != ""
    )
    assert (
        pre_tool.denial_reason(
            common.HookContext(
                root=tmp_path, tool_name="Glob", raw_tool_input={"pattern": "**/*.ipynb"}
            )
        )
        != ""
    )
    assert (
        pre_tool.denial_reason(
            common.HookContext(
                root=tmp_path, tool_name="Glob", raw_tool_input={"pattern": ".env.example"}
            )
        )
        == ""
    )

    specs = tmp_path / "specs"
    specs.mkdir()
    (specs / "01-done.md").write_text("# 01-done\n- Status: done\n## Goal\n", encoding="utf-8")
    (specs / "02-open.md").write_text("# 02-open\n- Status: approved\n## Goal\n", encoding="utf-8")

    assert (
        pre_tool.denial_reason(
            common.HookContext(root=tmp_path, tool_name="Edit", file_path="specs/01-done.md")
        )
        != ""
    )
    assert (
        pre_tool.denial_reason(
            common.HookContext(root=tmp_path, tool_name="Read", file_path="specs/01-done.md")
        )
        == ""
    )
    assert (
        pre_tool.denial_reason(
            common.HookContext(root=tmp_path, tool_name="Edit", file_path="specs/02-open.md")
        )
        == ""
    )


def test_agy_run_command_payload_is_gated(tmp_path: Path) -> None:
    script = str(ASSETS_DIR / "hooks" / "pre_tool.py")
    bad = {
        "workspacePaths": [str(tmp_path)],
        "toolCall": {"name": "run_command", "args": {"CommandLine": "git push --force"}},
    }
    res_bad = subprocess.run(
        [sys.executable, script, "--format", "agy"],
        input=json.dumps(bad),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_bad.returncode == 0
    assert json.loads(res_bad.stdout)["decision"] == "deny"

    ok = {
        "workspacePaths": [str(tmp_path)],
        "toolCall": {"name": "run_command", "args": {"CommandLine": "uv run --no-sync pytest"}},
    }
    res_ok = subprocess.run(
        [sys.executable, script, "--format", "agy"],
        input=json.dumps(ok),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_ok.returncode == 0
    assert json.loads(res_ok.stdout) == {}
