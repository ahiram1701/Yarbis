"""Control del equipo. Todo lo que actua es CRITICAL: se pide permiso (vale un rato).

Cada captura trae, ademas de la imagen, la lista numerada de controles de la ventana
activa (accesibilidad de Windows): asi tambien puede usarlo un modelo sin vision.
"""

from __future__ import annotations

import asyncio
import base64
from typing import Annotated, Any, Literal

from pydantic import Field

from yarbis.computer import ComputerError, Screen
from yarbis.core.messages import ImageBlock
from yarbis.permissions import Risk
from yarbis.tools.base import ToolContext, ToolError, ToolOutput, tool

Coord = Annotated[int, Field(ge=0, description="Coordenada en pixeles de la ultima captura")]


def _computer(ctx: ToolContext) -> Any:
    computer = ctx.extras.get("computer")
    if computer is None:
        raise ToolError("El control del equipo no esta disponible aqui.")
    return computer


# Lo que tarda la interfaz en reaccionar antes de mirar el resultado.
SETTLE_SECONDS = 0.4


def describe(screen: Screen, windows: list[str] | None = None) -> str:
    """La captura en texto: ventana activa y controles numerados [n] con su centro."""
    lines = [f"Captura de pantalla {screen.width}x{screen.height}."]
    if screen.window:
        lines.append(f"Ventana activa: {screen.window}")
    if screen.elements:
        lines.append("Controles (pulsa con computer_click element=n):")
        lines += [f"[{i}] {e.kind} «{e.name}» ({e.x}, {e.y})" for i, e in enumerate(screen.elements, 1)]
    elif screen.window:
        lines.append("Esta ventana no expone sus controles: guiate por la imagen.")
    if windows:
        lines.append("Ventanas abiertas: " + " | ".join(windows[:20]))
    return "\n".join(lines)


async def _capture(ctx: ToolContext, note: str, *, with_windows: bool = False) -> ToolOutput:
    computer = _computer(ctx)
    try:
        screen = await computer.screenshot()
        windows = await computer.windows() if with_windows else None
    except ComputerError as exc:
        raise ToolError(str(exc)) from exc
    image = ImageBlock(
        media_type="image/png", data=base64.b64encode(screen.png).decode(), name="pantalla.png"
    )
    return ToolOutput(text=note + describe(screen, windows), images=[image])


async def _act(ctx: ToolContext, action: Any, note: str, settle: float = SETTLE_SECONDS) -> ToolOutput:
    try:
        await action
    except ComputerError as exc:
        raise ToolError(str(exc)) from exc
    await asyncio.sleep(settle)
    return await _capture(ctx, note)


@tool(risk=Risk.READ, category="computer", concurrency_safe=False)
async def computer_screenshot(*, ctx: ToolContext) -> ToolOutput:
    """Captura la pantalla: imagen, controles numerados de la ventana activa y ventanas abiertas."""
    return await _capture(ctx, "", with_windows=True)


@tool(risk=Risk.CRITICAL, category="computer", concurrency_safe=False)
async def computer_click(
    element: Annotated[
        int | None, Field(ge=1, description="Numero [n] de un control de la ultima captura")
    ] = None,
    x: Coord | None = None,
    y: Coord | None = None,
    button: Literal["left", "right", "middle"] = "left",
    double: bool = False,
    *,
    ctx: ToolContext,
) -> ToolOutput:
    """Pulsa un control por su numero [n] (preferible) o un punto (x, y) de la ultima captura."""
    computer = _computer(ctx)
    if element is not None:
        try:
            target = computer.element(element)
        except ComputerError as exc:
            raise ToolError(str(exc)) from exc
        x, y = target.x, target.y
        note = f"Pulsado [{element}] {target.kind} «{target.name}». "
    elif x is not None and y is not None:
        note = f"Pulsado ({x}, {y}). "
    else:
        raise ToolError("Indica element (numero de la captura) o x e y.")
    return await _act(ctx, computer.click(x, y, button, 2 if double else 1), note)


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


@tool(risk=Risk.CRITICAL, category="computer", concurrency_safe=False, timeout=45)
async def computer_open(
    target: Annotated[
        str,
        Field(
            min_length=1,
            max_length=300,
            description="Programa por nombre (calculadora, bloc de notas), URL o ruta",
        ),
    ],
    *,
    ctx: ToolContext,
) -> ToolOutput:
    """Abre un programa por su nombre, una pagina web o un archivo. Mas fiable que buscarlo con clics."""
    computer = _computer(ctx)
    try:
        before = (await computer.screenshot()).window
    except ComputerError:
        before = ""
    try:
        await computer.open(target)
    except ComputerError as exc:
        raise ToolError(str(exc)) from exc
    # Espera a que aparezca la ventana nueva (hasta ~6 s).
    for _ in range(12):
        await asyncio.sleep(0.5)
        try:
            screen = await computer.screenshot()
        except ComputerError:
            continue
        if screen.window and screen.window != before:
            break
    return await _capture(ctx, f"Abierto «{target}». ")


@tool(risk=Risk.CRITICAL, category="computer", concurrency_safe=False)
async def computer_focus(
    window: Annotated[str, Field(min_length=1, max_length=200, description="Parte del titulo de la ventana")],
    *,
    ctx: ToolContext,
) -> ToolOutput:
    """Trae al frente una ventana abierta (la restaura si esta minimizada)."""
    computer = _computer(ctx)
    try:
        found = await computer.focus(window)
    except ComputerError as exc:
        raise ToolError(str(exc)) from exc
    if found is None:
        names = await computer.windows()
        raise ToolError(f"No hay ninguna ventana con «{window}». Abiertas: " + " | ".join(names[:20]))
    await asyncio.sleep(SETTLE_SECONDS)
    return await _capture(ctx, f"Al frente: {found}. ")
