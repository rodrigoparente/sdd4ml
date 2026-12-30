"""Decorated-entrypoint adapter: CLI commands and HTTP / WebSocket route handlers."""

from __future__ import annotations

import ast

from core.ast_utils import kwarg, literal_str
from core.model import Flow, FlowNode, ParsedFile, Symbol
from core.resolve import ProjectContext, symbol_steps

_CLI_NAMES = frozenset({"command", "callback"})
_API_NAMES = frozenset(
    {"get", "post", "put", "delete", "patch", "options", "head", "websocket", "route", "api_route"}
)
_CLI_IMPORTS = frozenset({"click", "typer"})
_API_IMPORTS = frozenset({"fastapi", "flask", "starlette", "litestar", "sanic", "quart", "aiohttp"})


def _has_import(parsed: ParsedFile, prefixes: frozenset[str]) -> bool:
    return any(i.module.split(".", 1)[0] in prefixes for i in parsed.imports)


def _decorator_label(node: ast.expr | None, *, kind: str) -> str:
    if not isinstance(node, ast.Call):
        return ""
    first = literal_str(node.args[0]) if node.args else ""
    if kind == "api":
        return first or literal_str(kwarg(node, "path")) or literal_str(kwarg(node, "rule"))
    return first or literal_str(kwarg(node, "name"))


def _match(sym: Symbol, *, allow_cli: bool, allow_api: bool) -> tuple[str, str, str]:
    """(kind, decorator name, route/command label) from the first matching decorator."""
    for idx, name in enumerate(sym.decorators):
        node = sym.decorator_nodes[idx] if idx < len(sym.decorator_nodes) else None
        if allow_cli and name in _CLI_NAMES:
            return "cli", name, _decorator_label(node, kind="cli")
        if name in _API_NAMES:
            label = _decorator_label(node, kind="api")
            # Also recognize shared routers/blueprints without direct framework import.
            if allow_api or label.startswith("/"):
                return "api", name, label
    return "", "", ""


def _handler_badge(kind: str, deco: str, label: str) -> str:
    prefix = deco.upper() if kind == "api" else "CLI"
    return f"{prefix} {label}" if label else prefix


class DecoratedAdapter:
    """One single-node flow per CLI / API handler."""

    name = "decorated"

    def matches(self, parsed: ParsedFile) -> bool:
        allow_cli = _has_import(parsed, _CLI_IMPORTS)
        allow_api = _has_import(parsed, _API_IMPORTS)
        return any(_match(s, allow_cli=allow_cli, allow_api=allow_api)[0] for s in parsed.symbols)

    def extract(self, parsed: ParsedFile, ctx: ProjectContext) -> list[Flow]:
        allow_cli = _has_import(parsed, _CLI_IMPORTS)
        allow_api = _has_import(parsed, _API_IMPORTS)
        flows: list[Flow] = []
        for sym in parsed.symbols:
            kind, deco, label = _match(sym, allow_cli=allow_cli, allow_api=allow_api)
            if not kind:
                continue
            node = FlowNode(
                f"handler:{sym.id}",
                sym.qualname,
                "handler",
                parsed.path,
                sym.line,
                _handler_badge(kind, deco, label),
                target_symbol_id=sym.id,
                docstring=sym.docstring,
                steps=symbol_steps(sym, ctx),
            )
            flows.append(
                Flow(
                    f"flow:{kind}:{parsed.path}:{sym.line}:{sym.qualname}",
                    sym.qualname,
                    kind,
                    self.name,
                    parsed.path,
                    sym.line,
                    sym.docstring,
                    [node],
                )
            )
        return flows
