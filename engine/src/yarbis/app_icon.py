"""Icono de la app personalizado: lo dibuja la interfaz (PNG) y el motor lo guarda y sirve.

Lo usan la PWA (manifest e iconos publicos, como el resto de la interfaz) y la app de
escritorio (ventana y bandeja). Sin icono propio se usan los del instalador.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

from PIL import Image, UnidentifiedImageError

MAX_BYTES = 512 * 1024
MIN_PX, MAX_PX = 64, 1024
SIZES = (192, 512)
# Acento de cada tema (el de la interfaz, modo claro) para el color de la PWA.
PRESET_ACCENTS = {
    "oceano": "#0891b2",
    "yarbis": "#c96442",
    "medianoche": "#4f5bd5",
    "bosque": "#2f7d4f",
    "lavanda": "#7c4dcc",
    "alto-contraste": "#0040c0",
}


class IconError(ValueError):
    pass


def icon_path(home: Path, size: int) -> Path:
    return home / f"app-icon-{size}.png"


def save_icon(home: Path, data: bytes) -> int:
    """Valida el PNG (cuadrado, 64-1024 px, <= 512 KB), guarda 192 y 512 px y devuelve la version."""
    if len(data) > MAX_BYTES:
        raise IconError("El icono pesa demasiado (maximo 512 KB)")
    try:
        with Image.open(io.BytesIO(data)) as probe:
            if probe.format != "PNG":
                raise IconError("El icono debe ser PNG")
            probe.verify()
        image = Image.open(io.BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise IconError("No es una imagen PNG valida") from exc
    width, height = image.size
    if width != height:
        raise IconError("El icono debe ser cuadrado")
    if not MIN_PX <= width <= MAX_PX:
        raise IconError(f"El icono debe medir entre {MIN_PX} y {MAX_PX} px")
    image = image.convert("RGBA")
    home.mkdir(parents=True, exist_ok=True)
    for size in SIZES:
        target = icon_path(home, size)
        tmp = target.with_suffix(".tmp")
        image.resize((size, size), Image.Resampling.LANCZOS).save(tmp, format="PNG", optimize=True)
        tmp.replace(target)
    return icon_version(home) or 0


def remove_icon(home: Path) -> None:
    for size in SIZES:
        icon_path(home, size).unlink(missing_ok=True)


def icon_version(home: Path) -> int | None:
    """Marca para invalidar caches (ms de la ultima modificacion); None sin icono propio."""
    path = icon_path(home, 512)
    return int(path.stat().st_mtime * 1000) if path.exists() else None


def manifest(*, name: str, accent: str, background: str, version: int | None) -> dict[str, Any]:
    if version is None:
        icons = [
            {"src": "/icons/icon-256.png", "sizes": "256x256", "type": "image/png"},
            {"src": "/icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
            {
                "src": "/icons/icon-maskable-512.png",
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "maskable",
            },
        ]
    else:
        icons = [
            {"src": f"/app-icon-{size}.png?v={version}", "sizes": f"{size}x{size}", "type": "image/png"}
            for size in SIZES
        ]
    return {
        "name": name,
        "short_name": name[:12],
        "description": "Tu asistente personal, desde el movil.",
        "lang": "es",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "background_color": background,
        "theme_color": accent,
        "icons": icons,
    }
