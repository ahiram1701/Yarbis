"""Yarbis como servidor MCP (`yarbis mcp-serve`): otros agentes usan sus herramientas.

Expone las herramientas integradas que tienen sentido fuera de una conversacion
(ficheros, git, memoria, web). Cada llamada pasa por el ToolExecutor real: politica
de permisos, WorkspaceGuard y auditoria. No hay humano para aprobar, asi que lo
que necesitaria aprobacion se deniega. Por defecto el modo es `plan` (solo
lectura); `--mode accept_edits` permite escribir dentro del workspace.
"""

from __future__ import annotations

import uuid
from typing import Any

import mcp_types as types
from mcp.server.lowlevel import Server

from yarbis import __version__
from yarbis.core.messages import ToolUseBlock
from yarbis.permissions import Mode, PermissionPolicy, WorkspaceGuard
from yarbis.runtime import Runtime
from yarbis.tools.base import ToolContext
from yarbis.tools.executor import ToolExecutor, deny_all

# Herramientas que dependen de una conversacion o de un humano: no se exponen.
HIDDEN = {"spawn_agent", "wait_agents", "list_agents", "forge_propose_tool", "todo_write", "use_skill"}


async def _ignore(_event: Any) -> None:
    return None


def build_server(runtime: Runtime, mode: Mode = Mode.PLAN) -> Server[Any]:
    registry = runtime.registry.subset(n for n in runtime.registry.names() if n not in HIDDEN)
    policy = PermissionPolicy(mode=mode, rules=runtime.settings.permissions.rules())

    async def audit(entry: dict[str, object]) -> None:
        await runtime.store.audit(str(entry.get("kind", "event")), {**entry, "via": "mcp-serve"})

    executor = ToolExecutor(registry, policy, approver=deny_all, audit=audit)
    workspace = WorkspaceGuard(runtime.workspace_path())

    async def list_tools(_ctx: Any, _params: Any) -> types.ListToolsResult:
        tools = []
        for spec in registry.specs():
            definition = registry.get(spec.name)
            read_only = definition is not None and str(definition.risk) == "read"
            tools.append(
                types.Tool(
                    name=spec.name,
                    description=spec.description,
                    input_schema=spec.input_schema,
                    annotations=types.ToolAnnotations(read_only_hint=read_only),
                )
            )
        return types.ListToolsResult(tools=tools)

    async def call_tool(_ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        ctx = ToolContext(
            workspace=workspace,
            run_id=uuid.uuid4().hex,
            store=runtime.store,
            checkpoints=runtime.checkpoints,
        )
        call = ToolUseBlock(id=uuid.uuid4().hex, name=params.name, input=dict(params.arguments or {}))
        [result] = await executor.execute([call], ctx, _ignore)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=result.content)], is_error=result.is_error
        )

    return Server(
        "yarbis",
        version=__version__,
        instructions="Herramientas de Yarbis: ficheros del workspace, git, memoria y web.",
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )


async def serve_stdio(runtime: Runtime, mode: Mode = Mode.PLAN) -> None:
    from mcp.server.stdio import stdio_server

    server = build_server(runtime, mode)
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())
