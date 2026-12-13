"""Seguridad de la API local: token por arranque y validacion de Host/Origin.

El motor escucha solo en 127.0.0.1, pero cualquier pagina web abierta en el
navegador puede intentar hablar con localhost (CSRF, DNS rebinding). Por eso:
- `Host` debe ser 127.0.0.1/localhost (rechaza DNS rebinding).
- `Origin`, si viene, debe estar en la lista permitida (app Tauri, Vite dev).
- Toda ruta salvo /api/health exige `Authorization: Bearer <token>`.

Con el acceso remoto (movil) activado se admite ademas el Host de esa interfaz y un
token de dispositivo aparte, que se puede revocar sin tocar el de la app.
"""

from __future__ import annotations

import hmac
import json
import secrets
from collections.abc import Callable, Iterable

from starlette.types import ASGIApp, Receive, Scope, Send

DEFAULT_ORIGINS = (
    "tauri://localhost",
    "http://tauri.localhost",
    "https://tauri.localhost",
    "http://localhost:1420",
    "http://127.0.0.1:1420",
)
PUBLIC_PATHS = frozenset({"/api/health", "/api/remote/pair"})
_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "[::1]"})


def new_token() -> str:
    return secrets.token_urlsafe(32)


class LocalSecurityMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        *,
        token: str,
        allowed_origins: Iterable[str] = DEFAULT_ORIGINS,
        extra_hosts: Callable[[], Iterable[str]] = tuple,
        extra_origins: Callable[[], Iterable[str]] = tuple,
        extra_tokens: Callable[[], Iterable[str]] = tuple,
    ) -> None:
        # Los extra_* son funciones: el acceso movil se activa y desactiva sin reiniciar.
        self.app = app
        self.token = token
        self.allowed_origins = frozenset(allowed_origins)
        self.extra_hosts = extra_hosts
        self.extra_origins = extra_origins
        self.extra_tokens = extra_tokens

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        host = _hostname(headers.get("host", "")).lower()
        if host not in _LOCAL_HOSTS and host not in {h.lower() for h in self.extra_hosts()}:
            await _deny(send, 421, "Host no permitido")
            return
        origin = headers.get("origin")
        allowed = origin is None or origin in self.allowed_origins or origin in set(self.extra_origins())
        if not allowed:
            await _deny(send, 403, "Origin no permitido")
            return
        path: str = scope["path"]
        if scope["method"] == "OPTIONS" or path in PUBLIC_PATHS or not path.startswith("/api/"):
            await self.app(scope, receive, send)
            return
        supplied = headers.get("authorization", "").encode()
        valid = [self.token, *(t for t in self.extra_tokens() if t)]
        # Compara con todos (sin cortar) para no filtrar cual coincide por el tiempo.
        matches = [hmac.compare_digest(supplied, f"Bearer {t}".encode()) for t in valid]
        if not any(matches):
            await _deny(send, 401, "Token invalido")
            return
        await self.app(scope, receive, send)


def _hostname(host_header: str) -> str:
    """`127.0.0.1:8000` -> `127.0.0.1`; `[::1]:8000` -> `[::1]`."""
    if host_header.startswith("["):
        return host_header.split("]", 1)[0] + "]"
    return host_header.rsplit(":", 1)[0]


async def _deny(send: Send, status: int, detail: str) -> None:
    body = json.dumps({"detail": detail}).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
        }
    )
    await send({"type": "http.response.body", "body": body})
