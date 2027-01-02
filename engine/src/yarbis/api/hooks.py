"""Webhooks de las automatizaciones: una puerta aparte, solo en este equipo.

No comparte puerto con la API: esta tiene un puerto nuevo en cada arranque y puede publicarse
por Tailscale. Aqui solo existe `POST /hooks/<regla>`, con el secreto de esa regla.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import logging
import socket
import sys
import time
import uuid
from collections.abc import Callable, Generator
from typing import TYPE_CHECKING

import uvicorn
from starlette.types import Message, Receive, Scope, Send

from yarbis.api.security import _deny, _hostname  # pyright: ignore[reportPrivateUsage]

if TYPE_CHECKING:
    from yarbis.storage import Store

log = logging.getLogger(__name__)

MAX_BODY = 64 * 1024
MAX_WAITING = 100
RETRY_SECONDS = 60.0


class _QuietServer(uvicorn.Server):
    @contextlib.contextmanager
    def capture_signals(self) -> Generator[None]:
        yield  # las senales (Ctrl+C) son del servidor principal


def _bind(port: int) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if sys.platform == "win32":
            # Sin esto, otro programa podria escuchar en el mismo puerto sin que se note.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", port))
        sock.listen(64)
    except OSError:
        sock.close()
        raise
    return sock


class HookServer:
    def __init__(self, store: Store, on_event: Callable[[], None]) -> None:
        self.store = store
        self.on_event = on_event
        self.port: int | None = None  # None = cerrado
        self.error: str | None = None
        self._wanted: int | None = None
        self._retry_at = 0.0
        self._server: _QuietServer | None = None
        self._task: asyncio.Task[None] | None = None

    async def sync(self, wanted: bool, port: int) -> None:
        """Abre o cierra segun haya reglas activas de webhook."""
        target = port if wanted else None
        if self._task is not None and self._task.done():
            await self.stop()
        if target == self._wanted and (target == self.port or time.monotonic() < self._retry_at):
            return
        await self.stop()
        self._wanted = target
        if target is None:
            return
        try:
            sock = _bind(target)
        except OSError as exc:
            self.error = f"El puerto {target} está ocupado o no se puede abrir ({exc.strerror or exc})."
            self._retry_at = time.monotonic() + RETRY_SECONDS
            log.warning("Webhooks: %s", self.error)
            return
        config = uvicorn.Config(
            self.app,
            log_level="warning",
            access_log=False,
            lifespan="off",
            interface="asgi3",
            timeout_graceful_shutdown=2,
        )
        self._server = _QuietServer(config)
        self._task = asyncio.create_task(self._server.serve(sockets=[sock]), name="hooks")
        self.port = target

    async def stop(self) -> None:
        if self._server is not None and self._task is not None:
            self._server.should_exit = True
            await asyncio.wait({self._task}, timeout=5)
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        self._server = self._task = self.port = self.error = self._wanted = None

    async def app(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        if _hostname(headers.get("host", "")).lower() not in ("127.0.0.1", "localhost"):
            await _deny(send, 421, "Host no permitido")
            return
        if "origin" in headers:  # una pagina web abierta en el navegador
            await _deny(send, 403, "Origin no permitido")
            return
        prefix, _, automation_id = scope["path"].rpartition("/")
        if prefix != "/hooks" or not automation_id:
            await _deny(send, 404, "No existe")
            return
        if scope["method"] != "POST":
            await _deny(send, 405, "Usa POST")
            return
        digest = await self.store.automation_secret(automation_id)
        supplied = hashlib.sha256(headers.get("authorization", "").removeprefix("Bearer ").encode())
        if not hmac.compare_digest(supplied.hexdigest(), digest or "") or digest is None:
            await _deny(send, 401, "Secreto invalido")
            return
        body = await _read_body(receive)
        if body is None:
            await _deny(send, 413, "Como mucho 64 KB")
            return
        status, detail = await self._accept(automation_id, body, headers.get("idempotency-key", ""))
        await _deny(send, status, detail)

    async def _accept(self, automation_id: str, body: bytes, key: str) -> tuple[int, str]:
        from yarbis.automations import meets
        from yarbis.storage import NewEvent

        rule = await self.store.get_automation(automation_id)
        if rule is None or rule.status != "active" or rule.trigger.kind != "hook":
            return 409, "La automatizacion no esta activa"
        if await self.store.count_automation_events(automation_id, "pending") >= MAX_WAITING:
            return 429, "Demasiados eventos en espera"
        text = body.decode("utf-8", "replace")
        with contextlib.suppress(ValueError):
            text = json.dumps(json.loads(text), ensure_ascii=False, indent=1)
        digest = hashlib.sha256((key or uuid.uuid4().hex).encode()).hexdigest()
        first = " ".join(text.split())[:120]
        event = NewEvent(
            f"hook:{digest}",
            f"Webhook: {first}" if first else "Webhook recibido",
            text,
            status="pending" if meets(rule.condition, text) else "skipped",
        )
        added = await self.store.add_automation_events(automation_id, [event], version=rule.version)
        if not added:
            return 200, "Repetido: ya estaba recibido"
        self.on_event()
        return 202, "Recibido"


async def _read_body(receive: Receive) -> bytes | None:
    body = b""
    while True:
        message: Message = await receive()
        if message["type"] != "http.request":
            return None
        body += message.get("body", b"")
        if len(body) > MAX_BODY:
            return None
        if not message.get("more_body"):
            return body
