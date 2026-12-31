"""Serialize a ProjectGraph to the offline HTML viewer and a Markdown summary."""

from __future__ import annotations

import json
import re
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.model import Flow, FlowEdge, FlowNode, ParsedFile, ProjectGraph, StepItem, Symbol

PLACEHOLDER = "__CODE_GRAPH_JSON__"
VIEWER_TEMPLATE = Path(__file__).resolve().parent.parent / "assets" / "viewer.html"
_CTRL = {"\n": "\\n", "\r": "\\r", "\t": "\\t"}


# -- HTML ---------------------------------------------------------------------------


def safe_json_for_html(payload: dict[str, Any]) -> str:
    """Deterministic ASCII JSON that cannot break out of a `<script>` element.

    Both escapes stay valid JSON, so the viewer can `JSON.parse` the text unchanged
    (`ensure_ascii` already escapes U+2028/U+2029).
    """
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return raw.replace("</", "<\\/").replace("<!--", "\\u003c!--")


def render_html(graph: ProjectGraph, template_path: Path = VIEWER_TEMPLATE) -> str:
    template = template_path.read_text(encoding="utf-8")
    if template.count(PLACEHOLDER) != 1:
        raise RuntimeError(f"Template must contain {PLACEHOLDER} exactly once: {template_path}")
    return template.replace(PLACEHOLDER, safe_json_for_html(graph.to_dict()))


# -- Markdown -----------------------------------------------------------------------


def _esc(text: str) -> str:
    """Escape control characters so every Markdown entry stays on one line."""
    return "".join(
        _CTRL.get(c) or (f"\\x{ord(c):02x}" if ord(c) < 0x20 or ord(c) == 0x7F else c) for c in text
    )


_KIND_RANK = {"dag": 0, "notebook": 1, "api": 2, "cli": 2, "script": 3}


@dataclass(frozen=True)
class _FlowLayout:
    ordered_nodes: list[FlowNode]
    stages: list[tuple[int, list[FlowNode]]]
    forward_edges: list[FlowEdge]
    cycle_edges: list[FlowEdge]


def _md_cell(text: str) -> str:
    """Escape control characters and GFM table pipes for Markdown table cells."""
    return _esc(text).replace("|", "\\|")


def _md_code(text: str) -> str:
    escaped = _md_cell(text)
    if "`" in escaped:
        pad = " " if escaped.startswith("`") or escaped.endswith("`") else ""
        return f"``{pad}{escaped}{pad}``"
    return f"`{escaped}`"


def _mermaid_label(text: str) -> str:
    return _esc(text).replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")


def _plural(count: int, singular: str, plural: str | None = None) -> str:
    return f"{count} {singular if count == 1 else (plural or singular + 's')}"


def _first_sentence(doc: str) -> str:
    for block in re.split(r"\n\s*\n", (doc or "").strip()):
        para = " ".join(block.split())
        if not para:
            continue
        match = re.match(r"^(.*?[.!?])(?:\s+|$)", para)
        return match.group(1) if match else para
    return ""


def _select_primary_flow(graph: ProjectGraph) -> Flow | None:
    if not graph.flows:
        return None
    sub_flow_ids = {n.sub_flow_id for fl in graph.flows for n in fl.nodes if n.sub_flow_id}
    return min(
        graph.flows,
        key=lambda fl: (
            _KIND_RANK.get(fl.kind, 4),
            fl.id in sub_flow_ids,
            -len(fl.nodes),
            -len(fl.edges),
            fl.file,
            fl.line,
            fl.id,
        ),
    )


def _topo_order(flow: Flow, valid_edges: list[FlowEdge]) -> list[str]:
    idx = {n.id: i for i, n in enumerate(flow.nodes)}
    adj: dict[str, list[str]] = {n.id: [] for n in flow.nodes}
    indeg = dict.fromkeys(idx, 0)
    for e in valid_edges:
        if e.kind != "cycle":
            adj[e.source].append(e.target)
            indeg[e.target] += 1
    ready = [n.id for n in flow.nodes if indeg[n.id] == 0]
    order: list[str] = []
    seen: set[str] = set()
    while ready:
        ready.sort(key=idx.__getitem__)
        u = ready.pop(0)
        order.append(u)
        seen.add(u)
        for v in adj[u]:
            indeg[v] -= 1
            if indeg[v] == 0:
                ready.append(v)
    order.extend(n.id for n in flow.nodes if n.id not in seen)
    return order


