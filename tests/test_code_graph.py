"""Unit & smoke tests for `src/sdd4ml/assets/skills/code-graph/scripts`."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ASSETS_DIR = REPO_ROOT / "src" / "sdd4ml" / "assets"
CG_SCRIPTS = ASSETS_DIR / "skills" / "code-graph" / "scripts"
if str(CG_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(CG_SCRIPTS))

from adapters.airflow import AirflowAdapter  # noqa: E402
from adapters.airflow_link import _binop_strings  # noqa: E402
from adapters.script import ScriptAdapter  # noqa: E402
from cli import build_parser, run_pipeline  # noqa: E402
from core.model import DiscoveredFile, ProjectGraph  # noqa: E402
from core.resolve import build_context, resolve_callee  # noqa: E402
from parsing.discover import discover_files, is_blocked  # noqa: E402
from parsing.parse import parse_file  # noqa: E402
from parsing.parse_nb import _strip_magics  # noqa: E402
from render import render_markdown  # noqa: E402


def test_discover_shortest_rel_path_and_jupytext_no_space(tmp_path: Path) -> None:
    a = tmp_path / "a.py"
    a.write_text("#%%\nx = 1\n", encoding="utf-8")
    (tmp_path / "a.ipynb").write_text('{"cells": []}', encoding="utf-8")
    found = discover_files([], tmp_path, tmp_path, [], include_tests=False, no_notebooks=False)
    rels = [f.rel_path for f in found]
    assert "a.py" in rels
    assert "a.ipynb" not in rels


def test_discover_nested_jupytext_pair_and_blocked_symlinks(tmp_path: Path) -> None:
    nested_py = tmp_path / "notebooks" / "py" / "sub" / "01-eda.py"
    nested_py.parent.mkdir(parents=True)
    nested_py.write_text("# %%\nx = 1\n", encoding="utf-8")
    nested_nb = tmp_path / "notebooks" / "sub" / "01-eda.ipynb"
    nested_nb.parent.mkdir(parents=True)
    nested_nb.write_text('{"cells": []}', encoding="utf-8")

    found = discover_files([], tmp_path, tmp_path, [], include_tests=False, no_notebooks=False)
    rels = [f.rel_path for f in found]
    assert "notebooks/py/sub/01-eda.py" in rels
    assert "notebooks/sub/01-eda.ipynb" not in rels

    secret = tmp_path / ".env"
    secret.write_text("SECRET=1\n", encoding="utf-8")
    env_link = tmp_path / "leaked.py"
    env_link.symlink_to(secret)
    assert is_blocked(env_link, tmp_path, tmp_path) is True

    claude_dir = tmp_path / ".claude"
    claude_dir.mkdir()
    claude_file = claude_dir / "hook.py"
    claude_file.write_text("x = 1\n", encoding="utf-8")
    claude_link = tmp_path / "hook_link.py"
    claude_link.symlink_to(claude_file)
    assert is_blocked(claude_link, tmp_path, tmp_path) is True

    agents_dir = tmp_path / ".agents"
    agents_dir.mkdir()
    agents_file = agents_dir / "hook.py"
    agents_file.write_text("x = 1\n", encoding="utf-8")
    agents_link = tmp_path / "agents_hook_link.py"
    agents_link.symlink_to(agents_file)
    assert is_blocked(agents_link, tmp_path, tmp_path) is True


def test_discover_is_blocked_symlink_to_ssh(tmp_path: Path) -> None:
    ssh_dir = Path.home() / ".ssh"
    link = tmp_path / "ssh_link"
    link.symlink_to(ssh_dir)
    assert is_blocked(link, tmp_path, tmp_path) is True


def test_parse_nb_preserves_multiline_string_and_strips_bash_cell() -> None:
    nb_src = 'x = """\n%not_a_magic\n"""\n'
    assert "%not_a_magic" in _strip_magics(nb_src)
    assert "# MAGIC" not in _strip_magics(nb_src)

    bash_cell = "%%bash\necho hi\n"
    stripped = _strip_magics(bash_cell)
    assert all(line.startswith("# MAGIC") for line in stripped.splitlines())


def test_resolve_chained_list_arg_and_staticmethod_self(tmp_path: Path) -> None:
    src = (
        "class Factory:\n"
        "    def __init__(self, items):\n"
        "        self.items = items\n"
        "    def run(self):\n"
        "        return 1\n"
        "    @staticmethod\n"
        "    def helper(self):\n"
        "        return self.run()\n"
        "def caller():\n"
        '    Factory(["a"]).run()\n'
    )
    fp = tmp_path / "mod.py"
    fp.write_text(src, encoding="utf-8")
    pf = parse_file(DiscoveredFile(fp, "mod.py", False))
    assert pf is not None
    ctx = build_context([pf], max_depth=3)

    caller = next(s for s in pf.symbols if s.name == "caller")
    assert resolve_callee('Factory(["a"]).run', "mod.py", ctx, owner=caller) is not None

    helper = next(s for s in pf.symbols if s.name == "helper")
    assert resolve_callee("self.run", "mod.py", ctx, owner=helper) is None


def test_airflow_binop_add_concatenates_without_space() -> None:
    import ast

    expr = ast.parse('"src/" + "train.py"', mode="eval").body
    assert isinstance(expr, ast.BinOp)
    assert _binop_strings(expr)[0] == "src/train.py"


def test_script_adapter_handles_raise_system_exit(tmp_path: Path) -> None:
    src = "def main():\n    return 0\nif __name__ == '__main__':\n    raise SystemExit(main())\n"
    fp = tmp_path / "app.py"
    fp.write_text(src, encoding="utf-8")
    pf = parse_file(DiscoveredFile(fp, "app.py", False))
    assert pf is not None
    ctx = build_context([pf], max_depth=2)
    flows = ScriptAdapter().extract(pf, ctx)
    assert len(flows) == 1
    assert flows[0].nodes[0].badge == "__main__"


def test_end_to_end_pipeline_and_no_notebooks(tmp_path: Path) -> None:
    (tmp_path / "nb.py").write_text("# %%\nprint(1)\n", encoding="utf-8")
    (tmp_path / "main.py").write_text(
        "def helper():\n    return 1\ndef run():\n    helper()\nif __name__ == '__main__':\n    run()\n",
        encoding="utf-8",
    )
    out_dir = tmp_path / "out"
    args = build_parser().parse_args(
        ["--root", str(tmp_path), "--out-dir", str(out_dir), "--name", "demo", "--no-notebooks"]
    )
    graph = run_pipeline(args, cwd=tmp_path)
    assert (out_dir / "demo.html").is_file()
    assert (out_dir / "demo.md").is_file()
    assert graph.counts["skipped"] == 0
    assert all(f.kind != "notebook" for f in graph.flows)


def test_viewer_html_node_unwrapping_and_escape_pin_contract() -> None:
    import re

    viewer = (ASSETS_DIR / "skills" / "code-graph" / "assets" / "viewer.html").read_text(
        encoding="utf-8"
    )
    assert viewer.count("__CODE_GRAPH_JSON__") == 1
    assert "const node = NODE[id].n;" in viewer
    assert "NODE[id].n.label" in viewer
    assert not re.search(r"NODE\[[^\]]+\]\.(?![fn]\b)", viewer)
    assert "pin(null);" not in viewer.split("/* ---------- chrome ---------- */", 1)[1]
    assert "clearPin()" in viewer


def _parse_project(tmp_path: Path, files: dict[str, str]):
    parsed = []
    for rel, src in files.items():
        fp = tmp_path / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(src, encoding="utf-8")
        pf = parse_file(DiscoveredFile(fp, rel, False))
        assert pf is not None
        parsed.append(pf)
    return parsed, build_context(parsed, max_depth=3)


def test_resolve_same_name_package_and_module(tmp_path: Path) -> None:
    _, ctx = _parse_project(
        tmp_path,
        {
            "src/foo/__init__.py": "",
            "src/foo/foo.py": (
                "def run():\n"
                "    return 1\n"
                "class Worker:\n"
                "    def work(self):\n"
                "        return run()\n"
            ),
            "src/foo/utils.py": "def helper():\n    return 2\n",
            "src/other.py": "def run():\n    return 99\n",
            "dags/use_a.py": "from foo import run\nrun()\n",
            "dags/use_b.py": "import foo\nfoo.run()\n",
            "dags/use_c.py": "import foo as f\nf.run()\n",
            "dags/use_d.py": "import foo\nfoo.foo.run()\n",
            "dags/use_e.py": "from foo import foo\nfoo.run()\n",
            "dags/use_f.py": "from foo import Worker\nWorker().work()\n",
            "dags/use_g.py": "import foo\nfoo.Worker().work()\n",
            "dags/use_h.py": "from foo import utils\nutils.helper()\n",
            "dags/use_i.py": "import foo\nfoo.utils.helper()\n",
        },
    )
    run_id = ctx.symbols_by_qualname["src.foo.foo.run"]
    work_id = ctx.symbols_by_qualname["src.foo.foo.Worker.work"]
    helper_id = ctx.symbols_by_qualname["src.foo.utils.helper"]

    assert resolve_callee("run", "dags/use_a.py", ctx) == run_id
    assert resolve_callee("foo.run", "dags/use_b.py", ctx) == run_id
    assert resolve_callee("f.run", "dags/use_c.py", ctx) == run_id
    assert resolve_callee("foo.foo.run", "dags/use_d.py", ctx) == run_id
    assert resolve_callee("foo.run", "dags/use_e.py", ctx) == run_id
    assert resolve_callee("Worker().work", "dags/use_f.py", ctx) == work_id
    assert resolve_callee("foo.Worker().work", "dags/use_g.py", ctx) == work_id
    assert resolve_callee("utils.helper", "dags/use_h.py", ctx) == helper_id
    assert resolve_callee("foo.utils.helper", "dags/use_i.py", ctx) == helper_id

    _, ctx2 = _parse_project(
        tmp_path / "reexport",
        {
            "src/foo/__init__.py": (
                "from .foo import run\nfrom .utils import helper\ndef init_fn():\n    return 0\n"
            ),
            "src/foo/foo.py": ("def run():\n    return 1\ndef only_in_mod():\n    return 3\n"),
            "src/foo/utils.py": "def helper():\n    return 2\n",
            "dags/use_from.py": "from foo import run, helper, init_fn\nrun()\nhelper()\ninit_fn()\n",
            "dags/use_mod.py": "import foo\nfoo.helper()\nfoo.init_fn()\nfoo.only_in_mod()\n",
        },
    )
    assert (
        resolve_callee("run", "dags/use_from.py", ctx2)
        == ctx2.symbols_by_qualname["src.foo.foo.run"]
    )
    assert (
        resolve_callee("helper", "dags/use_from.py", ctx2)
        == ctx2.symbols_by_qualname["src.foo.utils.helper"]
    )
    assert (
        resolve_callee("init_fn", "dags/use_from.py", ctx2)
        == ctx2.symbols_by_qualname["src.foo.init_fn"]
    )
    assert (
        resolve_callee("foo.helper", "dags/use_mod.py", ctx2)
        == ctx2.symbols_by_qualname["src.foo.utils.helper"]
    )
    assert (
        resolve_callee("foo.init_fn", "dags/use_mod.py", ctx2)
        == ctx2.symbols_by_qualname["src.foo.init_fn"]
    )
    assert (
        resolve_callee("foo.only_in_mod", "dags/use_mod.py", ctx2)
        == ctx2.symbols_by_qualname["src.foo.foo.only_in_mod"]
    )


def test_resolve_same_name_root_and_namespace_package(tmp_path: Path) -> None:
    _, ctx = _parse_project(
        tmp_path / "root_pkg",
        {
            "foo/__init__.py": "",
            "foo/foo.py": "def run():\n    return 1\n",
            "other.py": "def run():\n    return 2\n",
            "use_from.py": "from foo import run\nrun()\n",
            "use_mod.py": "import foo\nfoo.run()\n",
        },
    )
    run_id = ctx.symbols_by_qualname["foo.foo.run"]
    assert resolve_callee("run", "use_from.py", ctx) == run_id
    assert resolve_callee("foo.run", "use_mod.py", ctx) == run_id

    _, ns_ctx = _parse_project(
        tmp_path / "ns_pkg",
        {
            "src/bar/bar.py": "def run():\n    return 1\n",
            "src/bar/sub.py": "def helper():\n    return 2\n",
            "other.py": "def run():\n    return 9\n",
            "use_from.py": "from bar import run\nrun()\n",
            "use_self.py": "from bar import bar\nbar.run()\n",
            "use_sub.py": "from bar import sub\nsub.helper()\n",
        },
    )
    bar_run = ns_ctx.symbols_by_qualname["src.bar.bar.run"]
    sub_helper = ns_ctx.symbols_by_qualname["src.bar.sub.helper"]
    assert resolve_callee("run", "use_from.py", ns_ctx) == bar_run
    assert resolve_callee("bar.run", "use_self.py", ns_ctx) == bar_run
    assert resolve_callee("sub.helper", "use_sub.py", ns_ctx) == sub_helper


def test_resolve_same_name_ambiguity_stays_unresolved(tmp_path: Path) -> None:
    _, dup_ctx = _parse_project(
        tmp_path / "dup",
        {
            "src/foo/__init__.py": "def dup():\n    return 1\n",
            "src/foo/foo.py": "def dup():\n    return 2\n",
            "use.py": "from foo import dup\ndup()\n",
        },
    )
    assert resolve_callee("dup", "use.py", dup_ctx) is None

    _, conflict_ctx = _parse_project(
        tmp_path / "conflict",
        {
            "src/foo/__init__.py": "",
            "src/foo/foo.py": "def run():\n    return 1\n",
            "other/foo.py": "def run():\n    return 2\n",
            "use.py": "from foo import run\nrun()\n",
        },
    )
    assert resolve_callee("run", "use.py", conflict_ctx) is None

    _, sibling_ctx = _parse_project(
        tmp_path / "sibling",
        {
            "src/foo.py": "def run():\n    return 1\n",
            "src/foo/foo.py": "def run():\n    return 2\n",
            "use.py": "from foo import run\nrun()\n",
        },
    )
    assert resolve_callee("run", "use.py", sibling_ctx) is None


def test_airflow_match_module_same_name_package(tmp_path: Path) -> None:
    parsed, ctx = _parse_project(
        tmp_path,
        {
            "src/etl/__init__.py": "",
            "src/etl/etl.py": "def main():\n    return 0\n",
            "dags/dag.py": (
                "from airflow import DAG\n"
                "from airflow.operators.bash import BashOperator\n"
                "with DAG(dag_id='etl_dag'):\n"
                "    run = BashOperator(task_id='run', bash_command='python -m etl')\n"
            ),
        },
    )
    dag_pf = next(pf for pf in parsed if pf.path == "dags/dag.py")
    flows = AirflowAdapter().extract(dag_pf, ctx)
    assert len(flows) == 1
    assert flows[0].nodes[0].target_file == "src/etl/etl.py"


def _write_demo_dag_project(root: Path) -> None:
    files = {
        "src/extract.py": (
            "def helper():\n"
            '    print("x")\n'
            "    return len([1])\n"
            "\n"
            "def main():\n"
            '    """Fetch raw events from warehouse. Writes partitioned parquet."""\n'
            "    helper()\n"
            '    print("done")\n'
            "\n"
            'if __name__ == "__main__":\n'
            "    main()\n"
        ),
        "src/feat_user.py": (
            "def main():\n"
            '    """Build user aggregates."""\n'
            '    print("u")\n'
            "\n"
            'if __name__ == "__main__":\n'
            "    main()\n"
        ),
        "src/feat_item.py": ("def main():\n    print('i')\n"),
        "src/train.py": (
            "def score():\n"
            "    return abs(-1)\n"
            "\n"
            "def train_model():\n"
            '    """Train gradient boosted model. Logs metrics."""\n'
            "    score()\n"
            '    print("trained")\n'
        ),
        "dags/pipeline.py": (
            "from airflow import DAG\n"
            "from airflow.operators.bash import BashOperator\n"
            "from airflow.operators.empty import EmptyOperator\n"
            "from airflow.operators.python import PythonOperator\n"
            "from src.train import train_model\n"
            "\n"
            "include_items = True\n"
            'with DAG(dag_id="demo_pipeline"):\n'
            '    extract = BashOperator(task_id="extract", bash_command="python src/extract.py")\n'
            '    feat_user = BashOperator(task_id="feat_user", bash_command="python src/feat_user.py")\n'
            "    if include_items:\n"
            '        feat_item = BashOperator(task_id="feat_item", bash_command="python src/feat_item.py")\n'
            '    train = PythonOperator(task_id="train", python_callable=train_model)\n'
            '    end = EmptyOperator(task_id="end")\n'
            "    extract >> [feat_user, feat_item] >> train >> end\n"
        ),
    }
    for rel, content in files.items():
        fp = root / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")


def _split_gfm_cells(line: str) -> list[str]:
    import re

    inner = line.strip().removeprefix("|").removesuffix("|")
    return re.split(r"(?<!\\)\|", inner)


def _assert_gfm_tables_valid(md: str) -> None:
    lines = md.splitlines()
    i = 0
    while i < len(lines):
        if lines[i].startswith("|") and lines[i].endswith("|"):
            expected = len(_split_gfm_cells(lines[i]))
            j = i + 1
            while j < len(lines) and lines[j].startswith("|") and lines[j].endswith("|"):
                assert len(_split_gfm_cells(lines[j])) == expected, f"Bad column count: {lines[j]}"
                j += 1
            assert j > i + 1, f"Table missing separator row: {lines[i]}"
            i = j
        else:
            i += 1


def test_render_markdown_diagram_stages_purpose_and_counts(tmp_path: Path) -> None:
    _write_demo_dag_project(tmp_path)
    out_dir = tmp_path / "out"
    args = build_parser().parse_args(
        ["--root", str(tmp_path), "--out-dir", str(out_dir), "--name", "demo"]
    )
    graph = run_pipeline(args, cwd=tmp_path)
    md = (out_dir / "demo.md").read_text(encoding="utf-8")
    lines = md.splitlines()

    assert lines[0] == "# demo — code graph"
    assert lines[1] == graph.summary_line
    assert "## Primary flow: `demo_pipeline`" in md
    assert "```mermaid\nflowchart TD\n" in md

    mermaid_block = md.split("```mermaid\n", 1)[1].split("\n```", 1)[0]
    for expected in (
        '  n1["extract"]',
        '  n2["feat_user"]',
        '  n3["feat_item (if include_items)"]',
        '  n4["train"]',
        '  n5["end"]',
        "  n1 --> n2",
        "  n1 --> n3",
        "  n2 --> n4",
        "  n3 --> n4",
        "  n4 --> n5",
    ):
        assert expected in mermaid_block

    stage_rows = [
        "| 1 | `extract` (`BashOperator`, `dags/pipeline.py:9`) | Fetch raw events from warehouse. |",
        "| 2 \\|\\| | `feat_user` (`BashOperator`, `dags/pipeline.py:10`) | Build user aggregates. |",
        "| 2 \\|\\| | `feat_item` (`BashOperator`, `dags/pipeline.py:12`) [if `include_items`] | - |",
        "| 3 | `train` (`PythonOperator`, `dags/pipeline.py:13`) | Train gradient boosted model. |",
        "| 4 | `end` (`EmptyOperator`, `dags/pipeline.py:14`) | - |",
    ]
    for row in stage_rows:
        assert row in md
    assert "Writes partitioned parquet." not in md
    assert "Logs metrics." not in md

    c = graph.counts
    assert "- **Flow shape:** 5 tasks, 5 edges, 4 stages" in md
    assert (
        f"- **Codebase totals:** {c['files']} files, {c['flows']} flows, "
        f"{c['symbols']} symbols, {c['calls']} calls ({c['skipped']} skipped)"
    ) in md
    assert "- **Parallel groups:** 1 (Stage 2: `feat_user` || `feat_item`)" in md
    assert "- **Conditional tasks:** 1 (`feat_item` [if `include_items`])" in md
    assert "- **Cycles:** 0" in md

    complexity_rows = [
        "| 1 | `src/extract.py` | 2 | 4 | 3 |",
        "| 2 \\|\\| | `src/feat_user.py` | 1 | 1 | 1 |",
        "| 2 \\|\\| | `src/feat_item.py` | 1 | 1 | 1 |",
        "| 3 | `src/train.py` | 2 | 3 | 2 |",
        "| 4 | - | 0 | 0 | 0 |",
    ]
    for row in complexity_rows:
        assert row in md
    _assert_gfm_tables_valid(md)


def test_render_markdown_cycles_and_taskgroup(tmp_path: Path) -> None:
    dag_file = tmp_path / "dags" / "cyclic.py"
    dag_file.parent.mkdir(parents=True)
    dag_file.write_text(
        "from airflow import DAG\n"
        "from airflow.operators.empty import EmptyOperator\n"
        "from airflow.utils.task_group import TaskGroup\n"
        'with DAG(dag_id="cyclic_dag"):\n'
        '    with TaskGroup(group_id="prep"):\n'
        '        a = EmptyOperator(task_id="a")\n'
        '        b = EmptyOperator(task_id="b")\n'
        "    a >> b >> a\n",
        encoding="utf-8",
    )
    out_dir = tmp_path / "out"
    args = build_parser().parse_args(
        ["--root", str(tmp_path), "--out-dir", str(out_dir), "--name", "cyclic"]
    )
    run_pipeline(args, cwd=tmp_path)
    md = (out_dir / "cyclic.md").read_text(encoding="utf-8")

    assert "-. cycle .->" in md
    assert "- **Cycles:** 1 (`b` -> `a`)" in md
    assert "(prep)" in md
    _assert_gfm_tables_valid(md)


def test_render_markdown_empty_graph() -> None:
    graph = ProjectGraph(
        name="empty",
        counts={"files": 0, "flows": 0, "symbols": 0, "calls": 0, "skipped": 0},
        max_depth=4,
        adapters=[],
        files=[],
        symbols={},
        flows=[],
    )
    md = render_markdown(graph)
    lines = md.splitlines()
    assert lines[0] == "# empty — code graph"
    assert lines[1] == graph.summary_line
    assert "No execution flows found." in md
    assert "## At a glance" in md
    assert "0 flows" in md


def test_render_markdown_byte_identical_reruns(tmp_path: Path) -> None:
    import os
    import subprocess

    proj = tmp_path / "proj"
    _write_demo_dag_project(proj)
    cli = CG_SCRIPTS / "cli.py"
    out1, out2 = tmp_path / "out1", tmp_path / "out2"
    for seed, out in (("1", out1), ("42", out2)):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        subprocess.run(
            [
                sys.executable,
                str(cli),
                "--root",
                str(proj),
                "--out-dir",
                str(out),
                "--name",
                "proj",
            ],
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )
    assert (out1 / "proj.md").read_bytes() == (out2 / "proj.md").read_bytes()
    assert (out1 / "proj.html").read_bytes() == (out2 / "proj.html").read_bytes()


def test_decorated_adapter_route_paths_cli_names_and_shared_router(tmp_path: Path) -> None:
    from adapters.decorated import DecoratedAdapter

    parsed, ctx = _parse_project(
        tmp_path,
        {
            "src/api.py": (
                "from fastapi import FastAPI\n"
                "app = FastAPI()\n"
                '@app.get("/health")\n'
                "def health():\n"
                "    return {'ok': True}\n"
            ),
            "src/routes.py": (
                "from .app import router\n"
                '@router.post("/score")\n'
                "def score():\n"
                "    return {'s': 1}\n"
            ),
            "src/cli_app.py": (
                "import typer\n"
                "cli = typer.Typer()\n"
                '@cli.command("train")\n'
                "def run_train():\n"
                "    return 0\n"
            ),
        },
    )
    adapter = DecoratedAdapter()
    badges = {
        flow.title: flow.nodes[0].badge
        for pf in parsed
        if adapter.matches(pf)
        for flow in adapter.extract(pf, ctx)
    }
    assert badges["src.api.health"] == "GET /health"
    assert badges["src.routes.score"] == "POST /score"
    assert badges["src.cli_app.run_train"] == "CLI train"


def test_render_markdown_multi_flow_deps_and_pure_library(tmp_path: Path) -> None:
    # Multi-flow project: All flows + Module dependencies + Shared symbols.
    lib_root = tmp_path / "multi"
    for rel, content in {
        "src/core.py": "def shared():\n    return 1\n",
        "src/job_a.py": (
            "from src.core import shared\ndef main():\n    shared()\nif __name__ == '__main__':\n    main()\n"
        ),
        "src/job_b.py": (
            "from src.core import shared\ndef main():\n    shared()\nif __name__ == '__main__':\n    main()\n"
        ),
    }.items():
        fp = lib_root / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")
    out_dir = tmp_path / "out_multi"
    args = build_parser().parse_args(
        ["--root", str(lib_root), "--out-dir", str(out_dir), "--name", "multi"]
    )
    run_pipeline(args, cwd=lib_root)
    md = (out_dir / "multi.md").read_text(encoding="utf-8")
    assert "## All flows" in md
    assert "## Module dependencies" in md
    assert "flowchart LR" in md
    assert "## Shared symbols (blast radius)" in md
    assert "src.core.shared" in md
    _assert_gfm_tables_valid(md)

    # Pure library repo (0 execution flows) still emits deps + shared symbols.
    pure_root = tmp_path / "pure"
    for rel, content in {
        "lib/base.py": "def calc():\n    return 1\n",
        "lib/use.py": "from lib.base import calc\ndef run():\n    return calc()\n",
    }.items():
        fp = pure_root / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")
    out_pure = tmp_path / "out_pure"
    args_pure = build_parser().parse_args(
        ["--root", str(pure_root), "--out-dir", str(out_pure), "--name", "pure"]
    )
    run_pipeline(args_pure, cwd=pure_root)
    pure_md = (out_pure / "pure.md").read_text(encoding="utf-8")
    assert "No execution flows found." in pure_md
    assert "## Module dependencies" in pure_md
    assert "## Shared symbols (blast radius)" in pure_md
    _assert_gfm_tables_valid(pure_md)


def test_viewer_html_has_blast_radius_toggle() -> None:
    viewer = (ASSETS_DIR / "skills" / "code-graph" / "assets" / "viewer.html").read_text(
        encoding="utf-8"
    )
    assert "Blast radius" in viewer
    assert "collectBlast" in viewer


def test_script_guard_delegation_anywhere_and_bootstrap_steps(tmp_path: Path) -> None:
    # Delegated local call not at the end of guard body, with pre-main setup & post-main exit.
    parsed, ctx = _parse_project(
        tmp_path / "mid",
        {
            "job.py": (
                "import logging\n"
                "import sys\n"
                "def setup():\n"
                "    return 1\n"
                "def parse_args():\n"
                "    return {}\n"
                "def work():\n"
                "    return 2\n"
                "def run_job(args):\n"
                "    return work()\n"
                'if __name__ == "__main__":\n'
                "    logging.basicConfig()\n"
                "    setup()\n"
                "    args = parse_args()\n"
                "    rc = run_job(args)\n"
                "    sys.exit(rc)\n"
            )
        },
    )
    flows = ScriptAdapter().extract(parsed[0], ctx)
    assert len(flows) == 1
    node = flows[0].nodes[0]
    assert node.target_symbol_id == ctx.symbols_by_qualname["job.run_job"]
    assert [s.callee for s in node.steps] == ["work"]
    assert [s.callee for s in node.bootstrap_steps] == [
        "logging.basicConfig",
        "setup",
        "parse_args",
    ]
    assert all(s.condition == "" for s in node.bootstrap_steps)

    # try/with delegation ignores except-branch local calls; wrappers excluded; arg calls kept.
    parsed2, ctx2 = _parse_project(
        tmp_path / "wrapped",
        {
            "app.py": (
                "import asyncio\n"
                "import contextlib\n"
                "def parse_args():\n"
                "    return 1\n"
                "def handle_err():\n"
                "    return 0\n"
                "def cleanup():\n"
                "    return 0\n"
                "def main(args):\n"
                "    return args\n"
                'if __name__ == "__main__":\n'
                "    with contextlib.nullcontext():\n"
                "        try:\n"
                "            raise SystemExit(asyncio.run(main(parse_args())))\n"
                "        except Exception:\n"
                "            handle_err()\n"
                "    cleanup()\n"
            )
        },
    )
    node2 = ScriptAdapter().extract(parsed2[0], ctx2)[0].nodes[0]
    assert node2.target_symbol_id == ctx2.symbols_by_qualname["app.main"]
    assert [s.callee for s in node2.bootstrap_steps] == ["contextlib.nullcontext", "parse_args"]

    # Nested wrappers with no pre-main calls yield empty bootstrap_steps.
    parsed3, ctx3 = _parse_project(
        tmp_path / "pure_wrap",
        {
            "w.py": (
                "import asyncio\n"
                "def main():\n"
                "    return 0\n"
                'if __name__ == "__main__":\n'
                "    raise SystemExit(asyncio.run(main()))\n"
            )
        },
    )
    node3 = ScriptAdapter().extract(parsed3[0], ctx3)[0].nodes[0]
    assert node3.target_symbol_id == ctx3.symbols_by_qualname["w.main"]
    assert node3.bootstrap_steps == []

    # Mutually exclusive branches calling different local functions keep guard as flow root.
    parsed4, ctx4 = _parse_project(
        tmp_path / "branch",
        {
            "b.py": (
                "mode = 'train'\n"
                "def train():\n"
                "    return 1\n"
                "def evaluate():\n"
                "    return 2\n"
                'if __name__ == "__main__":\n'
                "    if mode == 'train':\n"
                "        train()\n"
                "    else:\n"
                "        evaluate()\n"
            )
        },
    )
    node4 = ScriptAdapter().extract(parsed4[0], ctx4)[0].nodes[0]
    assert node4.target_symbol_id is None
    conds = {s.callee: s.condition for s in node4.steps}
    assert conds["train"] == "mode == 'train'"
    assert conds["evaluate"] == "not mode == 'train'"
    assert all("__main__" not in s.condition for s in node4.steps)

    # Guard with `raise ValueError(helper())` does not delegate to helper().
    parsed5, ctx5 = _parse_project(
        tmp_path / "raise_val",
        {
            "r.py": (
                "def helper():\n"
                "    return 'err'\n"
                'if __name__ == "__main__":\n'
                "    raise ValueError(helper())\n"
            )
        },
    )
    node5 = ScriptAdapter().extract(parsed5[0], ctx5)[0].nodes[0]
    assert node5.target_symbol_id is None


def test_script_guard_suppresses_main_condition_and_keeps_inner(tmp_path: Path) -> None:
    parsed, ctx = _parse_project(
        tmp_path,
        {
            "root_guard.py": (
                "import os\n"
                "flag = True\n"
                'if __name__ == "__main__":\n'
                "    os.getenv('X')\n"
                "    if flag:\n"
                "        print('yes')\n"
                "    else:\n"
                "        print('no')\n"
                "else:\n"
                "    print('imported')\n"
            ),
            "delegated_cond.py": (
                "debug = True\n"
                "def enable_debug():\n"
                "    return 1\n"
                "def main():\n"
                "    return 0\n"
                'if __name__ == "__main__":\n'
                "    if debug:\n"
                "        enable_debug()\n"
                "    main()\n"
            ),
        },
    )
    rg = next(pf for pf in parsed if pf.path == "root_guard.py")
    rg_node = ScriptAdapter().extract(rg, ctx)[0].nodes[0]
    assert [s.callee for s in rg_node.steps] == ["os.getenv", "print", "print"]
    assert rg_node.steps[0].condition == ""
    assert rg_node.steps[1].condition == "flag"
    assert rg_node.steps[2].condition == "not flag"
    assert all("__main__" not in s.condition for s in rg_node.steps)
    # module_calls on the parsed file must not be mutated in place.
    assert any("__main__" in c.condition for c in rg.module_calls)

    dc = next(pf for pf in parsed if pf.path == "delegated_cond.py")
    dc_node = ScriptAdapter().extract(dc, ctx)[0].nodes[0]
    assert [s.callee for s in dc_node.bootstrap_steps] == ["enable_debug"]
    assert dc_node.bootstrap_steps[0].condition == "debug"
    assert dc_node.condition == ""


def test_render_markdown_transitive_flow_reachability(tmp_path: Path) -> None:
    proj = tmp_path / "reach"
    for rel, content in {
        "src/core.py": "def shared():\n    return 1\n",
        "src/mid.py": (
            "from src.core import shared\n"
            "def transform():\n"
            "    return shared()\n"
            "def cyc_a():\n"
            "    return cyc_b()\n"
            "def cyc_b():\n"
            "    shared()\n"
            "    return cyc_a()\n"
        ),
        "src/extract.py": (
            "from src.mid import transform\n"
            "def main():\n"
            "    return transform()\n"
            'if __name__ == "__main__":\n'
            "    main()\n"
        ),
        "src/api.py": (
            "from fastapi import FastAPI\n"
            "from src.core import shared\n"
            "app = FastAPI()\n"
            "def _api_helper():\n"
            "    return shared()\n"
            '@app.get("/health")\n'
            "def health():\n"
            "    return {'ok': True}\n"
            '@app.post("/score")\n'
            "def score():\n"
            "    return _api_helper()\n"
        ),
        "dags/pipe.py": (
            "from airflow import DAG\n"
            "from airflow.operators.bash import BashOperator\n"
            'with DAG(dag_id="pipe"):\n'
            '    extract = BashOperator(task_id="extract", bash_command="python src/extract.py")\n'
        ),
    }.items():
        fp = proj / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")

    out_dir = tmp_path / "out"
    args = build_parser().parse_args(
        ["--root", str(proj), "--out-dir", str(out_dir), "--name", "reach"]
    )
    run_pipeline(args, cwd=proj)
    md = (out_dir / "reach.md").read_text(encoding="utf-8")
    assert "## Shared symbols (blast radius)" in md
    shared_row = next(line for line in md.splitlines() if "`src.core.shared`" in line)
    assert "`pipe`" in shared_row
    assert "`src/extract.py — main`" in shared_row
    assert "`src.api.score`" in shared_row
    assert "`src.api.health`" not in shared_row
    _assert_gfm_tables_valid(md)


def test_airflow_task_details_capture_and_xss_escape(tmp_path: Path) -> None:
    from render import render_html

    long_cmd = "echo " + "x" * 500
    proj = tmp_path / "ops"
    files = {
        "src/train.py": "def train_model(lr=0.1):\n    return lr\n",
        "dags/ops_dag.py": (
            "from functools import partial\n"
            "from airflow import DAG\n"
            "from airflow.operators.bash import BashOperator\n"
            "from airflow.operators.empty import EmptyOperator\n"
            "from airflow.operators.python import PythonOperator\n"
            "from airflow.providers.cncf.kubernetes.operators.pod import KubernetesPodOperator\n"
            "from src.train import train_model\n"
            "\n"
            "extra_cfg = {'retries': 2}\n"
            'with DAG(dag_id="ops_dag") as d:\n'
            "    bash = BashOperator(\n"
            '        task_id="bash",\n'
            '        bash_command="""\n'
            "            python src/train.py\n"
            "            echo '</script><img src=x onerror=alert(1)>'\n"
            '        """,\n'
            "        dag=d,\n"
            "    )\n"
            "    pos = BashOperator('pos_task', bash_command='echo hi')\n"
            f'    long_t = BashOperator(task_id="long_t", bash_command="{long_cmd}")\n'
            "    k8s = KubernetesPodOperator(\n"
            '        task_id="k8s",\n'
            '        image="ml/train:1.0",\n'
            '        cmds=["python", "-m"],\n'
            '        arguments=["src.train", "--epochs", "5"],\n'
            "    )\n"
            "    py_plain = PythonOperator(\n"
            '        task_id="py_plain",\n'
            "        python_callable=train_model,\n"
            "        op_args=[1],\n"
            "        op_kwargs={'lr': 0.05},\n"
            "        **extra_cfg,\n"
            "    )\n"
            "    py_partial = PythonOperator(\n"
            '        task_id="py_partial",\n'
            "        python_callable=partial(train_model, lr=0.01),\n"
            "    )\n"
            "    py_ext = PythonOperator(\n"
            '        task_id="py_ext",\n'
            "        python_callable=external_fn,\n"
            "    )\n"
            '    empty = EmptyOperator(task_id="empty")\n'
            "    bash >> pos >> long_t >> k8s >> py_plain >> py_partial >> py_ext >> empty\n"
        ),
    }
    for rel, content in files.items():
        fp = proj / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")

    out_dir = tmp_path / "out"
    args = build_parser().parse_args(
        ["--root", str(proj), "--out-dir", str(out_dir), "--name", "ops"]
    )
    graph = run_pipeline(args, cwd=proj)
    nodes = {n.label: n for n in graph.flows[0].nodes}

    assert "task_id" not in nodes["bash"].details
    assert "dag" not in nodes["bash"].details
    assert nodes["bash"].details["bash_command"].startswith("python src/train.py\n")

    assert "args" not in nodes["pos_task"].details
    assert nodes["pos_task"].details["bash_command"] == "'echo hi'" or (
        nodes["pos_task"].details["bash_command"] == "echo hi"
    )

    assert len(nodes["long_t"].details["bash_command"]) == 400
    assert nodes["long_t"].details["bash_command"].endswith("…")

    assert nodes["k8s"].details["image"] == "ml/train:1.0"
    assert nodes["k8s"].details["cmds"] == "['python', '-m']"
    assert nodes["k8s"].details["arguments"] == "['src.train', '--epochs', '5']"

    assert "python_callable" not in nodes["py_plain"].details
    assert nodes["py_plain"].details["op_args"] == "[1]"
    assert nodes["py_plain"].details["op_kwargs"] == "{'lr': 0.05}"
    assert nodes["py_plain"].details["**kwargs"] == "extra_cfg"

    assert nodes["py_partial"].details["python_callable"] == "partial(train_model, lr=0.01)"
    assert nodes["py_ext"].details["python_callable"] == "external_fn"
    assert nodes["empty"].details == {}

    html = render_html(graph)
    payload_chunk = html.split('<script id="code-graph-data" type="application/json">', 1)[1].split(
        "</script>", 1
    )[0]
    assert "</script>" not in payload_chunk
    assert "<\\/script>" in payload_chunk
    assert "<img src=x onerror=alert(1)>" in payload_chunk  # inside JSON string, not raw HTML


