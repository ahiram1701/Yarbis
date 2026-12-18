"""Generar y editar imagenes."""

from __future__ import annotations

import base64
from typing import Annotated, Any

from pydantic import Field

from yarbis.permissions import Risk
from yarbis.tools.base import ToolContext, ToolError, tool

EXT = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif"}


@tool(risk=Risk.WRITE, category="images", subject="prompt", timeout=300)
async def image_generate(
    prompt: Annotated[
        str,
        Field(min_length=3, description="Descripcion detallada de la imagen (en ingles suele salir mejor)"),
    ],
    size: Annotated[
        str, Field(pattern=r"^\d{2,4}x\d{2,4}$", description="Ancho x alto, p. ej. 1024x1024")
    ] = "",
    image_id: Annotated[
        str | None, Field(description="Id de un adjunto de imagen para editarla en vez de crear una nueva")
    ] = None,
    *,
    ctx: ToolContext,
) -> str:
    """Genera una imagen a partir de un texto (o edita una imagen adjunta) y la muestra en el chat."""
    getter = ctx.extras.get("images")
    runtime: Any = ctx.extras.get("attachments")
    if getter is None or runtime is None or ctx.store is None:
        raise ToolError("La generacion de imagenes no esta disponible aqui.")
    from yarbis.images import ImageError, generate

    settings, secrets = getter()
    source = None
    if image_id:
        info = await ctx.store.get_attachment(image_id)
        if info is None or not info.media_type.startswith("image/"):
            raise ToolError(f"{image_id} no es un adjunto de imagen")
        source = (runtime.blobs.path(info.sha256).read_bytes(), info.media_type)
    try:
        engine, data, media = await generate(prompt, size or settings.images.size, settings, secrets, source)
    except ImageError as exc:
        raise ToolError(f"No pude generar la imagen: {exc}") from exc
    name = f"imagen-{base64.b32encode(data[:5]).decode().lower()}.{EXT.get(media, 'png')}"
    info = await runtime.ingest(data, name, media)
    return f"Imagen creada con {engine}.\n[fichero] {info.id} {info.media_type} {name}"
