"""Artefactos: documentos, codigo y piezas visuales que se muestran en un panel aparte."""

from __future__ import annotations

import json
from typing import Annotated, Literal

from pydantic import Field

from yarbis.core.events import ArtifactUpdated
from yarbis.permissions import Risk
from yarbis.tools.base import ToolContext, ToolError, tool

Kind = Literal["markdown", "code", "html", "react", "svg", "mermaid"]
MAX_ARTIFACT_CHARS = 400_000


@tool(risk=Risk.READ, category="artifacts", concurrency_safe=False)
async def artifact(
    command: Annotated[
        Literal["create", "update", "rewrite"],
        Field(description="create: nuevo; update: cambia old_str por new_str; rewrite: contenido completo"),
    ],
    id: Annotated[str | None, Field(description="Id del artefacto (update/rewrite)")] = None,
    kind: Annotated[Kind | None, Field(description="Tipo (create)")] = None,
    title: Annotated[str | None, Field(max_length=200, description="Titulo corto")] = None,
    content: Annotated[str | None, Field(description="Contenido completo (create/rewrite)")] = None,
    language: Annotated[str | None, Field(description="Lenguaje si kind=code, p. ej. python")] = None,
    old_str: Annotated[
        str | None, Field(description="Texto exacto a reemplazar (update), debe ser unico")
    ] = None,
    new_str: Annotated[str | None, Field(description="Texto nuevo (update)")] = None,
    *,
    ctx: ToolContext,
) -> str:
    """Crea o modifica un artefacto visible en el panel lateral del usuario.

    Cada cambio queda como una version nueva."""
    store = ctx.store
    if store is None or not ctx.conversation_id:
        raise ToolError("Los artefactos no estan disponibles aqui.")
    if command == "create":
        if not kind or content is None:
            raise ToolError("create necesita kind y content")
        if kind == "code" and language:
            title = title or f"codigo.{language}"
        body = content
        stored_kind = f"code:{language}" if kind == "code" and language else kind
    else:
        if not id:
            raise ToolError(f"{command} necesita id")
        current = await store.get_artifact(id)
        if current is None or current.conversation_id != ctx.conversation_id:
            raise ToolError(f"No existe el artefacto {id} en esta conversacion")
        stored_kind = current.kind
        if command == "rewrite":
            if content is None:
                raise ToolError("rewrite necesita content")
            body = content
        else:
            if old_str is None or new_str is None:
                raise ToolError("update necesita old_str y new_str")
            count = current.content.count(old_str)
            if count != 1:
                raise ToolError(f"old_str aparece {count} veces; debe aparecer exactamente una")
            body = current.content.replace(old_str, new_str, 1)
    if len(body) > MAX_ARTIFACT_CHARS:
        raise ToolError(f"El artefacto supera {MAX_ARTIFACT_CHARS} caracteres")
    try:
        saved = await store.save_artifact(
            conversation_id=ctx.conversation_id,
            content=body,
            artifact_id=None if command == "create" else id,
            title=title,
            kind=stored_kind,
            run_id=ctx.run_id or None,
        )
    except KeyError as exc:
        raise ToolError(f"No existe el artefacto {id}") from exc
    if ctx.emit is not None:
        await ctx.emit(
            ArtifactUpdated(
                run_id=ctx.run_id,
                artifact_id=saved.id,
                version=saved.version,
                title=saved.title,
                kind=saved.kind,
            )
        )
    return json.dumps(
        {"id": saved.id, "version": saved.version, "title": saved.title, "kind": saved.kind},
        ensure_ascii=False,
    )