def _dedupe_sorted_edges(edges: list[FlowEdge], stage_pos: dict[str, int]) -> list[FlowEdge]:
    ordered = sorted(
        edges, key=lambda e: (stage_pos[e.source], stage_pos[e.target], e.source, e.target)
    )
    out: list[FlowEdge] = []
    seen: set[tuple[str, str]] = set()
    for e in ordered:
        pair = (e.source, e.target)
        if pair not in seen:
            seen.add(pair)
            out.append(e)
    return out


def _layout_flow(flow: Flow) -> _FlowLayout:
    by_id = {n.id: n for n in flow.nodes}
    valid_edges: list[FlowEdge] = []
    seen_keys: set[tuple[str, str, str]] = set()
    for e in flow.edges:
        key = (e.source, e.target, e.kind)
        if e.source in by_id and e.target in by_id and key not in seen_keys:
            seen_keys.add(key)
            valid_edges.append(e)

    topo_ids = _topo_order(flow, valid_edges)
    pos = {nid: i for i, nid in enumerate(topo_ids)}
    forward_raw: list[FlowEdge] = []
    cycle_raw: list[FlowEdge] = []
    for e in valid_edges:
        if e.kind == "cycle" or pos[e.source] >= pos[e.target]:
            cycle_raw.append(e)
        else:
            forward_raw.append(e)

    fwd_adj: dict[str, list[str]] = {nid: [] for nid in topo_ids}
    for e in forward_raw:
        fwd_adj[e.source].append(e.target)
    depth = dict.fromkeys(topo_ids, 0)
    for u in topo_ids:
        for v in fwd_adj[u]:
            depth[v] = max(depth[v], depth[u] + 1)

    buckets: dict[int, list[FlowNode]] = {}
    for nid in topo_ids:
        buckets.setdefault(depth[nid], []).append(by_id[nid])
    stages = [(d + 1, buckets[d]) for d in sorted(buckets)]
    ordered_nodes = [n for _, grp in stages for n in grp]
    stage_pos = {n.id: i for i, n in enumerate(ordered_nodes)}
    return _FlowLayout(
        ordered_nodes=ordered_nodes,
        stages=stages,
        forward_edges=_dedupe_sorted_edges(forward_raw, stage_pos),
        cycle_edges=_dedupe_sorted_edges(cycle_raw, stage_pos),
    )


def _stage_label(stage_num: int, node: FlowNode, *, is_parallel: bool) -> str:
    base = f"{stage_num} ({_md_cell(node.group)})" if node.group else str(stage_num)
    return f"{base} \\|\\|" if is_parallel else base


def _main_symbol(pf: ParsedFile) -> Symbol | None:
    return next(
        (
            s
            for s in reversed(pf.symbols)
            if s.name == "main" and not s.is_method and s.parent_symbol_id is None
        ),
        None,
    )


def _node_docstring(
    node: FlowNode,
    graph: ProjectGraph,
    files_by_path: dict[str, ParsedFile],
    flows_by_id: dict[str, Flow],
) -> str:
    if node.target_file:
        pf = files_by_path.get(node.target_file)
        if pf and (main_sym := _main_symbol(pf)) and main_sym.docstring:
            return main_sym.docstring
        if node.sub_flow_id and (sub := flows_by_id.get(node.sub_flow_id)) and sub.nodes:
            sub_sym_id = sub.nodes[0].target_symbol_id
            if sub_sym_id and (sub_sym := graph.symbols.get(sub_sym_id)) and sub_sym.docstring:
                return sub_sym.docstring
        return pf.docstring if pf and pf.docstring else ""
    if (
        node.target_symbol_id
        and (sym := graph.symbols.get(node.target_symbol_id))
        and sym.docstring
    ):
        return sym.docstring
    return node.docstring


