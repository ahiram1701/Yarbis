"""Leer por partes y buscar en adjuntos largos (lo que no cabe en el mensaje)."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import Field

from yarbis.permissions import Risk
from yarbis.tools.base import ToolContext, ToolError, tool

MAX_READ_CHARS = 60_000


async def _document(ctx: ToolContext, attachment_id: str) -> tuple[Any, Any, str]:
    runtime = ctx.extras.get("attachments")
    if runtime is None or ctx.store is None:
        raise ToolError("Los adjuntos no estan disponibles aqui.")
    info = await ctx.store.get_attachment(attachment_id)
    if info is None:
        raise ToolError(f"No existe el adjunto {attachment_id}")
    content = await runtime.attachment_text(info)
    if content is None:
        raise ToolError(f"{info.name} no tiene texto legible (imagen o fichero binario).")
    return runtime, info, content


@tool(risk=Risk.READ, category="fs")
async def attachment_read(
    attachment_id: Annotated[str, Field(description="Id del adjunto (atributo id de <documento>)")],
    offset: Annotated[int, Field(ge=0, description="Caracter desde el que leer")] = 0,
    limit: Annotated[int, Field(ge=1000, le=MAX_READ_CHARS, description="Caracteres a leer")] = 30_000,
    *,
    ctx: ToolContext,
) -> str:
    """Lee un tramo del texto de un adjunto largo que llego recortado al chat."""
    _, info, content = await _document(ctx, attachment_id)
    if offset >= len(content):
        return f"{info.name} tiene {len(content)} caracteres: no hay nada a partir de {offset}."
    end = min(len(content), offset + limit)
    more = f" Sigue en offset={end}." if end < len(content) else " Es el final."
    return f"[{info.name}: caracteres {offset}-{end} de {len(content)}.{more}]\n{content[offset:end]}"


@tool(risk=Risk.READ, category="fs")
async def attachment_search(
    attachment_id: Annotated[str, Field(description="Id del adjunto (atributo id de <documento>)")],
    query: Annotated[str, Field(min_length=2, description="Palabras clave a buscar")],
    limit: Annotated[int, Field(ge=1, le=20)] = 6,
    *,
    ctx: ToolContext,
) -> str:
    """Busca fragmentos en un adjunto largo; cada uno trae su offset para leer alrededor."""
    runtime, info, _ = await _document(ctx, attachment_id)
    if not await ctx.store.attachment_indexed(info.id):
        await runtime.index_attachment(info)
    hits = await ctx.store.search_attachment(info.id, query, limit)
    if not hits:
        return f"Sin resultados en {info.name}."
    return "\n\n---\n\n".join(f"[{info.name}, offset~{h.pos}]\n{h.text}" for h in hits)
