"""Memoria a largo plazo y lista de tareas de la conversacion."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field

from yarbis.permissions import Risk
from yarbis.tools.base import ToolContext, ToolError, tool


def _store(ctx: ToolContext):  # type: ignore[no-untyped-def]
    if ctx.store is None:
        raise ToolError("Memoria no disponible en este contexto.")
    return ctx.store


@tool(risk=Risk.READ, category="memory", concurrency_safe=False)
async def memory_save(
    content: Annotated[str, Field(min_length=1, description="Hecho a recordar, autocontenido")],
    tags: Annotated[list[str], Field(description="Etiquetas, p. ej. ['preferencia', 'proyecto-x']")] = [],  # noqa: B006
    *,
    ctx: ToolContext,
) -> str:
    """Guarda un recuerdo duradero (preferencias, datos del usuario, decisiones)."""
    index = ctx.extras.get("memory")
    entry = await (
        index.save(content, tags) if index else _store(ctx).add_memory(content, tags, source="agent")
    )
    return f"Recordado (#{entry.id})."


@tool(risk=Risk.READ, category="memory")
async def memory_search(
    query: Annotated[str, Field(description="Palabras a buscar; vacio = recuerdos recientes")],
    limit: Annotated[int, Field(ge=1, le=50)] = 8,
    *,
    ctx: ToolContext,
) -> str:
    """Busca en la memoria a largo plazo (por palabras y, si hay embeddings, por significado)."""
    index = ctx.extras.get("memory")
    entries = await (index.search(query, limit) if index else _store(ctx).search_memories(query, limit))
    if not entries:
        return "Sin recuerdos que coincidan."
    return "\n".join(
        f"#{e.id} [{', '.join(e.tags)}] {e.content}" if e.tags else f"#{e.id} {e.content}" for e in entries
    )


class TodoItem(BaseModel):
    content: str = Field(min_length=1)
    status: Literal["pending", "in_progress", "completed"] = "pending"


_MARK = {"pending": "[ ]", "in_progress": "[~]", "completed": "[x]"}


@tool(risk=Risk.READ, category="tasks", concurrency_safe=False)
async def todo_write(
    items: Annotated[
        list[TodoItem], Field(description="La lista COMPLETA de tareas (reemplaza la anterior)")
    ],
    *,
    ctx: ToolContext,
) -> str:
    """Planifica trabajo de varios pasos: escribe la lista de tareas y su estado."""
    if sum(1 for i in items if i.status == "in_progress") > 1:
        raise ToolError("Solo una tarea puede estar en curso.")
    await _store(ctx).set_setting(f"todos:{ctx.conversation_id}", [i.model_dump() for i in items])
    return "\n".join(f"{_MARK[i.status]} {i.content}" for i in items) or "(lista vacia)"
