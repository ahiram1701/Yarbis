"""Control del equipo: capturas de pantalla, raton y teclado (extra `yarbis[computer]`).

Las capturas se reducen a como mucho MAX_WIDTH px de ancho; las coordenadas que da el
modelo son las de esa captura y aqui se pasan a pixeles reales de la pantalla.
"""

from __future__ import annotations

import asyncio
import io
import os
import sys
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol

MAX_WIDTH = 1280
Button = Literal["left", "right", "middle"]


class ComputerError(Exception):
    pass


@dataclass
class Element:
    """Un control de la ventana activa (boton, campo...) con su centro."""

    kind: str
    name: str
    x: int
    y: int


@dataclass
class Screen:
    png: bytes
    width: int  # tamano de la captura enviada al modelo
    height: int
    scale: float  # pixeles reales por pixel de la captura
    window: str = ""
    # Coordenadas ya en pixeles de la captura (las que usa el modelo).
    elements: list[Element] = field(default_factory=list[Element])


class Backend(Protocol):
    def screenshot(self) -> tuple[bytes, int, int]:
        """PNG de la pantalla principal y su tamano real."""
        ...

    def click(self, x: int, y: int, button: Button, count: int) -> None: ...
    def type(self, text: str) -> None: ...
    def keys(self, combo: list[str]) -> None: ...
    def scroll(self, x: int, y: int, dy: int) -> None: ...


class Inspector(Protocol):
    """Lo que la accesibilidad del sistema deja ver (opcional: solo Windows por ahora)."""

    def elements(self) -> tuple[str, list[Element]]:
        """Titulo de la ventana activa y sus controles (pixeles reales)."""
        ...

    def windows(self) -> list[str]: ...
    def focus(self, title: str) -> str | None: ...
    def open(self, target: str) -> None: ...


# Tipos de control de UI Automation que se pueden pulsar o rellenar.
KINDS = {
    "ButtonControl": "Botón",
    "SplitButtonControl": "Botón",
    "EditControl": "Campo",
    "DocumentControl": "Documento",
    "MenuItemControl": "Menú",
    "ListItemControl": "Elemento",
    "TabItemControl": "Pestaña",
    "HyperlinkControl": "Enlace",
    "CheckBoxControl": "Casilla",
    "RadioButtonControl": "Opción",
    "ComboBoxControl": "Desplegable",
    "TreeItemControl": "Elemento",
    "DataItemControl": "Elemento",
}
MAX_ELEMENTS = 150
MAX_NODES = 2500
WALK_SECONDS = 2.0


def _clean(text: str | None) -> str:
    """Sin caracteres invisibles (marcas de direccion como U+200E) ni espacios sobrantes."""
    return "".join(c for c in (text or "") if unicodedata.category(c) != "Cf").strip()