def _node_purpose(
    node: FlowNode,
    graph: ProjectGraph,
    files_by_path: dict[str, ParsedFile],
    flows_by_id: dict[str, Flow],
) -> str:
    sentence = _first_sentence(_node_docstring(node, graph, files_by_path, flows_by_id))
    return _md_cell(sentence) if sentence else "-"


def _node_steps(node: FlowNode, flows_by_id: dict[str, Flow]) -> list[StepItem]:
    if own := [*node.bootstrap_steps, *node.steps]:
        return own
    if node.sub_flow_id and (sub := flows_by_id.get(node.sub_flow_id)):
        return [s for sn in sub.nodes for s in (*sn.bootstrap_steps, *sn.steps)]
    return []


def _count_steps(steps: list[StepItem]) -> tuple[int, int]:
    total = 0
    external = 0
    stack = list(steps)
    while stack:
        step = stack.pop()
        total += 1
        if not step.is_internal:
            external += 1
        if step.children:
            stack.extend(step.children)
    return total, external


def _target_script(node: FlowNode, symbols: dict[str, Symbol]) -> str | None:
    if node.target_file:
        return node.target_file
    if node.target_symbol_id and (sym := symbols.get(node.target_symbol_id)):
        return sym.file
    return None if node.kind == "task" else node.file


def _render_mermaid(layout: _FlowLayout) -> list[str]:
    id_map = {n.id: f"n{i}" for i, n in enumerate(layout.ordered_nodes, start=1)}
    lines = ["```mermaid", "flowchart TD"]
    for node in layout.ordered_nodes:
        text = f"{node.label} (if {node.condition})" if node.condition else node.label
        lines.append(f'  {id_map[node.id]}["{_mermaid_label(text)}"]')
    for e in layout.forward_edges:
        lines.append(f"  {id_map[e.source]} --> {id_map[e.target]}")
    for e in layout.cycle_edges:
        lines.append(f"  {id_map[e.source]} -. cycle .-> {id_map[e.target]}")
    lines.append("```")
    return lines


def _render_stage_table(
    layout: _FlowLayout,
    graph: ProjectGraph,
    files_by_path: dict[str, ParsedFile],
    flows_by_id: dict[str, Flow],
) -> list[str]:
    lines = ["### Stages", "", "| Stage | Task | Purpose |", "| --- | --- | --- |"]
    for stage_num, nodes in layout.stages:
        is_par = len(nodes) > 1
        for node in nodes:
            op = node.operator or node.badge
            loc = _md_code(f"{node.file}:{node.line}")
            meta = f"{_md_code(op)}, {loc}" if op else loc
            cond = f" [if {_md_code(node.condition)}]" if node.condition else ""
            task_cell = f"{_md_code(node.label)} ({meta}){cond}"
            purpose = _node_purpose(node, graph, files_by_path, flows_by_id)
            lines.append(
                f"| {_stage_label(stage_num, node, is_parallel=is_par)} | {task_cell} | {purpose} |"
            )
    return lines


