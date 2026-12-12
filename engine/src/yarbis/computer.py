"""Control del equipo: capturas de pantalla, raton y teclado (extra `yarbis[computer]`).

Las capturas se reducen a como mucho MAX_WIDTH px de ancho; las coordenadas que da el
modelo son las de esa captura y aqui se pasan a pixeles reales de la pantalla.
"""

from __future__ import annotations

import asyncio
import io
from dataclasses import dataclass
from typing import Any, Literal, Protocol

MAX_WIDTH = 1280
Button = Literal["left", "right", "middle"]


class ComputerError(Exception):
    pass


@dataclass
class Screen:
    png: bytes
    width: int  # tamano de la captura enviada al modelo
    height: int
    scale: float  # pixeles reales por pixel de la captura


class Backend(Protocol):
    def screenshot(self) -> tuple[bytes, int, int]:
        """PNG de la pantalla principal y su tamano real."""
        ...

    def click(self, x: int, y: int, button: Button, count: int) -> None: ...
    def type(self, text: str) -> None: ...
    def keys(self, combo: list[str]) -> None: ...
    def scroll(self, x: int, y: int, dy: int) -> None: ...


class SystemBackend:
    """mss para capturar, Pillow para reducir y pynput para el raton y el teclado."""

    def __init__(self) -> None:
        try:
            import mss
            import mss.tools
            from pynput import keyboard, mouse
        except ImportError as exc:
            raise ComputerError(
                "El control del equipo no esta instalado: uv pip install 'yarbis[computer]'"
            ) from exc
        self._mss = mss
        self._mouse = mouse.Controller()
        self._keyboard = keyboard.Controller()
        self._buttons = {
            "left": mouse.Button.left,
            "right": mouse.Button.right,
            "middle": mouse.Button.middle,
        }
        self._key = keyboard.Key

    def screenshot(self) -> tuple[bytes, int, int]:
        with self._mss.mss() as grab:
            shot = grab.grab(grab.monitors[1])
            png = self._mss.tools.to_png(shot.rgb, shot.size)
            if png is None:
                raise ComputerError("No se pudo capturar la pantalla")
            return png, shot.size[0], shot.size[1]

    def click(self, x: int, y: int, button: Button, count: int) -> None:
        self._mouse.position = (x, y)
        self._mouse.click(self._buttons[button], count)

    def type(self, text: str) -> None:
        self._keyboard.type(text)

    def keys(self, combo: list[str]) -> None:
        resolved = [self._resolve(k) for k in combo]
        for key in resolved:
            self._keyboard.press(key)
        for key in reversed(resolved):
            self._keyboard.release(key)

    def scroll(self, x: int, y: int, dy: int) -> None:
        self._mouse.position = (x, y)
        self._mouse.scroll(0, dy)

    def _resolve(self, name: str) -> Any:
        aliases = {
            "control": "ctrl",
            "win": "cmd",
            "super": "cmd",
            "meta": "cmd",
            "return": "enter",
            "escape": "esc",
        }
        name = aliases.get(name.lower(), name.lower())
        if len(name) == 1:
            return name
        key = getattr(self._key, name, None)
        if key is None:
            raise ComputerError(f"Tecla desconocida: {name}")
        return key


def shrink(png: bytes, width: int, height: int) -> tuple[bytes, int, int]:
    if width <= MAX_WIDTH:
        return png, width, height
    from PIL import Image

    new_height = round(height * MAX_WIDTH / width)
    image = Image.open(io.BytesIO(png)).resize((MAX_WIDTH, new_height), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    image.save(out, format="PNG", optimize=True)
    return out.getvalue(), MAX_WIDTH, new_height


class ComputerController:
    def __init__(self, backend: Backend | None = None) -> None:
        self._backend = backend
        self._scale = 1.0
        self._lock = asyncio.Lock()

    def _get(self) -> Backend:
        if self._backend is None:
            self._backend = SystemBackend()
        return self._backend

    async def screenshot(self) -> Screen:
        async with self._lock:
            backend = self._get()
            png, width, height = await asyncio.to_thread(backend.screenshot)
            small, w, h = await asyncio.to_thread(shrink, png, width, height)
            self._scale = width / w
            return Screen(png=small, width=w, height=h, scale=self._scale)

    def _real(self, x: int, y: int) -> tuple[int, int]:
        return round(x * self._scale), round(y * self._scale)

    async def click(self, x: int, y: int, button: Button = "left", count: int = 1) -> None:
        async with self._lock:
            rx, ry = self._real(x, y)
            await asyncio.to_thread(self._get().click, rx, ry, button, count)

    async def type(self, text: str) -> None:
        async with self._lock:
            await asyncio.to_thread(self._get().type, text)

    async def keys(self, combo: str) -> None:
        parts = [p.strip() for p in combo.split("+") if p.strip()]
        if not parts:
            raise ComputerError("Combinacion vacia")
        async with self._lock:
            await asyncio.to_thread(self._get().keys, parts)

    async def scroll(self, x: int, y: int, dy: int) -> None:
        async with self._lock:
            rx, ry = self._real(x, y)
            await asyncio.to_thread(self._get().scroll, rx, ry, dy)
