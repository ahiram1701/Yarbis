"""Cliente MCP (F5): conecta servidores MCP y expone sus herramientas al agente.

- Cada servidor vive en su propia tarea, duena del `async with Client(...)` (los
  cancel scopes de anyio deben abrirse y cerrarse en la misma tarea). La conexion
  se mantiene entre ejecuciones; las llamadas llegan desde otras tareas.
- Herramientas: `mcp__<servidor>__<herramienta>`, con el JSON Schema original y
  el riesgo configurado del servidor (por defecto `external`: siempre pregunta,
  salvo reglas allow como `mcp__github__*`).
- Secretos: `${secret:nombre}` en env/headers se resuelve desde el keyring.
- OAuth (servidores HTTP): PKCE + registro dinamico del SDK; tokens en keyring,
  callback en un servidor loopback temporal (127.0.0.1:OAUTH_PORT).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal
from urllib.parse import parse_qs, urlparse

from pydantic import BaseModel, ConfigDict, create_model

from yarbis.config import SECRET_REF, McpServerConfig
from yarbis.permissions import Risk
from yarbis.secrets import SecretStore, SecretStoreError
from yarbis.tools.base import ToolDefinition, ToolError

log = logging.getLogger(__name__)

OAUTH_PORT = int(os.environ.get("YARBIS_OAUTH_PORT", "33418"))
CONNECT_TIMEOUT = 30.0
State = Literal["connecting", "connected", "auth_required", "error", "stopped"]
_NAME_SAFE = re.compile(r"[^A-Za-z0-9_-]")


class McpToolInfo(BaseModel):
    name: str
    description: str = ""
    read_only: bool = False


class CatalogInput(BaseModel):
    key: str
    label: str


class CatalogEntry(BaseModel):
    id: str
    label: str
    description: str
    server: McpServerConfig
    inputs: list[CatalogInput] = []
    secrets: list[str] = []
    requires: str = ""
    # Lo que hay que hacer antes en la web del servicio, paso a paso.
    steps: list[str] = []
    help_url: str = ""


def load_catalog() -> list[CatalogEntry]:
    from importlib import resources

    raw = resources.files(__package__).joinpath("catalog.json").read_text(encoding="utf-8")
    return [CatalogEntry.model_validate(item) for item in json.loads(raw)]


class McpServerStatus(BaseModel):
    name: str
    state: State
    error: str | None = None
    auth_url: str | None = None
    tools: list[McpToolInfo] = []
    plugin: str | None = None


def tool_name(server: str, tool: str) -> str:
    return f"mcp__{server}__{_NAME_SAFE.sub('_', tool)}"[:64]


def resolve_secrets(value: str, secrets: SecretStore) -> str:
    def replace(match: re.Match[str]) -> str:
        secret = secrets.get(match.group(1))
        if secret is None:
            raise ToolError(f"Falta el secreto '{match.group(1)}' (configuralo en Ajustes)")
        return secret

    return SECRET_REF.sub(replace, value)


def render_result(result: Any) -> str:
    """CallToolResult -> texto para el modelo (ToolError si is_error)."""
    parts: list[str] = []
    for block in result.content or []:
        kind = getattr(block, "type", "")
        if kind == "text":
            parts.append(block.text)
        elif kind == "image":
            parts.append(f"[imagen {block.mime_type}, ~{len(block.data) * 3 // 4} bytes]")
        elif kind == "resource":
            resource = block.resource
            parts.append(getattr(resource, "text", None) or f"[recurso {resource.uri}]")
        elif kind == "resource_link":
            parts.append(f"[enlace {block.uri}]")
        else:
            parts.append(f"[{kind}]")
    if not parts and result.structured_content is not None:
        parts.append(json.dumps(result.structured_content, ensure_ascii=False, indent=1))
    text = "\n".join(parts)
    if result.is_error:
        raise ToolError(text or "El servidor MCP devolvio un error")
    return text or "(sin contenido)"


# --------------------------------------------------------------------------- OAuth


class KeyringTokenStorage:
    """TokenStorage del SDK guardado como JSON en el keyring."""

    def __init__(self, secrets: SecretStore, server: str, own_client: Any = None) -> None:
        self.secrets = secrets
        self.prefix = f"mcp-oauth-{server}"
        self.own_client = own_client  # cliente OAuth del usuario: gana al registrado solo

    def _get(self, kind: str) -> dict[str, Any] | None:
        raw = self.secrets.get(f"{self.prefix}-{kind}")
        return json.loads(raw) if raw else None

    def _set(self, kind: str, model: BaseModel) -> None:
        self.secrets.set(f"{self.prefix}-{kind}", model.model_dump_json(exclude_none=True))

    async def get_tokens(self):  # type: ignore[no-untyped-def]
        from mcp.shared.auth import OAuthToken

        data = self._get("tokens")
        return OAuthToken.model_validate(data) if data else None

    async def set_tokens(self, tokens: Any) -> None:
        self._set("tokens", tokens)

    async def get_client_info(self):  # type: ignore[no-untyped-def]
        from mcp.shared.auth import OAuthClientInformationFull

        if self.own_client is not None:
            return self.own_client
        data = self._get("client")
        return OAuthClientInformationFull.model_validate(data) if data else None

    async def set_client_info(self, client_info: Any) -> None:
        self._set("client", client_info)

    def clear(self) -> None:
        for kind in ("tokens", "client"):
            with contextlib.suppress(SecretStoreError):
                self.secrets.delete(f"{self.prefix}-{kind}")


# El redirect es un unico puerto fijo: los inicios de sesion van de uno en uno.
_LOGIN = asyncio.Lock()


def offline_access(url: str) -> str:
    """Google solo da token de renovacion si se pide asi; sin el habria que entrar cada hora."""
    if urlparse(url).hostname != "accounts.google.com":
        return url
    return f"{url}&access_type=offline&prompt=consent"


class LoopbackCallback:
    """Recibe el redirect OAuth en 127.0.0.1 y entrega code/state al SDK."""

    def __init__(self, port: int = OAUTH_PORT) -> None:
        self.port = port
        self.redirect_uri = f"http://127.0.0.1:{port}/callback"
        self._result: asyncio.Future[tuple[str, str | None, str | None]] | None = None
        self._server: asyncio.Server | None = None

    async def start(self) -> None:
        self._result = asyncio.get_running_loop().create_future()
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", self.port)

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            request_line = (await reader.readline()).decode("latin-1")
            while (await reader.readline()) not in (b"\r\n", b"\n", b""):
                pass
            target = request_line.split(" ")[1] if " " in request_line else "/"
            query = parse_qs(urlparse(target).query)
            code = query.get("code", [""])[0]
            body = "Yarbis: autorizacion recibida. Ya puedes cerrar esta ventana."
            if not code:
                body = "Yarbis: la autorizacion no se completo: " + query.get("error", ["sin codigo"])[0]
            writer.write(
                b"HTTP/1.1 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\nConnection: close\r\n\r\n"
                + body.encode()
            )
            await writer.drain()
            if code and self._result is not None and not self._result.done():
                self._result.set_result((code, query.get("state", [None])[0], query.get("iss", [None])[0]))
        finally:
            writer.close()

    async def wait(self, seconds: float = 300) -> tuple[str, str | None, str | None]:
        if self._result is None:
            raise RuntimeError("start() no se ha llamado")
        try:
            return await asyncio.wait_for(self._result, seconds)
        finally:
            await self.stop()

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            self._server = None


# --------------------------------------------------------------------------- conexion


@dataclass
class McpConnection:
    config: McpServerConfig
    secrets: SecretStore
    log_dir: Path
    client_factory: Callable[[McpServerConfig], Any] | None = None
    state: State = "stopped"
    error: str | None = None
    auth_url: str | None = None
    tools: list[Any] = field(default_factory=list[Any])
    _client: Any = None
    _task: asyncio.Task[None] | None = None
    _stop: asyncio.Event = field(default_factory=asyncio.Event)
    _ready: asyncio.Event = field(default_factory=asyncio.Event)

    def start(self) -> None:
        self.state, self.error, self.auth_url = "connecting", None, None
        self._stop.clear()
        self._ready.clear()
        self._task = asyncio.create_task(self._main(), name=f"mcp:{self.config.name}")

    def _build_client(self) -> Any:
        if self.client_factory is not None:
            return self.client_factory(self.config)
        from mcp import Client

        cfg = self.config
        if cfg.transport == "stdio":
            from mcp.client.stdio import StdioServerParameters, get_default_environment, stdio_client

            env = {
                **get_default_environment(),
                **{k: resolve_secrets(v, self.secrets) for k, v in cfg.env.items()},
            }
            params = StdioServerParameters(command=cfg.command, args=cfg.args, env=env, cwd=cfg.cwd)
            self.log_dir.mkdir(parents=True, exist_ok=True)
            errlog = (self.log_dir / f"mcp-{cfg.name}.log").open("a", encoding="utf-8")
            self._errlog = errlog
            return Client(stdio_client(params, errlog=errlog), read_timeout_seconds=CONNECT_TIMEOUT * 4)
        from mcp.client.streamable_http import streamable_http_client
        from mcp.shared._httpx_utils import create_mcp_http_client

        headers = {k: resolve_secrets(v, self.secrets) for k, v in cfg.headers.items()}
        auth = self._oauth_provider() if cfg.oauth else None
        http = create_mcp_http_client(headers=headers, auth=auth)
        return Client(
            streamable_http_client(cfg.url, http_client=http), read_timeout_seconds=CONNECT_TIMEOUT * 4
        )

    def _oauth_provider(self) -> Any:
        from mcp.client.auth import OAuthClientProvider
        from mcp.shared.auth import AuthorizationCodeResult, OAuthClientMetadata

        callback = LoopbackCallback(OAUTH_PORT)

        async def redirect(url: str) -> None:
            await _LOGIN.acquire()
            try:
                await callback.start()
            except BaseException:
                _LOGIN.release()
                raise
            url = offline_access(url)
            self.state, self.auth_url = "auth_required", url
            with contextlib.suppress(Exception):
                webbrowser.open(url)

        async def wait_code() -> AuthorizationCodeResult:
            try:
                code, state, iss = await callback.wait()
            finally:
                _LOGIN.release()
            self.state, self.auth_url = "connecting", None
            return AuthorizationCodeResult(code=code, state=state, iss=iss)

        metadata = OAuthClientMetadata.model_validate(
            {
                "client_name": "Yarbis",
                "redirect_uris": [callback.redirect_uri],
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"],
                "token_endpoint_auth_method": "none",
            }
        )
        return OAuthClientProvider(
            server_url=self.config.url,
            client_metadata=metadata,
            storage=KeyringTokenStorage(
                self.secrets, self.config.name, self._own_client(callback.redirect_uri)
            ),
            redirect_handler=redirect,
            callback_handler=wait_code,
        )

    def _own_client(self, redirect_uri: str) -> Any:
        from mcp.shared.auth import OAuthClientInformationFull

        cfg = self.config
        if not cfg.oauth_client_id:
            return None
        secret = self.secrets.get(cfg.oauth_client_secret) if cfg.oauth_client_secret else None
        if cfg.oauth_client_secret and not secret:
            raise ToolError(f"Falta la clave '{cfg.oauth_client_secret}' (Ajustes → Claves)")
        return OAuthClientInformationFull.model_validate(
            {
                "client_id": cfg.oauth_client_id,
                "client_secret": secret,
                "redirect_uris": [redirect_uri],
                "token_endpoint_auth_method": "client_secret_post" if secret else "none",
            }
        )

    async def _main(self) -> None:
        try:
            async with self._build_client() as client:
                tools: list[Any] = []
                cursor = None
                while True:
                    page = await client.list_tools(cursor=cursor)
                    tools.extend(page.tools)
                    cursor = page.next_cursor
                    if not cursor:
                        break
                self._client, self.tools, self.state = client, tools, "connected"
                self._ready.set()
                await self._stop.wait()
        except asyncio.CancelledError:
            raise
        except BaseException as exc:  # incluye ExceptionGroup de anyio
            self.state, self.error = "error", _describe(exc)
            log.warning("MCP %s: %s", self.config.name, self.error)
        finally:
            self._client = None
            if self.state != "error":
                self.state = "stopped"
            self._ready.set()
            errlog = getattr(self, "_errlog", None)
            if errlog is not None:
                errlog.close()

    async def wait_ready(self, seconds: float) -> None:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._ready.wait(), seconds)

    async def call(self, name: str, arguments: dict[str, Any]) -> str:
        if self._client is None or self.state != "connected":
            raise ToolError(f"El servidor MCP {self.config.name} no esta conectado ({self.state})")
        try:
            result = await self._client.call_tool(name, arguments)
        except ToolError:
            raise
        except Exception as exc:
            raise ToolError(f"MCP {self.config.name}: {_describe(exc)}") from exc
        return render_result(result)

    async def stop(self) -> None:
        self._stop.set()
        if self._task is not None:
            try:
                await asyncio.wait_for(asyncio.shield(self._task), 10)
            except (TimeoutError, Exception):
                self._task.cancel()
                with contextlib.suppress(BaseException):
                    await self._task
        self.state = "stopped"

    def status(self) -> McpServerStatus:
        infos = [
            McpToolInfo(
                name=t.name,
                description=t.description or "",
                read_only=bool(t.annotations and t.annotations.read_only_hint),
            )
            for t in self.tools
        ]
        return McpServerStatus(
            name=self.config.name,
            state=self.state,
            error=self.error,
            auth_url=self.auth_url,
            tools=infos if self.state == "connected" else [],
            plugin=self.config.plugin,
        )


def _describe(exc: BaseException) -> str:
    if isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        return _describe(exc.exceptions[0])
    return f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__


_Passthrough = create_model("McpArgs", __config__=ConfigDict(extra="allow"))


class McpManager:
    def __init__(
        self,
        secrets: SecretStore,
        log_dir: Path,
        client_factory: Callable[[McpServerConfig], Any] | None = None,
    ) -> None:
        self.secrets = secrets
        self.log_dir = log_dir
        self.client_factory = client_factory
        self.connections: dict[str, McpConnection] = {}

    async def apply(self, configs: list[McpServerConfig]) -> None:
        """Arranca, para o reinicia conexiones segun la configuracion."""
        wanted = {c.name: c for c in configs if c.enabled}
        for name, conn in list(self.connections.items()):
            if name not in wanted or wanted[name] != conn.config:
                await conn.stop()
                del self.connections[name]
        for name, config in wanted.items():
            if name not in self.connections:
                conn = McpConnection(config, self.secrets, self.log_dir, self.client_factory)
                self.connections[name] = conn
                conn.start()

    async def reconnect(self, name: str) -> None:
        conn = self.connections.get(name)
        if conn is None:
            raise KeyError(name)
        await conn.stop()
        conn.start()

    async def secret_changed(self, secret: str) -> None:
        """Reintenta los servidores que usan esa clave (p. ej. fallaron porque faltaba)."""
        names = [n for n, c in self.connections.items() if secret in c.config.secret_names()]
        await asyncio.gather(*(self.reconnect(n) for n in names))

    async def logout(self, name: str) -> None:
        KeyringTokenStorage(self.secrets, name).clear()
        if name in self.connections:
            await self.reconnect(name)

    async def wait_ready(self, seconds: float = 5.0) -> None:
        pending = [c for c in self.connections.values() if c.state == "connecting"]
        if pending:
            await asyncio.gather(*(c.wait_ready(seconds) for c in pending))

    def status(self) -> list[McpServerStatus]:
        return [c.status() for c in self.connections.values()]

    def read_only_tools(self) -> dict[str, tuple[str, str]]:
        """Las que su servidor declara de solo lectura: nombre completo -> (servidor, herramienta)."""
        return {
            tool_name(name, t.name): (name, t.name)
            for name, conn in self.connections.items()
            if conn.state == "connected"
            for t in conn.tools
            if t.annotations and t.annotations.read_only_hint
        }

    async def read(self, server: str, tool: str, arguments: dict[str, Any]) -> str:
        """Consulta sin modelo ni permiso por llamada (la regla ya esta aprobada): solo lectura."""
        if (server, tool) not in self.read_only_tools().values():
            raise ToolError(f"{tool} no esta conectada o no es de solo lectura.")
        return await self.connections[server].call(tool, arguments)

    def definitions(self) -> list[ToolDefinition]:
        out: list[ToolDefinition] = []
        for conn in self.connections.values():
            if conn.state != "connected":
                continue
            for tool in conn.tools:
                out.append(self._definition(conn, tool))
        return out

    def _definition(self, conn: McpConnection, tool: Any) -> ToolDefinition:
        original = tool.name

        async def func(**kwargs: Any) -> str:
            return await conn.call(original, kwargs)

        schema = dict(tool.input_schema or {"type": "object"})
        schema.setdefault("type", "object")
        return ToolDefinition(
            name=tool_name(conn.config.name, original),
            description=f"[MCP {conn.config.name}] {tool.description or original}"[:1024],
            risk=Risk(conn.config.risk),
            func=func,
            args_model=_Passthrough,
            category="mcp",
            concurrency_safe=False,
            timeout=180.0,
            input_schema=schema,
        )

    async def close(self) -> None:
        for conn in list(self.connections.values()):
            await conn.stop()
        self.connections.clear()


__all__ = [
    "CatalogEntry",
    "McpConnection",
    "McpManager",
    "McpServerStatus",
    "load_catalog",
    "render_result",
    "resolve_secrets",
    "tool_name",
]