def _shape_bullets(primary: Flow, layout: _FlowLayout, graph: ProjectGraph) -> list[str]:
    n_tasks = len(layout.ordered_nodes)
    n_edges = len(layout.forward_edges) + len(layout.cycle_edges)
    n_stages = len(layout.stages)
    c = graph.counts
    bullets = [
        f"- **Flow shape:** {_plural(n_tasks, 'task')}, {_plural(n_edges, 'edge')}, "
        f"{_plural(n_stages, 'stage')}",
        f"- **Codebase totals:** {_plural(c['files'], 'file')}, {_plural(c['flows'], 'flow')}, "
        f"{_plural(c['symbols'], 'symbol')}, {_plural(c['calls'], 'call')} "
        f"({c['skipped']} skipped)",
    ]
    par_groups = [
        f"Stage {s}: " + " || ".join(_md_code(n.label) for n in nodes)
        for s, nodes in layout.stages
        if len(nodes) > 1
    ]
    bullets.append(
        f"- **Parallel groups:** {len(par_groups)} ({'; '.join(par_groups)})"
        if par_groups
        else "- **Parallel groups:** 0"
    )
    conds = [
        f"{_md_code(n.label)} [if {_md_code(n.condition)}]"
        for n in layout.ordered_nodes
        if n.condition
    ]
    bullets.append(
        f"- **Conditional tasks:** {len(conds)} ({', '.join(conds)})"
        if conds
        else "- **Conditional tasks:** 0"
    )
    by_id = {n.id: n for n in layout.ordered_nodes}
    cycles = [
        f"{_md_code(by_id[e.source].label)} -> {_md_code(by_id[e.target].label)}"
        for e in layout.cycle_edges
    ]
    bullets.append(
        f"- **Cycles:** {len(cycles)} ({', '.join(cycles)})" if cycles else "- **Cycles:** 0"
    )
    sub_ids = {n.sub_flow_id for n in primary.nodes if n.sub_flow_id}
    others = [
        f"{_md_code(fl.title)} ({fl.kind})"
        for fl in graph.flows
        if fl.id != primary.id and fl.id not in sub_ids
    ]
    if others:
        bullets.append(f"- **Other flows:** {len(others)} ({', '.join(others)})")
    return bullets


