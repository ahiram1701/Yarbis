"""`yarbis serve`: arranca la API en 127.0.0.1 y anuncia puerto y token por stdout."""

from __future__ import annotations

import json
import logging
import os
import socket
import sys
from pathlib import Path

import uvicorn

from yarbis.api.app import create_app
from yarbis.api.security import DEFAULT_ORIGINS, new_token
from yarbis.providers.fake import FakeProvider, demo_script
from yarbis.remote import is_local_address
from yarbis.runtime import Overrides, Runtime
from yarbis.secrets import MemorySecretStore

log = logging.getLogger(__name__)


def resolve_ui_dir(explicit: Path | None = None) -> Path | None:
    """Interfaz web para el movil: --ui-dir, $YARBIS_UI_DIR o <python empaquetado>/ui."""
    for candidate in (explicit, os.environ.get("YARBIS_UI_DIR"), Path(sys.prefix) / "ui"):
        if candidate and (Path(candidate) / "index.html").is_file():
            return Path(candidate)
    return None


def bind_socket(port: int, host: str = "127.0.0.1") -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((host, port))
    sock.listen(128)
    sock.set_inheritable(True)
    return sock


async def serve(
    *,
    port: int = 0,
    home: Path | None = None,
    token: str | None = None,
    fake_provider: bool = False,
    workspace: Path | None = None,
    extra_origins: list[str] | None = None,
    announce: bool = True,
    ui_dir: Path | None = None,
) -> None:
    overrides = Overrides(workspace=workspace)
    if fake_provider:
        overrides.provider = FakeProvider(demo_script, delay=0.02)
        overrides.model = "fake"
    # Desarrollo/e2e (--fake-provider): secretos en memoria. Con el llavero del sistema
    # compartirian claves y token movil con el Yarbis instalado (y un test los borraria).
    secrets = MemorySecretStore() if fake_provider else None
    runtime = await Runtime.create(home, overrides=overrides, secrets=secrets)
    await runtime.start_background()
    token = token or new_token()
    ui = resolve_ui_dir(ui_dir)
    app = create_app(
        runtime, token=token, allowed_origins=[*DEFAULT_ORIGINS, *(extra_origins or [])], ui_dir=ui
    )
    sock = bind_socket(port)
    actual_port = sock.getsockname()[1]
    sockets = [sock]
    runtime.local_port = actual_port
    remote = runtime.settings.remote
    if remote.enabled and remote.mode == "ip" and remote.host:
        # Solo en una IP propia (LAN/Tailscale), nunca 0.0.0.0; exige el token de dispositivo.
        if not is_local_address(remote.host):
            log.warning("Acceso remoto: %s no es una IP de este equipo", remote.host)
        else:
            try:
                sockets.append(bind_socket(remote.port, remote.host))
                runtime.remote_listening = True
            except OSError as exc:
                log.warning("Acceso remoto: no pude escuchar en %s:%s (%s)", remote.host, remote.port, exc)
    config = uvicorn.Config(app, log_level="warning", access_log=False, lifespan="off")
    server = uvicorn.Server(config)
    if announce:
        # Primera linea de stdout: la lee la app Tauri (ADR 0002).
        sys.stdout.write(json.dumps({"port": actual_port, "token": token}) + "\n")
        sys.stdout.flush()
    await runtime.apply_remote()  # modo tailscale: https://<equipo>.ts.net sin abrir puertos
    try:
        await server.serve(sockets=sockets)
    finally:
        await runtime.close()
