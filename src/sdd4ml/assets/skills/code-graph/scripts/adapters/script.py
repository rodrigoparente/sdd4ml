"""Script adapter: `__main__` guards and top-level scripts that call project code."""

from __future__ import annotations

import ast
from dataclasses import replace

from core.ast_utils import iter_compound_children, unparse
from core.model import CallRef, Flow, FlowNode, ParsedFile, StepItem, Symbol
from core.resolve import ProjectContext, build_call_steps, symbol_steps

_Candidate = tuple[ast.Call, Symbol, bool, set[tuple[int, int]]]
_TRY_NODES = (ast.Try, ast.TryStar)


def _is_main_guard(stmt: ast.stmt) -> bool:
    """`if __name__ == "__main__":` (either operand order)."""
    if not isinstance(stmt, ast.If) or not isinstance(cmp := stmt.test, ast.Compare):
        return False
    if len(cmp.ops) != 1 or not isinstance(cmp.ops[0], ast.Eq) or len(cmp.comparators) != 1:
        return False
    sides = {
        (type(n), getattr(n, "id", getattr(n, "value", None)))
        for n in (cmp.left, cmp.comparators[0])
    }
    return sides == {(ast.Name, "__name__"), (ast.Constant, "__main__")}


def _is_exit_or_run_wrapper(call: ast.Call) -> bool:
    if len(call.args) != 1:
        return False
    f = call.func
    if isinstance(f, ast.Name):
        return f.id in {"SystemExit", "exit"}
    return (
        isinstance(f, ast.Attribute)
        and isinstance(f.value, ast.Name)
        and (f.value.id, f.attr) in {("sys", "exit"), ("asyncio", "run")}
    )


def _unwrap_call(expr: ast.expr) -> tuple[ast.Call | None, set[tuple[int, int]]]:
    """Unwrap `await`, `sys.exit(...)`, `asyncio.run(...)`, `SystemExit(...)`, `exit(...)`."""
    cur: ast.expr = expr
    wrappers: set[tuple[int, int]] = set()
    while True:
        if isinstance(cur, ast.Await):
            cur = cur.value
            continue
        if isinstance(cur, ast.Call) and _is_exit_or_run_wrapper(cur):
            wrappers.add((cur.lineno, cur.col_offset))
            cur = cur.args[0]
            continue
        break
    return (cur if isinstance(cur, ast.Call) else None), wrappers


def _stmt_delegated_call(stmt: ast.stmt) -> tuple[ast.Call | None, set[tuple[int, int]]]:
    if isinstance(stmt, ast.Expr):
        return _unwrap_call(stmt.value)
    if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
        return _unwrap_call(stmt.value) if stmt.value is not None else (None, set())
    if (
        isinstance(stmt, ast.Raise)
        and isinstance(stmt.exc, ast.Call)
        and isinstance(stmt.exc.func, ast.Name)
        and stmt.exc.func.id == "SystemExit"
        and len(stmt.exc.args) == 1
    ):
        return _unwrap_call(stmt.exc)
    return None, set()


def _collect_guard_candidates(
    stmts: list[ast.stmt],
    local_syms: dict[str, str],
    ctx: ProjectContext,
    *,
    direct: bool,
    out: list[_Candidate],
) -> None:
    for stmt in stmts:
        call, wrappers = _stmt_delegated_call(stmt)
        if (
            call is not None
            and isinstance(call.func, ast.Name)
            and (sid := local_syms.get(call.func.id))
            and (sym := ctx.symbols.get(sid)) is not None
        ):
            out.append((call, sym, direct, wrappers))
        elif isinstance(stmt, (ast.With, ast.AsyncWith)):
            _collect_guard_candidates(stmt.body, local_syms, ctx, direct=direct, out=out)
        elif isinstance(stmt, _TRY_NODES):
            _collect_guard_candidates(stmt.body, local_syms, ctx, direct=direct, out=out)
            _collect_guard_candidates(stmt.orelse, local_syms, ctx, direct=direct, out=out)
            for handler in stmt.handlers:
                _collect_guard_candidates(handler.body, local_syms, ctx, direct=False, out=out)
            _collect_guard_candidates(stmt.finalbody, local_syms, ctx, direct=False, out=out)
        elif isinstance(stmt, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Match)):
            _collect_guard_candidates(
                list(iter_compound_children(stmt)), local_syms, ctx, direct=False, out=out
            )


def _main_guard(
    parsed: ParsedFile, ctx: ProjectContext
) -> tuple[ast.If | None, ast.Call | None, Symbol | None, set[tuple[int, int]]]:
    """The last `__main__` guard and the local function it delegates to (anywhere in body)."""
    guard = next((s for s in reversed(parsed.tree.body) if _is_main_guard(s)), None)
    if not isinstance(guard, ast.If) or not guard.body:
        return None, None, None, set()
    candidates: list[_Candidate] = []
    _collect_guard_candidates(
        guard.body, ctx.file_local_symbols.get(parsed.path, {}), ctx, direct=True, out=candidates
    )
    direct_cands = [c for c in candidates if c[2]]
    if direct_cands:
        main_cands = [c for c in direct_cands if c[1].name == "main"]
        call, sym, _, wrappers = (main_cands or direct_cands)[-1]
        return guard, call, sym, wrappers
    if len({c[1].id for c in candidates}) == 1:
        call, sym, _, wrappers = candidates[-1]
        return guard, call, sym, wrappers
    return guard, None, None, set()


