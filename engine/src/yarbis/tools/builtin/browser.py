"""Herramientas de navegador: el agente ve la pagina como texto con referencias [n]."""

from __future__ import annotations

import base64
from typing import Annotated, Any

from pydantic import Field

from yarbis.browser import BrowserError
from yarbis.core.messages import ImageBlock
from yarbis.permissions import Risk
from yarbis.tools.base import ToolContext, ToolError, ToolOutput, tool


def _browser(ctx: ToolContext) -> Any:
    browser = ctx.extras.get("browser")
    if browser is None:
        raise ToolError("El navegador no esta disponible aqui.")
    return browser


async def _run(coro: Any) -> str:
    try:
        return await coro
    except BrowserError as exc:
        raise ToolError(str(exc)) from exc


@tool(risk=Risk.EXTERNAL, category="browser", concurrency_safe=False, subject="url", timeout=60)
async def browser_navigate(
    url: Annotated[str, Field(description="Direccion http(s) a abrir")],
    *,
    ctx: ToolContext,
) -> str:
    """Abre una pagina en el navegador de Yarbis y devuelve su contenido y sus elementos [n]."""
    return await _run(_browser(ctx).navigate(url))


@tool(risk=Risk.READ, category="browser", concurrency_safe=False, timeout=60)
async def browser_snapshot(*, ctx: ToolContext) -> str:
    """Vuelve a leer la pagina actual (texto y elementos interactivos con su referencia [n])."""
    return await _run(_browser(ctx).snapshot())


@tool(risk=Risk.EXTERNAL, category="browser", concurrency_safe=False, timeout=60)
async def browser_click(
    ref: Annotated[int, Field(ge=1, description="Referencia [n] de la ultima instantanea")],
    *,
    ctx: ToolContext,
) -> str:
    """Pulsa un elemento de la pagina (enlace, boton, casilla...)."""
    return await _run(_browser(ctx).click(ref))


@tool(risk=Risk.EXTERNAL, category="browser", concurrency_safe=False, timeout=60)
async def browser_type(
    ref: Annotated[int, Field(ge=1, description="Referencia [n] del campo")],
    text: Annotated[str, Field(description="Texto a escribir (reemplaza el contenido)")],
    submit: Annotated[bool, Field(description="Pulsar Enter despues")] = False,
    *,
    ctx: ToolContext,
) -> str:
    """Escribe en un campo de la pagina. Nunca escribas contrasenas ni datos de pago."""
    return await _run(_browser(ctx).type(ref, text, submit=submit))


@tool(risk=Risk.READ, category="browser", concurrency_safe=False, timeout=60)
async def browser_screenshot(*, ctx: ToolContext) -> ToolOutput:
    """Captura la pagina actual como imagen (si el modelo admite imagenes)."""
    try:
        png = await _browser(ctx).screenshot()
    except BrowserError as exc:
        raise ToolError(str(exc)) from exc
    image = ImageBlock(media_type="image/png", data=base64.b64encode(png).decode(), name="pagina.png")
    return ToolOutput(text=f"Captura de la pagina ({len(png) // 1024} KB).", images=[image])
