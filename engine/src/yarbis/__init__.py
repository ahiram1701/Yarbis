"""Yarbis 2.0: motor del agente."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("yarbis")
except PackageNotFoundError:  # pragma: no cover - ejecucion desde el arbol sin instalar
    __version__ = "0.0.0"

__all__ = ["__version__"]
