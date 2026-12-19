"""Yarbis 2.0: motor del agente."""

# La version sale de __about__.py (la actualiza release-please), no de los metadatos
# instalados: el instalador de Windows no borra los `yarbis-*.dist-info` antiguos e
# `importlib.metadata` devolvia el primero (2.1.1), asi que nunca se veia el cambio.
from yarbis.__about__ import __version__

__all__ = ["__version__"]