def _render_at_a_glance(
    primary: Flow,
    layout: _FlowLayout,
    graph: ProjectGraph,
    files_by_path: dict[str, ParsedFile],
    flows_by_id: dict[str, Flow],
) -> list[str]:
    lines = ["## At a glance", "", *_shape_bullets(primary, layout, graph)]
    lines.extend(
        [
            "",
            "### Complexity by stage",
            "",
            "| Stage | Script | Functions | Call steps (recursive) | External calls |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for stage_num, nodes in layout.stages:
        is_par = len(nodes) > 1
        for node in nodes:
            script = _target_script(node, graph.symbols)
            script_cell = _md_code(script) if script else "-"
            fn_count = (
                len(files_by_path[script].symbols) if script and script in files_by_path else 0
            )
            step_count, ext_count = _count_steps(_node_steps(node, flows_by_id))
            lines.append(
                f"| {_stage_label(stage_num, node, is_parallel=is_par)} | {script_cell} "
                f"| {fn_count} | {step_count} | {ext_count} |"
            )
    return lines


def _record_file_edge(
    edges: dict[tuple[str, str], dict[str, int]],
    valid_files: set[str],
    src: str,
    dst: str,
    name: str,
) -> None:
    if not src or not dst or src == dst or src not in valid_files or dst not in valid_files:
        return
    bucket = edges.setdefault((src, dst), {})
    bucket[name] = bucket.get(name, 0) + 1


def _collect_step_edges(
    steps: list[StepItem],
    flow_file: str,
    symbols: dict[str, Symbol],
    valid_files: set[str],
    edges: dict[tuple[str, str], dict[str, int]],
) -> None:
    for step in steps:
        if step.target_symbol_id and (sym := symbols.get(step.target_symbol_id)):
            _record_file_edge(edges, valid_files, flow_file, sym.file, sym.name)


def _file_edges(graph: ProjectGraph) -> list[tuple[str, str, int, list[str]]]:
    """Deterministic file -> file edges mirroring viewer.html's `fileEdges()`."""
    valid_files = {pf.path for pf in graph.files}
    raw: dict[tuple[str, str], dict[str, int]] = {}
    for sym in graph.sorted_symbols():
        for call in sym.calls:
            if call.target_symbol_id and (tgt := graph.symbols.get(call.target_symbol_id)):
                _record_file_edge(raw, valid_files, sym.file, tgt.file, tgt.name)
    for fl in graph.flows:
        for node in fl.nodes:
            if node.target_file:
                label = node.target_file.rsplit("/", 1)[-1]
                _record_file_edge(raw, valid_files, fl.file, node.target_file, label)
            if node.target_symbol_id and (tgt := graph.symbols.get(node.target_symbol_id)):
                _record_file_edge(raw, valid_files, fl.file, tgt.file, tgt.name)
            _collect_step_edges(node.bootstrap_steps, fl.file, graph.symbols, valid_files, raw)
            _collect_step_edges(node.steps, fl.file, graph.symbols, valid_files, raw)

    out: list[tuple[str, str, int, list[str]]] = []
    for (src, dst), fns in sorted(raw.items()):
        total = sum(fns.values())
        top = [
            f"{name} ×{cnt}" if cnt > 1 else name
            for name, cnt in sorted(fns.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
        ]
        out.append((src, dst, total, top))
    return out


def _flow_target_modules(fl: Flow, symbols: dict[str, Symbol]) -> list[str]:
    mods: set[str] = set()
    for node in fl.nodes:
        if node.target_file and node.target_file != fl.file:
            mods.add(node.target_file)
        if (
            node.target_symbol_id
            and (sym := symbols.get(node.target_symbol_id))
            and sym.file != fl.file
        ):
            mods.add(sym.file)
        stack = [*node.bootstrap_steps, *node.steps]
        while stack:
            step = stack.pop()
            if (
                step.target_symbol_id
                and (sym := symbols.get(step.target_symbol_id))
                and sym.file != fl.file
            ):
                mods.add(sym.file)
            if step.children:
                stack.extend(step.children)
    return sorted(mods)


def _render_all_flows(graph: ProjectGraph) -> list[str]:
    if len(graph.flows) <= 1:
        return []
    lines = [
        "",
        "## All flows",
        "",
        "| Flow | Kind | Entry | Nodes | Calls into modules |",
        "| --- | --- | --- | --- | --- |",
    ]
    for fl in graph.flows:
        mods = _flow_target_modules(fl, graph.symbols)
        mods_cell = ", ".join(_md_code(m) for m in mods) if mods else "-"
        lines.append(
            f"| {_md_code(fl.title)} | {_md_cell(fl.kind)} | "
            f"{_md_code(f'{fl.file}:{fl.line}')} | {len(fl.nodes)} | {mods_cell} |"
        )
    return lines


def _render_module_dependencies(graph: ProjectGraph) -> list[str]:
    edges = _file_edges(graph)
    if not edges:
        return []
    lines = ["", "## Module dependencies"]
    files = sorted({f for src, dst, _, _ in edges for f in (src, dst)})
    if len(files) <= 25:
        id_map = {path: f"f{i}" for i, path in enumerate(files, start=1)}
        lines.extend(["", "```mermaid", "flowchart LR"])
        for path in files:
            lines.append(f'  {id_map[path]}["{_mermaid_label(path)}"]')
        for src, dst, total, _ in edges:
            lines.append(f"  {id_map[src]} -->|{total}| {id_map[dst]}")
        lines.append("```")
    lines.extend(
        [
            "",
            "| From | Calls into | Calls | Top functions |",
            "| --- | --- | --- | --- |",
        ]
    )
    for src, dst, total, top in edges:
        top_cell = ", ".join(_md_code(t) for t in top) if top else "-"
        lines.append(f"| {_md_code(src)} | {_md_code(dst)} | {total} | {top_cell} |")
    return lines


def _build_flow_reach_index(
    graph: ProjectGraph,
) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    sym_flows: dict[str, set[str]] = {}
    parent_flows: dict[str, set[str]] = {}
    for fl in graph.flows:
        for node in fl.nodes:
            if node.target_symbol_id:
                sym_flows.setdefault(node.target_symbol_id, set()).add(fl.id)
            if node.sub_flow_id:
                parent_flows.setdefault(node.sub_flow_id, set()).add(fl.id)
            for step in (*node.bootstrap_steps, *node.steps):
                if step.target_symbol_id:
                    sym_flows.setdefault(step.target_symbol_id, set()).add(fl.id)
    return sym_flows, parent_flows


def _ancestor_flows(
    seed: set[str], parent_flows: dict[str, set[str]], flows_by_id: dict[str, Flow]
) -> set[str]:
    visited = {fid for fid in seed if fid in flows_by_id}
    queue = deque(visited)
    while queue:
        fid = queue.popleft()
        for parent in parent_flows.get(fid, ()):
            if parent in flows_by_id and parent not in visited:
                visited.add(parent)
                queue.append(parent)
    return visited


def _reached_flow_titles(
    sym: Symbol,
    graph: ProjectGraph,
    flows_by_id: dict[str, Flow],
    sym_flows: dict[str, set[str]],
    parent_flows: dict[str, set[str]],
) -> list[str]:
    visited_syms = {sym.id}
    queue = deque([sym.id])
    reached: set[str] = set()
    while queue:
        sid = queue.popleft()
        reached.update(sym_flows.get(sid, ()))
        for cb in graph.symbols[sid].called_by:
            if cb.kind == "function" and cb.caller_id in graph.symbols:
                if cb.caller_id not in visited_syms:
                    visited_syms.add(cb.caller_id)
                    queue.append(cb.caller_id)
            elif cb.flow_id and cb.flow_id in flows_by_id:
                reached.add(cb.flow_id)
    expanded = _ancestor_flows(reached, parent_flows, flows_by_id)
    return sorted({flows_by_id[fid].title for fid in expanded})


def _render_shared_symbols(graph: ProjectGraph) -> list[str]:
    ranked = sorted(
        (sym for sym in graph.symbols.values() if sym.called_by),
        key=lambda s: (-len(s.called_by), s.file, s.line, s.qualname),
    )[:15]
    if not ranked:
        return []
    flows_by_id = {fl.id: fl for fl in graph.flows}
    sym_flows, parent_flows = _build_flow_reach_index(graph)
    lines = [
        "",
        "## Shared symbols (blast radius)",
        "",
        "| Symbol | Location | Callers | Reached from flows |",
        "| --- | --- | --- | --- |",
    ]
    for sym in ranked:
        flow_labels = _reached_flow_titles(sym, graph, flows_by_id, sym_flows, parent_flows)
        flows_cell = ", ".join(_md_code(lbl) for lbl in flow_labels) if flow_labels else "-"
        lines.append(
            f"| {_md_code(sym.qualname)} | {_md_code(f'{sym.file}:{sym.line}')} "
            f"| {len(sym.called_by)} | {flows_cell} |"
        )
    return lines


def render_markdown(graph: ProjectGraph) -> str:
    """Human-readable summary whose second line equals the payload's `meta.summary`."""
    out = [f"# {_esc(graph.name)} — code graph", graph.summary_line]
    primary = _select_primary_flow(graph)
    if primary is None:
        c = graph.counts
        out.extend(
            [
                "",
                "No execution flows found.",
                "",
                "## At a glance",
                "",
                f"- **Codebase totals:** {_plural(c['files'], 'file')}, "
                f"{_plural(c['flows'], 'flow')}, {_plural(c['symbols'], 'symbol')}, "
                f"{_plural(c['calls'], 'call')} ({c['skipped']} skipped)",
            ]
        )
    else:
        files_by_path = {pf.path: pf for pf in graph.files}
        flows_by_id = {fl.id: fl for fl in graph.flows}
        layout = _layout_flow(primary)
        out.extend(
            [
                "",
                f"## Primary flow: {_md_code(primary.title)} "
                f"({primary.kind} — {_md_code(f'{primary.file}:{primary.line}')})",
                "",
                *_render_mermaid(layout),
                "",
                *_render_stage_table(layout, graph, files_by_path, flows_by_id),
                "",
                *_render_at_a_glance(primary, layout, graph, files_by_path, flows_by_id),
            ]
        )

    out.extend(_render_all_flows(graph))
    out.extend(_render_module_dependencies(graph))
    out.extend(_render_shared_symbols(graph))
    return "\n".join(out).rstrip() + "\n"
