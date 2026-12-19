"""Control del equipo. Todo lo que actua es CRITICAL: pide permiso una vez por tarea."""

from __future__ import annotations

import base64
from typing import Annotated, Any, Literal

from pydantic import Field

from yarbis.computer import ComputerError
from yarbis.core.messages import ImageBlock
from yarbis.permissions import Risk
from yarbis.tools.base import ToolContext, ToolError, ToolOutput, tool

Coord = Annotated[int, Field(ge=0, description="Coordenada en pixeles de la ultima captura")]


def _computer(ctx: ToolContext) -> Any:
    computer = ctx.extras.get("computer")
    if computer is None:
        raise ToolError("El control del equipo no esta disponible aqui.")
    return computer


async def _capture(ctx: ToolContext, note: str) -> ToolOutput:
    try:
        screen = await _computer(ctx).screenshot()
    except ComputerError as exc:
        raise ToolError(str(exc)) from exc
    image = ImageBlock(
        media_type="image/png", data=base64.b64encode(screen.png).decode(), name="pantalla.png"
    )
    return ToolOutput(text=f"{note}Captura de pantalla {screen.width}x{screen.height}.", images=[image])


async def _act(ctx: ToolContext, action: Any, note: str) -> ToolOutput:
    try:
        await action
    except ComputerError as exc:
        raise ToolError(str(exc)) from exc
    return await _capture(ctx, note)


@tool(risk=Risk.READ, category="computer", concurrency_safe=False)
async def computer_screenshot(*, ctx: ToolContext) -> ToolOutput:
    """Captura la pantalla. Usa sus coordenadas para pulsar."""
    return await _capture(ctx, "")


@tool(risk=Risk.CRITICAL, category="computer", concurrency_safe=False)
async def computer_click(
    x: Coord,
    y: Coord,
    button: Literal["left", "right", "middle"] = "left",
    double: bool = False,
    *,
    ctx: ToolContext,
) -> ToolOutput:
    """Pulsa en un punto de la pantalla y devuelve una captura nueva."""
    action = _computer(ctx).click(x, y, button, 2 if double else 1)
    return await _act(ctx, action, f"Pulsado ({x}, {y}). ")


@tool(risk=Risk.CRITICAL, category="computer", concurrency_safe=False)
async def computer_type(
    text: Annotated[str, Field(min_length=1, description="Texto a teclear")],
    *,
    ctx: ToolContext,
) -> ToolOutput:
    """Teclea texto donde este el foco. Nunca contrasenas ni datos de pago."""
    return await _act(ctx, _computer(ctx).type(text), "Tecleado. ")


@tool(risk=Risk.CRITICAL, category="computer", concurrency_safe=False)
async def computer_key(
    keys: Annotated[str, Field(description="Tecla o combinacion: enter, ctrl+c, alt+tab, win+r...")],
    *,
    ctx: ToolContext,
) -> ToolOutput:
    """Pulsa una tecla o combinacion de teclas."""
    return await _act(ctx, _computer(ctx).keys(keys), f"Pulsado {keys}. ")


@tool(risk=Risk.CRITICAL, category="computer", concurrency_safe=False)
async def computer_scroll(
    x: Coord,
    y: Coord,
    amount: Annotated[int, Field(ge=-20, le=20, description="Positivo sube, negativo baja")],
    *,
    ctx: ToolContext,
) -> ToolOutput:
    """Desplaza con la rueda del raton en un punto."""
    return await _act(ctx, _computer(ctx).scroll(x, y, amount), "Desplazado. ")
