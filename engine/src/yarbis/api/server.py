"""`yarbis serve`: arranca la API en 127.0.0.1 y anuncia puerto y token por stdout."""

from __future__ import annotations

import json
import socket
import sys
from pathlib import Path

import uvicorn

from yarbis.api.app import create_app
from yarbis.api.security import DEFAULT_ORIGINS, new_token
from yarbis.providers.fake import FakeProvider, demo_script
from yarbis.runtime import Overrides, Runtime


def bind_socket(port: int) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", port))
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
) -> None:
    overrides = Overrides(workspace=workspace)
    if fake_provider:
        overrides.provider = FakeProvider(demo_script, delay=0.02)
        overrides.model = "fake"
    runtime = await Runtime.create(home, overrides=overrides)
    await runtime.start_background()
    token = token or new_token()
    app = create_app(runtime, token=token, allowed_origins=[*DEFAULT_ORIGINS, *(extra_origins or [])])
    sock = bind_socket(port)
    actual_port = sock.getsockname()[1]
    config = uvicorn.Config(app, log_level="warning", access_log=False, lifespan="off")
    server = uvicorn.Server(config)
    if announce:
        # Primera linea de stdout: la lee la app Tauri (ADR 0002).
        sys.stdout.write(json.dumps({"port": actual_port, "token": token}) + "\n")
        sys.stdout.flush()
    try:
        await server.serve(sockets=[sock])
    finally:
        await runtime.close()
