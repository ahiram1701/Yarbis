"""Mantenimiento de la instalacion empaquetada (el motor que trae la app de escritorio)."""

from __future__ import annotations

import logging
import re
import shutil
import sys
import sysconfig
from pathlib import Path

log = logging.getLogger(__name__)

_DIST_INFO = re.compile(r"^yarbis-(?P<version>[^-]+)\.dist-info$", re.IGNORECASE)


def bundled_site_packages() -> Path | None:
    """`site-packages` del motor empaquetado, o None si es un entorno de desarrollo.

    Empaquetado = `sys.prefix` es la carpeta `engine` junto a `yarbis-app.exe`.
    """
    prefix = Path(sys.prefix)
    app = prefix.parent
    if prefix.name.lower() != "engine" or not any(app.glob("yarbis-app*")):
        return None
    return Path(sysconfig.get_paths()["purelib"])


def prune_stale_dist_info(site_packages: Path, version: str) -> list[Path]:
    """Borra los `yarbis-X.dist-info` que no son de `version` (el instalador los acumula)."""
    removed: list[Path] = []
    try:
        entries = list(site_packages.iterdir())
    except OSError:
        return removed
    current = [e for e in entries if (m := _DIST_INFO.match(e.name)) and m["version"] == version]
    if not current:
        return removed  # sin los metadatos actuales no se toca nada
    for entry in entries:
        match = _DIST_INFO.match(entry.name)
        if match and match["version"] != version and entry.is_dir():
            try:
                shutil.rmtree(entry)
                removed.append(entry)
            except OSError as exc:
                log.warning("No se pudo borrar %s: %s", entry, exc)
    return removed
