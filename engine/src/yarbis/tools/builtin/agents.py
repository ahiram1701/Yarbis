"""Herramientas de subagentes: spawn_agent, wait_agents, list_agents."""

from __future__ import annotations

import json
from typing import Annotated

from pydantic import Field

from yarbis.permissions import Risk
from yarbis.tools.base import ToolContext, ToolError, tool


def _hub(ctx: ToolContext):  # type: ignore[no-untyped-def]
    hub = ctx.extras.get("subagents")
    if hub is None:
        raise ToolError("Los subagentes no estan disponibles aqui.")
    return hub


@tool(risk=Risk.READ, category="agents", concurrency_safe=True)
async def spawn_agent(
    task: Annotated[
        str, Field(min_length=1, description="Tarea autocontenida, con todo el contexto necesario")
    ],
    agent_type: Annotated[
        str, Field(description="general, explorer (solo lectura), coder, researcher o uno del usuario")
    ] = "general",
    background: Annotated[
        bool, Field(description="True: devuelve un id y sigue en paralelo; recoge con wait_agents")
    ] = False,
    *,
    ctx: ToolContext,
) -> str:
    """Delega una subtarea en un subagente con contexto propio y devuelve su resultado.

    Sus acciones siguen los mismos permisos que las tuyas. Para trabajo en
    paralelo, lanza varios con background=true y luego llama a wait_agents.
    """
    hub = _hub(ctx)
    try:
        result = await hub.spawn(task, agent_type, ctx, ctx.emit, background=background)
    except Exception as exc:
        if type(exc).__name__ == "SubagentError":
            raise ToolError(str(exc)) from exc
        raise
    return f"Lanzado {result}" if background else result


@tool(risk=Risk.READ, category="agents", concurrency_safe=True)
async def wait_agents(
    agent_ids: Annotated[list[str], Field(min_length=1, description="Ids devueltos por spawn_agent")],
    max_wait: Annotated[float, Field(ge=1, le=3600, description="Segundos maximos de espera")] = 600,
    *,
    ctx: ToolContext,
) -> str:
    """Espera a subagentes lanzados en segundo plano y devuelve sus resultados."""
    try:
        results = await _hub(ctx).wait(agent_ids, max_wait)
    except Exception as exc:
        raise ToolError(str(exc)) from exc
    return "\n\n".join(f"## {agent_id}\n{text}" for agent_id, text in results.items())


@tool(risk=Risk.READ, category="agents")
def list_agents(*, ctx: ToolContext) -> str:
    """Lista los tipos de subagente disponibles y los lanzados en esta ejecucion."""
    hub = _hub(ctx)
    types = {name: t.description for name, t in hub.types.items()}
    return json.dumps({"tipos": types, "lanzados": hub.describe()}, ensure_ascii=False, indent=1)
