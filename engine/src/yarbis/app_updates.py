"""Actualizaciones de la app de escritorio vistas (y pedidas) desde cualquier cliente.

Solo la app de escritorio puede buscar e instalar versiones (updater firmado de Tauri).
El motor hace de puente para el movil:

- El escritorio informa lo que encontro (`report`); la primera vez que ve una version
  nueva, avisa (push al movil).
- La PWA lee el estado (`status`) y pide instalar (`request_install`): el motor publica
  `app.update.install` y el escritorio, que escucha `/api/events`, instala.
- Al arrancar con una version distinta de la ultima vista, avisa que ya se actualizo.

Lo que debe sobrevivir a un reinicio (ultima version arrancada, ultima avisada) va en
`app-update.json`; el estado del escritorio vive solo en memoria.
"""

from __future__ import annotations

import json
import logging
import time as clock
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel

from yarbis import __version__

if TYPE_CHECKING:
    from yarbis.runtime import Runtime

log = logging.getLogger(__name__)

UpdateState = Literal["idle", "waiting", "installing", "error"]

# El escritorio informa en cada busqueda (cada 30 min): tras 1 h sin noticias, no esta.
DESKTOP_TTL = 60 * 60


class UpdateReport(BaseModel):
    available: str | None = None
    notes: str | None = None
    state: UpdateState = "idle"
    error: str | None = None


class UpdateStatus(UpdateReport):
    current: str
    desktop_connected: bool
    # Pedido desde el movil y aun no empezado: el escritorio lo ve en la respuesta a su
    # siguiente informe (por si estaba desconectado cuando se publico el evento).
    install_requested: bool = False
    # «Buscar actualizaciones» pedido y el escritorio aun no ha contestado.
    checking: bool = False


class UpdateUnavailableError(Exception):
    """No se puede instalar ahora (sin escritorio conectado o ya al dia)."""


class AppUpdates:
    def __init__(self, runtime: Runtime, path: Path, version: str = __version__) -> None:
        self.runtime = runtime
        self.path = path
        self.version = version
        self.last_report: UpdateReport = UpdateReport()
        self._seen: float | None = None
        self._requested: str | None = None  # version pedida desde el movil
        self._checking = False  # busqueda pedida, sin respuesta del escritorio

    # ------------------------------------------------------------- persistencia

    def _load(self) -> dict[str, str]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return {k: str(v) for k, v in data.items()} if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self, **changes: str) -> None:
        data = self._load() | changes
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(data), encoding="utf-8")
        except OSError as exc:
            log.warning("No se pudo guardar el estado de actualizaciones: %s", exc)

    # ------------------------------------------------------------------- flujo

    async def on_start(self) -> None:
        """Si esta version es nueva respecto a la ultima arrancada, avisa (no en la 1.a)."""
        last = self._load().get("last_version")
        if last == self.version:
            return
        self._save(last_version=self.version)
        if last is not None:
            await self.runtime.notifier.notify(
                "update", "Yarbis se actualizó", f"Ahora tienes la versión {self.version}."
            )

    def status(self) -> UpdateStatus:
        connected = self._seen is not None and clock.monotonic() - self._seen < DESKTOP_TTL
        report = self.last_report
        # Una version "disponible" igual a la actual ya esta instalada.
        if report.available == self.version:
            report = report.model_copy(update={"available": None, "notes": None})
        requested = self._requested is not None and self._requested == report.available
        return UpdateStatus(
            current=self.version,
            desktop_connected=connected,
            install_requested=requested,
            checking=self._checking,
            **report.model_dump(),
        )

    async def report(self, report: UpdateReport) -> UpdateStatus:
        self._seen = clock.monotonic()
        # Contesta a «Buscar actualizaciones»: se avisa aunque no haya nada nuevo.
        changed = report != self.last_report or self._checking
        self._checking = False
        self.last_report = report
        # Ya empezo (o fallo), o cambio la version: el pedido se da por recibido.
        if report.state != "idle" or report.available != self._requested:
            self._requested = None
        version = report.available
        if version and version != self.version and self._load().get("notified") != version:
            self._save(notified=version)
            await self.runtime.notifier.notify(
                "update",
                "Hay una versión nueva de Yarbis",
                f"La {version} está lista. Toca para actualizar.",
            )
        if changed:
            self.runtime.events.publish("app.update.changed")
        return self.status()

    def request_check(self) -> UpdateStatus:
        """«Buscar actualizaciones» (desde el movil o los ajustes): lo hace el escritorio."""
        if not self.status().desktop_connected:
            raise UpdateUnavailableError(
                "La app de escritorio no está conectada: ábrela en la computadora para buscar."
            )
        self._checking = True
        self.runtime.events.publish("app.update.check")
        return self.status()

    def request_install(self) -> UpdateStatus:
        status = self.status()
        if not status.desktop_connected:
            raise UpdateUnavailableError(
                "La app de escritorio no está conectada: ábrela en la computadora para actualizar."
            )
        if not status.available:
            raise UpdateUnavailableError("Ya tienes la versión más reciente.")
        self._requested = status.available
        self.runtime.events.publish("app.update.install")
        return self.status()