def test_viewer_html_legend_assign_via_details_and_security() -> None:
    viewer = (ASSETS_DIR / "skills" / "code-graph" / "assets" / "viewer.html").read_text(
        encoding="utf-8"
    )
    # Legend/help modal and triggers.
    for token in (
        'id="help-backdrop"',
        'id="help-panel"',
        'id="btn-help"',
        'id="btn-help-mob"',
        'id="btn-help-close"',
        "Legend &amp; Help",
        "Kind colors",
        "Map tiers &amp; edges",
        "Call &amp; node badges",
        "setHelp",
        'e.key === "?"',
    ):
        assert token in viewer

    # Assignments demoted to neutral/detail styling.
    assign_rule = next(ln for ln in viewer.splitlines() if ln.startswith(".badge.assign{"))
    assert "--ok" not in assign_rule
    assert "--surface-subtle" in assign_rule
    assert "--text-muted" in assign_rule

    # Truncated via badge with full hover tooltip, task details, and bootstrap rendering.
    for token in (
        "function viaBadge(via)",
        'b.title = "callback · " + via;',
        "function assignBadge(val)",
        "const DETAIL_PRIO =",
        "function detailsTable(detObj)",
        "function bootOf(n)",
        "Pre-main bootstrap (",
    ):
        assert token in viewer

    # Security: strict offline CSP and no unsafe DOM sinks or web storage.
    assert "default-src 'none'" in viewer
    for forbidden in (
        "innerHTML",
        "outerHTML",
        "document.write",
        "insertAdjacentHTML",
        "localStorage",
        "sessionStorage",
    ):
        assert forbidden not in viewer