def _strip_and_node(node: ast.expr, target_dump: str) -> tuple[ast.expr | None, bool]:
    if ast.dump(node) == target_dump:
        return None, True
    if not (isinstance(node, ast.BoolOp) and isinstance(node.op, ast.And)):
        return node, False
    kept: list[ast.expr] = []
    removed = False
    for val in node.values:
        sub, sub_removed = _strip_and_node(val, target_dump)
        removed = removed or sub_removed
        if sub is not None:
            kept.append(sub)
    if not removed:
        return node, False
    if not kept:
        return None, True
    return (kept[0] if len(kept) == 1 else ast.BoolOp(op=ast.And(), values=kept)), True


def _strip_guard_cond(cond: str, guard_cond: str) -> str:
    if not cond or not guard_cond:
        return cond
    if cond == guard_cond:
        return ""
    try:
        cond_node = ast.parse(cond, mode="eval").body
        target_node = ast.parse(guard_cond, mode="eval").body
    except SyntaxError:
        return cond
    res, removed = _strip_and_node(cond_node, ast.dump(target_node))
    if not removed:
        return cond
    return unparse(res) if res is not None else ""


def _guard_body_calls(guard: ast.If, parsed: ParsedFile) -> list[CallRef]:
    start = guard.body[0].lineno
    end = guard.body[-1].end_lineno or guard.body[-1].lineno
    guard_cond = unparse(guard.test)
    return [
        replace(c, condition=_strip_guard_cond(c.condition, guard_cond))
        for c in parsed.module_calls
        if start <= c.line <= end
    ]


def _pre_main_calls(
    guard_calls: list[CallRef], main_call: ast.Call, wrappers: set[tuple[int, int]]
) -> list[CallRef]:
    main_pos = (main_call.lineno, main_call.col_offset)
    arg_call_pos = {
        (n.lineno, n.col_offset)
        for expr in [*main_call.args, *(kw.value for kw in main_call.keywords)]
        for n in ast.walk(expr)
        if isinstance(n, ast.Call)
    }
    return [
        c
        for c in guard_calls
        if ((c.line, c.col) < main_pos and (c.line, c.col) not in wrappers)
        or (not c.via and (c.line, c.col) in arg_call_pos)
    ]


def _make_flow(
    pf: ParsedFile,
    line: int,
    badge: str,
    steps: list[StepItem],
    sym: Symbol | None = None,
    *,
    bootstrap_steps: list[StepItem] | None = None,
    condition: str = "",
) -> Flow:
    doc = (sym.docstring if sym else "") or pf.docstring
    node = FlowNode(
        f"entry:{sym.id}" if sym else f"entry:{pf.path}:{line}",
        sym.qualname if sym else pf.path,
        "entrypoint",
        pf.path,
        line,
        badge,
        target_symbol_id=sym.id if sym else None,
        condition=condition,
        docstring=doc,
        steps=steps,
        bootstrap_steps=bootstrap_steps or [],
    )
    suffix = f":{sym.name}" if sym else ""
    title = f"{pf.path} — {sym.name}" if sym else pf.path
    return Flow(
        f"flow:script:{pf.path}:{line}{suffix}",
        title,
        "script",
        "script",
        pf.path,
        line,
        doc,
        [node],
    )


class ScriptAdapter:
    """Executable plain-Python files; pure library modules produce no flow."""

    name = "script"

    def matches(self, parsed: ParsedFile) -> bool:
        return parsed.kind == "python"

    def extract(self, parsed: ParsedFile, ctx: ProjectContext) -> list[Flow]:
        guard, main_call, sym, wrappers = _main_guard(parsed, ctx)
        if guard is not None:
            guard_calls = _guard_body_calls(guard, parsed)
            if sym is not None and main_call is not None:
                boot_calls = _pre_main_calls(guard_calls, main_call, wrappers)
                boot_steps = build_call_steps(boot_calls, ctx) if boot_calls else []
                main_pos = (main_call.lineno, main_call.col_offset)
                call_cond = next(
                    (c.condition for c in guard_calls if not c.via and (c.line, c.col) == main_pos),
                    "",
                )
                return [
                    _make_flow(
                        parsed,
                        sym.line,
                        "__main__",
                        symbol_steps(sym, ctx),
                        sym,
                        bootstrap_steps=boot_steps,
                        condition=call_cond,
                    )
                ]
            return [
                _make_flow(parsed, guard.lineno, "__main__", build_call_steps(guard_calls, ctx))
            ]

        calls = parsed.module_calls
        if parsed.path in ctx.referenced_script_files:  # run by an Airflow task
            main_id = ctx.file_local_symbols.get(parsed.path, {}).get("main")
            if not calls and main_id in ctx.symbols:
                main = ctx.symbols[main_id]
                return [_make_flow(parsed, main.line, "script", symbol_steps(main, ctx), main)]
        elif not calls or not (parsed.explicit or any(c.is_internal for c in calls)):
            return []
        return [_make_flow(parsed, 1, "top-level", build_call_steps(calls, ctx))]