def _plain(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c)).strip()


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

    # -------------------------------------------------- accesibilidad (Windows)

    def _uia(self) -> Any:
        if sys.platform != "win32":
            return None
        try:
            import uiautomation  # pyright: ignore[reportMissingImports]
        except ImportError:
            return None
        return uiautomation

    def elements(self) -> tuple[str, list[Element]]:
        auto = self._uia()
        if auto is None:
            return "", []
        with auto.UIAutomationInitializerInThread(debug=False):
            window = auto.GetForegroundControl()
            window = window.GetTopLevelControl() or window
            found: list[Element] = []
            deadline = time.monotonic() + WALK_SECONDS
            for nodes, (control, _depth) in enumerate(auto.WalkControl(window, maxDepth=14)):
                if nodes > MAX_NODES or len(found) >= MAX_ELEMENTS or time.monotonic() > deadline:
                    break
                kind = KINDS.get(control.ControlTypeName)
                name = _clean(control.Name)
                if kind is None or not name or control.IsOffscreen:
                    continue
                rect = control.BoundingRectangle
                if rect.width() <= 0 or rect.height() <= 0:
                    continue
                found.append(Element(kind=kind, name=name[:80], x=rect.xcenter(), y=rect.ycenter()))
            return _clean(window.Name), found

    def _top_windows(self, auto: Any) -> list[Any]:
        return [
            w
            for w in auto.GetRootControl().GetChildren()
            if _clean(w.Name) and w.ControlTypeName == "WindowControl" and w.ClassName != "Shell_TrayWnd"
        ]

    def windows(self) -> list[str]:
        auto = self._uia()
        if auto is None:
            return []
        with auto.UIAutomationInitializerInThread(debug=False):
            return [_clean(w.Name) for w in self._top_windows(auto)]

    def focus(self, title: str) -> str | None:
        auto = self._uia()
        if auto is None:
            raise ComputerError("Cambiar de ventana solo funciona en Windows por ahora.")
        wanted = _plain(title)
        with auto.UIAutomationInitializerInThread(debug=False):
            for window in self._top_windows(auto):
                if wanted in _plain(_clean(window.Name)):
                    window.SetActive()  # la restaura si esta minimizada
                    return _clean(window.Name)
        return None

    def open(self, target: str) -> None:
        text = target.strip()
        path = os.path.expandvars(text)
        if text.startswith(("http://", "https://")) or Path(path).exists():
            if sys.platform == "win32":
                os.startfile(path)  # noqa: S606  # pyright: ignore[reportAttributeAccessIssue]
            else:
                import webbrowser

                webbrowser.open(text)
            return
        if sys.platform != "win32":
            raise ComputerError("Abrir programas por nombre solo funciona en Windows por ahora.")
        # Como lo harias tu: tecla Windows, escribir el nombre e Intro.
        self.keys(["cmd"])
        time.sleep(0.7)
        self.type(text)
        time.sleep(1.2)
        self.keys(["enter"])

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
        self._elements: list[Element] = []  # de la ultima captura, en pixeles reales
        self._lock = asyncio.Lock()

    def _get(self) -> Backend:
        if self._backend is None:
            self._backend = SystemBackend()
        return self._backend

    def _inspector(self) -> Inspector | None:
        backend = self._get()
        return backend if hasattr(backend, "elements") else None  # type: ignore[return-value]

    async def screenshot(self) -> Screen:
        async with self._lock:
            backend = self._get()
            png, width, height = await asyncio.to_thread(backend.screenshot)
            small, w, h = await asyncio.to_thread(shrink, png, width, height)
            self._scale = width / w
            window, elements = "", []
            inspector = self._inspector()
            if inspector is not None:
                try:
                    window, elements = await asyncio.to_thread(inspector.elements)
                except Exception:  # la accesibilidad es una ayuda: sin ella queda la imagen
                    window, elements = "", []
            # Solo lo que cae en la pantalla capturada; la numeracion es la de esta lista.
            self._elements = [e for e in elements if 0 <= e.x < width and 0 <= e.y < height]
            shown = [
                Element(e.kind, e.name, round(e.x / self._scale), round(e.y / self._scale))
                for e in self._elements
            ]
            return Screen(png=small, width=w, height=h, scale=self._scale, window=window, elements=shown)

    def element(self, number: int) -> Element:
        """Control numero `number` (desde 1) de la ultima captura, en pixeles de la captura."""
        if not 1 <= number <= len(self._elements):
            raise ComputerError(f"No hay elemento [{number}] en la ultima captura: haz una nueva.")
        e = self._elements[number - 1]
        return Element(e.kind, e.name, round(e.x / self._scale), round(e.y / self._scale))

    async def windows(self) -> list[str]:
        inspector = self._inspector()
        return await asyncio.to_thread(inspector.windows) if inspector else []

    async def focus(self, title: str) -> str | None:
        inspector = self._inspector()
        if inspector is None:
            raise ComputerError("Cambiar de ventana no esta disponible aqui.")
        async with self._lock:
            return await asyncio.to_thread(inspector.focus, title)

    async def open(self, target: str) -> None:
        inspector = self._inspector()
        if inspector is None:
            raise ComputerError("Abrir programas no esta disponible aqui.")
        async with self._lock:
            await asyncio.to_thread(inspector.open, target)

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
