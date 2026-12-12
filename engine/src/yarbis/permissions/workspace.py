"""Confinamiento de rutas a las raices del workspace."""

from __future__ import annotations

import os
import re
from pathlib import Path

# Prefijos de ruta de dispositivo/extendidos de Windows: \\?\  \\.\  //?/  //./
_DEVICE_PREFIX = re.compile(r"^[\\/]{2}[?.][\\/]")


class PathOutsideWorkspaceError(PermissionError):
    pass


class WorkspaceGuard:
    """Resuelve rutas reales y rechaza todo lo que salga de las raices permitidas.

    - Rutas relativas se resuelven contra la primera raiz.
    - Se siguen symlinks/junctions (`resolve`), asi que un enlace que apunta fuera
      del workspace se rechaza.
    - Se rechazan rutas de dispositivo (`\\\\?\\`), flujos ADS (`a.txt:secreto`) y
      rutas UNC salvo que la raiz misma sea UNC.
    """

    def __init__(self, roots: list[Path] | Path) -> None:
        root_list = [roots] if isinstance(roots, Path) else list(roots)
        if not root_list:
            raise ValueError("WorkspaceGuard necesita al menos una raiz")
        self.roots = [Path(os.path.realpath(r)) for r in root_list]

    @property
    def primary(self) -> Path:
        return self.roots[0]

    def resolve(self, raw: str | Path) -> Path:
        text = str(raw).strip()
        if not text:
            raise PathOutsideWorkspaceError("Ruta vacia.")
        if "\x00" in text:
            raise PathOutsideWorkspaceError("Ruta con caracteres nulos.")
        if _DEVICE_PREFIX.match(text):
            raise PathOutsideWorkspaceError(f"Rutas de dispositivo no permitidas: {text}")
        if os.name == "nt":
            without_drive = text[2:] if len(text) > 1 and text[1] == ":" else text
            if ":" in without_drive:
                raise PathOutsideWorkspaceError(f"Flujos de datos alternativos no permitidos: {text}")
        candidate = Path(text)
        if not candidate.is_absolute():
            candidate = self.primary / candidate
        real = Path(os.path.realpath(candidate))
        if _is_unc(real) and not any(_is_unc(root) for root in self.roots):
            raise PathOutsideWorkspaceError(f"Rutas de red no permitidas: {text}")
        for root in self.roots:
            if real == root or real.is_relative_to(root):
                return real
        raise PathOutsideWorkspaceError(f"La ruta queda fuera del workspace: {text}")

    def contains(self, raw: str | Path) -> bool:
        try:
            self.resolve(raw)
        except PathOutsideWorkspaceError:
            return False
        return True

    def relative(self, path: Path) -> str:
        for root in self.roots:
            if path == root or path.is_relative_to(root):
                rel = path.relative_to(root).as_posix()
                return rel or "."
        return path.as_posix()


def _is_unc(path: Path) -> bool:
    return str(path).startswith(("\\\\", "//"))
