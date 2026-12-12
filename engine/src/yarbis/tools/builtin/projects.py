"""Buscar en el conocimiento del proyecto de la conversacion."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from yarbis.permissions import Risk
from yarbis.tools.base import ToolContext, ToolError, tool


@tool(risk=Risk.READ, category="projects")
async def project_search(
    query: Annotated[str, Field(min_length=2, description="Palabras clave a buscar")],
    limit: Annotated[int, Field(ge=1, le=20)] = 6,
    *,
    ctx: ToolContext,
) -> str:
    """Busca fragmentos relevantes en los ficheros de conocimiento del proyecto actual."""
    project_id = ctx.extras.get("project_id")
    if not project_id or ctx.store is None:
        raise ToolError("Esta conversacion no pertenece a ningun proyecto.")
    hits = await ctx.store.search_knowledge(project_id, query, limit)
    if not hits:
        return "Sin resultados en el conocimiento del proyecto."
    return "\n\n---\n\n".join(f"[{h.name}]\n{h.text}" for h in hits)
