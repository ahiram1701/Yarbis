"""Raiz de composicion: une ajustes, almacenamiento, proveedores, herramientas y ejecuciones."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import itertools
import json
import logging
import subprocess
import time
import weakref
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from yarbis import __version__
from yarbis.agents import MAX_DEPTH, SPAWN_TOOLS, AgentType, SubagentHub, load_agent_types
from yarbis.app_updates import AppUpdates
from yarbis.attachments import (
    IMAGE_TYPES,
    MAX_TEXT_CHARS,
    MAX_UPLOAD_BYTES,
    AttachmentError,
    BlobStore,
    chunk_text,
    extract_text,
    guess_media_type,
    prepare_image,
    text_windows,
)
from yarbis.automations import Automations
from yarbis.browser import BrowserManager
from yarbis.channels.telegram import TOKEN_SECRET, TelegramChannel
from yarbis.checkpoints import CheckpointStore
from yarbis.computer import ComputerController
from yarbis.config import McpServerConfig, Settings, yarbis_home
from yarbis.core.bus import EventBus
from yarbis.core.compaction import Compactor
from yarbis.core.events import TERMINAL_EVENT_TYPES, Event
from yarbis.core.loop import AgentConfig, AgentRunner
from yarbis.core.messages import ContentBlock, DocumentBlock, ImageBlock, Message, TextBlock
from yarbis.core.prompts import system_prompt
from yarbis.core.run_manager import RunManager, RunState
from yarbis.followups import prompt_section as followup_prompt
from yarbis.forge import ForgeStore
from yarbis.install import bundled_site_packages, prune_stale_dist_info
from yarbis.interpreter import Interpreter
from yarbis.mcp import McpManager
from yarbis.memory import Embedder, MemoryIndex, OpenAICompatEmbedder
from yarbis.permissions import GrantStore, Mode, PermissionPolicy, Rule, WorkspaceGuard
from yarbis.plugins import PluginStore
from yarbis.proactive import Notifier, Scheduler
from yarbis.providers.base import ModelProvider, ModelRequest, PTextDelta
from yarbis.providers.factory import (
    DEFAULT_WINDOW,
    ModelInfo,
    build_provider,
    context_window,
    friendly_error,
    list_model_infos,
)
from yarbis.remote import (
    REMOTE_TOKEN_SECRET,
    BackgroundLock,
    TailscaleError,
    tailscale_hostname,
    tailscale_serve_ensure,
    tailscale_serve_remove,
)
from yarbis.search import RESEARCH_PROMPT
from yarbis.secrets import KeyringSecretStore, SecretStore, SecretStoreError
from yarbis.skills import Skill, load_skills, prompt_section
from yarbis.storage import AttachmentInfo, ProjectInfo, Store, create_engine_for, migrate
from yarbis.tools.base import ToolContext, ToolRegistry
from yarbis.tools.builtin import builtin_registry
from yarbis.tools.executor import Approver, ToolExecutor
from yarbis.voice import VOICE_PROMPT, VoiceService
from yarbis.webpush import PushService

SETTINGS_KEY = "settings"
PROJECT_INLINE_CHARS = 30_000  # conocimiento que cabe en el prompt; si no, project_search


log = logging.getLogger(__name__)


@dataclass
class Overrides:
    """Ajustes de esta sesion que no se guardan (flags de la CLI, tests)."""

    provider: ModelProvider | None = None
    model: str | None = None
    mode: Mode | None = None
    workspace: Path | None = None
    embedder: Embedder | None = None
    context_window: int | None = None


TEMPORARY_PROMPT = """
# Chat temporal
Esta conversacion se borra al cerrarla. No tienes memoria a largo plazo ni seguimientos aqui: no
ofrezcas recordar nada y, si te lo piden, explica que en un chat temporal no se guarda.
"""
WINDOW_TTL = 60.0  # la ventana de Ollama local cambia al cargar el modelo
MODELS_TTL = 300.0  # segundos de cache de la lista de modelos
# Segundos entre intentos de publicar en Tailscale; el ultimo se repite.
REMOTE_RETRY_DELAYS = (2.0, 5.0, 10.0, 20.0, 30.0, 60.0)


@dataclass
class ProviderModelsResult:
    provider: str
    label: str
    models: list[ModelInfo]
    error: str | None = None


@dataclass
class Runtime:
    home: Path
    store: Store
    secrets: SecretStore
    registry: ToolRegistry
    settings: Settings
    overrides: Overrides = field(default_factory=Overrides)
    runs: RunManager = field(init=False)
    events: EventBus = field(init=False)
    checkpoints: CheckpointStore = field(init=False)
    forge: ForgeStore = field(init=False)
    plugins: PluginStore = field(init=False)
    mcp: McpManager = field(init=False)
    blobs: BlobStore = field(init=False)
    memory: MemoryIndex = field(init=False)
    browser: BrowserManager = field(init=False)
    computer: ComputerController = field(init=False)
    notifier: Notifier = field(init=False)
    push: PushService = field(init=False)
    scheduler: Scheduler = field(init=False)
    automations: Automations = field(init=False)
    telegram: TelegramChannel | None = field(init=False, default=None)
    background: bool = field(init=False, default=False)
    remote_token: str | None = field(init=False, default=None)
    remote_listening: bool = field(init=False, default=False)
    local_port: int | None = field(init=False, default=None)  # puerto de la API en 127.0.0.1
    remote_url: str | None = field(init=False, default=None)  # https://pc.tailnet.ts.net:8444
    remote_error: str | None = field(init=False, default=None)
    _served: tuple[str, int] | None = field(init=False, default=None)
    _remote_lock: asyncio.Lock = field(init=False, default_factory=asyncio.Lock)
    _remote_retry: asyncio.Task[None] | None = field(init=False, default=None)
    _models: dict[str, tuple[float, ProviderModelsResult]] = field(init=False, default_factory=dict)
    _windows: dict[tuple[str, str], tuple[float, int]] = field(init=False, default_factory=dict)
    _lock: BackgroundLock | None = field(init=False, default=None)
    # Politicas de las ejecuciones en curso: cambiar el modo (en el chat o en Ajustes) vale
    # ya para la respuesta que esta en marcha, no solo para la siguiente.
    _live_policies: list[tuple[str, str | None, weakref.ReferenceType[PermissionPolicy]]] = field(
        init=False, default_factory=list
    )
    _embedder_cache: tuple[tuple[str, str], Embedder] | None = field(init=False, default=None)
    extensions: bool = True  # False: no conecta servidores MCP (p. ej. en mcp-serve)

    def __post_init__(self) -> None:
        self.events = EventBus()
        self.store.on_change = self.events.publish
        self.runs = RunManager(self.store, self._runner_factory)
        self.runs.listeners.append(self._publish_run_event)
        self.checkpoints = CheckpointStore(self.home / "checkpoints")
        self.forge = ForgeStore(self.home / "forge")
        self.plugins = PluginStore(self.home / "plugins")
        self.mcp = McpManager(self.secrets, self.home / "logs")
        self.blobs = BlobStore(self.home / "blobs")
        self.memory = MemoryIndex(self.store, self.embedder)
        self.browser = BrowserManager(self.home / "browser-profile")
        self.computer = ComputerController()
        self.notifier = Notifier(self)
        self.push = PushService(self, self.home / "push-subscriptions.json")
        self.updates = AppUpdates(self, self.home / "app-update.json")
        # Permisos dados un rato por conversacion (controlar el equipo); solo en memoria.
        self.grants = GrantStore()
        self.voice = VoiceService(self.home, lambda: self.settings, self.secrets)
        self.interpreter = Interpreter(self.home)
        self.notifier.sinks.append(self.push.deliver)
        self.scheduler = Scheduler(self)
        self.automations = Automations(self)
        self.runs.listeners.append(self.notifier.on_event)
        self.remote_token = self.optional_secret(REMOTE_TOKEN_SECRET)

    async def _publish_run_event(self, state: RunState, event: Event) -> None:
        if event.type == "run.started" or event.type in TERMINAL_EVENT_TYPES:
            kind = "run.started" if event.type == "run.started" else "run.finished"
            self.events.publish(kind, conversation_id=state.conversation_id, run_id=state.run_id)
        elif event.type in ("permission.requested", "permission.resolved"):
            self.events.publish(event.type, conversation_id=state.conversation_id, run_id=state.run_id)

    def embedder(self) -> Embedder | None:
        """Modelo de embeddings de los ajustes (None = memoria solo por palabras)."""
        if self.overrides.embedder is not None:
            return self.overrides.embedder
        config = self.settings.memory
        if not config.embedding_model:
            return None
        key = (config.embedding_provider, config.embedding_model)
        if self._embedder_cache and self._embedder_cache[0] == key:
            return self._embedder_cache[1]
        try:
            provider = self.settings.provider(config.embedding_provider)
        except KeyError:
            return None
        if provider.kind != "openai_compat":
            return None
        secret = self.secrets.get(provider.secret_name) if provider.secret_name else None
        embedder = OpenAICompatEmbedder(provider.base_url, config.embedding_model, secret)
        self._embedder_cache = (key, embedder)
        return embedder

    def mcp_servers(self) -> list[McpServerConfig]:
        """Los del usuario + los de plugins activos (si coincide el nombre, gana el del usuario)."""
        own = list(self.settings.mcp_servers)
        names = {s.name for s in own}
        extra = [s for s in self.plugins.mcp_servers(self.settings.disabled_plugins) if s.name not in names]
        return own + extra

    async def apply_extensions(self) -> None:
        """(Re)conecta los servidores MCP segun ajustes y plugins."""
        if self.extensions:
            await self.mcp.apply(self.mcp_servers())

    def skills(self, workspace: Path | None = None, *, include_disabled: bool = False) -> dict[str, Skill]:
        disabled = self.settings.disabled_plugins
        return load_skills(
            user_dir=self.home / "skills",
            workspace=workspace,
            plugin_dirs=self.plugins.skill_dirs(disabled),
            disabled=None if include_disabled else self.settings.disabled_skills,
        )

    def tool_registry(self) -> ToolRegistry:
        """Herramientas integradas + las forjadas aprobadas (se recalcula por ejecucion)."""
        from yarbis.forge.tools import forged_definition

        registry = self.registry.subset(self.registry.names())
        for entry in self.forge.approved():
            folder = self.forge.root / entry.name / f"v{entry.version}"
            registry.register(forged_definition(entry, folder))
        for definition in self.mcp.definitions():
            if definition.name not in registry:
                registry.register(definition)
        return registry

    @classmethod
    async def create(
        cls,
        home: Path | None = None,
        *,
        secrets: SecretStore | None = None,
        registry: ToolRegistry | None = None,
        overrides: Overrides | None = None,
        extensions: bool = True,
    ) -> Runtime:
        home = home or yarbis_home()
        home.mkdir(parents=True, exist_ok=True)
        db_path = home / "yarbis.db"
        migrate(db_path, backups_dir=home / "backups")
        store = Store(create_engine_for(db_path))
        raw = await store.get_setting(SETTINGS_KEY)
        settings = Settings.model_validate(raw) if raw else Settings()
        runtime = cls(
            home=home,
            store=store,
            secrets=secrets or KeyringSecretStore(),
            registry=registry or builtin_registry(),
            settings=settings,
            overrides=overrides or Overrides(),
        )
        runtime.extensions = extensions
        await runtime.apply_extensions()
        return runtime

    async def save_settings(self, settings: Settings | None = None) -> None:
        if settings is not None:
            self.settings = settings
        await self.store.set_setting(SETTINGS_KEY, self.settings.model_dump(mode="json"))
        await self.apply_extensions()
        self.scheduler.reschedule()
        if self.background:
            await self.apply_telegram()
        await self.apply_remote()
        self._windows.clear()
        self._models.clear()  # puede haber cambiado una URL o una clave
        await self.refresh_live_policies()
        self.events.publish("settings.updated")

    def conversation_mode(self, conv: dict[str, Any]) -> Mode:
        """El modo de la conversacion; sin uno propio, el de Ajustes."""
        return Mode(conv.get("mode") or self.settings.permissions.mode)

    @staticmethod
    def _run_mode(mode: Mode, forced: str | None) -> Mode:
        """El modo de una ejecucion. Lo desatendido (`forced`) usa el modo forzado, salvo que
        hayas elegido «Todo permitido» (no pregunta nunca) o «Plan» (aun mas estricto)."""
        return mode if forced is None or mode in (Mode.PLAN, Mode.FULL) else Mode(forced)

    def _track_policy(self, conversation_id: str, policy: PermissionPolicy, forced: str | None) -> None:
        self._live_policies = [entry for entry in self._live_policies if entry[2]() is not None]
        self._live_policies.append((conversation_id, forced, weakref.ref(policy)))

    async def refresh_live_policies(self, conversation_id: str | None = None) -> None:
        """Aplica el modo y las reglas actuales a lo que esta en marcha (las automatizaciones no
        se registran: siguen con lo aprobado en su regla)."""
        for conv_id, forced, ref in list(self._live_policies):
            policy = ref()
            if policy is None or (conversation_id is not None and conv_id != conversation_id):
                continue
            info = await self.store.get_conversation(conv_id)
            policy.mode = self._run_mode(self.conversation_mode(info.settings if info else {}), forced)
            policy.rules = self.settings.permissions.rules()
            if policy.mode is Mode.FULL:
                self._release_pending(conv_id, policy)

    def _release_pending(self, conversation_id: str, policy: PermissionPolicy) -> None:
        """Al pasar a «Todo permitido», lo que ya esperaba permiso sigue solo. Lo que frene una
        regla «Bloquear» o «Preguntar siempre» se queda en pantalla."""
        run_id = self.runs.active_run(conversation_id)
        if run_id is None or self.runs.get(run_id).tools is not None:
            return
        registry = self.tool_registry()
        for request in self.runs.pending_permissions(run_id):
            definition = registry.get(request.tool)
            if definition is None:
                continue
            try:
                subject = definition.subject(definition.args_model.model_validate(request.input))
            except ValidationError:
                continue
            if policy.decide(definition.name, definition.risk, subject).action == "allow":
                self.runs.resolve_permission(run_id, request.request_id, allowed=True)

    async def full_mode(self, conversation_id: str) -> bool:
        """¿Esta esa conversacion en «Todo permitido»?"""
        info = await self.store.get_conversation(conversation_id)
        return info is not None and self.conversation_mode(info.settings) is Mode.FULL

    async def remember_permission(self, rule: Rule) -> None:
        """ "Permitir siempre": la regla queda en Ajustes y vale para las proximas ejecuciones."""
        text = str(rule)
        permissions = self.settings.permissions
        if text in permissions.allow:
            return
        permissions.allow = [*permissions.allow, text]
        # Solo cambia una regla: no hace falta reaplicar extensiones, Telegram ni acceso remoto.
        await self.store.set_setting(SETTINGS_KEY, self.settings.model_dump(mode="json"))
        self.events.publish("settings.updated")

    def optional_secret(self, name: str) -> str | None:
        """Secreto que puede faltar: sin keyring (Linux headless) no impide arrancar."""
        try:
            return self.secrets.get(name)
        except SecretStoreError as exc:
            log.warning("Secreto %s no disponible: %s", name, exc)
            return None

    async def start_background(self) -> bool:
        """Planificador y Telegram: solo en `yarbis serve` y en un unico proceso.

        Si la app y el servicio de usuario corren a la vez, el primero se queda con el
        cerrojo y el otro solo sirve la API (asi las tareas no se ejecutan dos veces)."""
        lock = BackgroundLock(self.home / "background.lock")
        if not lock.acquire():
            return False
        self._lock = lock
        self.background = True
        # Chats temporales que se quedaron abiertos al cerrar de golpe.
        for conversation_id in await self.store.temporary_conversations():
            try:
                await self.delete_conversation(conversation_id)
            except Exception:  # se reintenta en el proximo arranque; lo demas tiene que arrancar
                log.exception("No se pudo borrar el chat temporal %s", conversation_id)
        self.scheduler.start()
        await self.automations.start()
        await self.apply_telegram()
        site = bundled_site_packages()
        if site is not None:
            await asyncio.to_thread(prune_stale_dist_info, site, __version__)
        await self.updates.on_start()
        return True

    def set_remote_token(self, token: str | None) -> None:
        """Sin keyring el token vale solo hasta reiniciar (no se guarda en claro)."""
        try:
            if token is None:
                self.secrets.delete(REMOTE_TOKEN_SECRET)
            else:
                self.secrets.set(REMOTE_TOKEN_SECRET, token)
        except SecretStoreError as exc:
            log.warning("Token movil solo en memoria: %s", exc)
        if token != self.remote_token:
            self.push.clear()  # los moviles desconectados dejan de recibir avisos
        self.remote_token = token

    async def apply_telegram(self, client: object | None = None) -> None:
        token = self.optional_secret(TOKEN_SECRET)
        wanted = self.settings.telegram.enabled and bool(token)
        if wanted and self.telegram is None and token:
            channel = TelegramChannel(self, token, client=client)  # type: ignore[arg-type]
            self.telegram = channel
            self.notifier.sinks.append(channel.deliver)
            self.runs.listeners.append(channel.on_event)
            channel.start()
        elif not wanted and self.telegram is not None:
            channel, self.telegram = self.telegram, None
            self.notifier.sinks.remove(channel.deliver)
            self.runs.listeners.remove(channel.on_event)
            await channel.stop()

    # ---------------------------------------------------------------- modelos

    def forget_models(self) -> None:
        self._models.clear()

    async def model_window(self, provider_id: str | None, model: str) -> int:
        """Ventana de contexto del modelo (con cache corta)."""
        if self.overrides.context_window is not None or self.overrides.provider is not None:
            return self.overrides.context_window or DEFAULT_WINDOW
        settings = self.settings.provider(provider_id)
        key = (settings.id, model)
        cached = self._windows.get(key)
        if cached and time.monotonic() - cached[0] < WINDOW_TTL:
            return cached[1]
        window = await context_window(settings, self.secrets, model)
        self._windows[key] = (time.monotonic(), window)
        return window

    async def provider_models(self, provider_id: str, *, refresh: bool = False) -> ProviderModelsResult:
        """Modelos de un proveedor con cache corta (Ollama tarda en responder /api/show)."""
        settings = self.settings.provider(provider_id)
        now = time.monotonic()
        cached = self._models.get(provider_id)
        if cached and not refresh and now - cached[0] < MODELS_TTL and cached[1].error is None:
            return cached[1]
        try:
            models = await asyncio.wait_for(list_model_infos(settings, self.secrets), 30)
            result = ProviderModelsResult(provider_id, settings.label or provider_id, models)
        except Exception as exc:
            result = ProviderModelsResult(
                provider_id, settings.label or provider_id, [], friendly_error(settings, exc)
            )
        self._models[provider_id] = (now, result)
        return result

    # ------------------------------------------------------------ acceso movil

    def remote_hosts(self) -> list[str]:
        remote = self.settings.remote
        if not remote.enabled:
            return []
        if remote.mode == "ip":
            return [remote.host] if remote.host else []
        return [self._served[0]] if self._served and self.remote_url else []

    def remote_origins(self) -> list[str]:
        remote = self.settings.remote
        if not remote.enabled:
            return []
        if remote.mode == "ip":
            return [f"http://{remote.host}:{remote.port}"] if remote.host else []
        return [self.remote_url] if self.remote_url else []

    def _known_ports(self) -> list[int]:
        try:
            data = json.loads((self.home / "remote-ports.json").read_text(encoding="utf-8"))
            return [int(p) for p in data if isinstance(p, int)]
        except (OSError, ValueError, TypeError):
            return []

    def _remember_port(self, port: int) -> None:
        ports = [*[p for p in self._known_ports() if p != port][-9:], port]
        with contextlib.suppress(OSError):
            (self.home / "remote-ports.json").write_text(json.dumps(ports), encoding="utf-8")

    async def apply_remote(self) -> None:
        """Modo tailscale: publica (o retira) https://<equipo>.ts.net:<puerto> sin reiniciar.

        Solo lo hace el proceso con el cerrojo (app o servicio), y solo toca su propia regla.
        Si falla (p. ej. al encender el equipo, Tailscale aun no ha conectado), sigue
        intentandolo en segundo plano: la regla vieja apunta a un puerto que ya no existe."""
        if self.local_port is None or not self.background:
            return
        async with self._remote_lock:
            await self._publish_remote(self.local_port)
        if self.remote_error and (self._remote_retry is None or self._remote_retry.done()):
            self._remote_retry = asyncio.create_task(self._retry_remote(self.local_port))

    async def _retry_remote(self, local_port: int) -> None:
        for delay in itertools.chain(REMOTE_RETRY_DELAYS, itertools.repeat(REMOTE_RETRY_DELAYS[-1])):
            await asyncio.sleep(delay)
            async with self._remote_lock:
                if self.remote_error:  # si no, ya lo arreglo un guardado o «Reintentar»
                    await self._publish_remote(local_port)
                    if not self.remote_error:
                        self.events.publish("settings.updated")  # Ajustes > Movil se refresca
            if not self.remote_error:
                return

    async def _publish_remote(self, local_port: int) -> None:
        remote = self.settings.remote
        wanted = remote.enabled and remote.mode == "tailscale"
        if self._served and (not wanted or self._served[1] != remote.https_port):
            host, port = self._served
            ours = [local_port, *self._known_ports()]
            with contextlib.suppress(TailscaleError, OSError, subprocess.SubprocessError):
                await asyncio.to_thread(tailscale_serve_remove, host, port, ours)
            self._served = None
            self.remote_url = None
        if not wanted:
            self.remote_error = None
            return
        try:
            host = await asyncio.to_thread(tailscale_hostname)
            url = await asyncio.to_thread(
                tailscale_serve_ensure,
                host,
                remote.https_port,
                local_port,
                previous_ports=self._known_ports(),
            )
        except (TailscaleError, OSError, subprocess.SubprocessError) as exc:
            if self.remote_error != str(exc):  # los reintentos no repiten el mismo aviso
                log.warning("Acceso movil por Tailscale: %s", exc)
            self.remote_error = str(exc)
            self.remote_url = None
            return
        self._remember_port(local_port)
        self._served = (host, remote.https_port)
        self.remote_url = url
        self.remote_error = None

    async def close(self) -> None:
        if self._remote_retry is not None:
            self._remote_retry.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._remote_retry
        await self.automations.stop()
        await self.scheduler.stop()
        await self.notifier.close()
        if self._lock is not None:
            self._lock.release()
        if self.telegram is not None:
            await self.telegram.stop()
        await self.browser.close()
        await self.mcp.close()
        await self.store.close()

    # ------------------------------------------------------------------ fabrica

    # ------------------------------------------------------- adjuntos y proyectos

    async def ingest(self, data: bytes, name: str, media_type: str | None = None) -> AttachmentInfo:
        """Guarda un fichero que ya esta en memoria (pruebas, Telegram)."""
        if len(data) > MAX_UPLOAD_BYTES:
            raise AttachmentError(f"El fichero supera {MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
        tmp = self.blobs.temp_path()
        await asyncio.to_thread(tmp.write_bytes, data)
        try:
            return await self.ingest_file(tmp, name, media_type)
        finally:
            tmp.unlink(missing_ok=True)

    async def ingest_file(self, path: Path, name: str, media_type: str | None = None) -> AttachmentInfo:
        """Guarda un fichero subido que ya esta en disco (lo mueve al almacen) y extrae su texto.

        Los documentos con mas texto del que cabe en un mensaje se indexan para que el
        modelo los busque y los lea por partes (`attachment_search`, `attachment_read`)."""
        size = (await asyncio.to_thread(path.stat)).st_size
        if size > MAX_UPLOAD_BYTES:
            raise AttachmentError(f"El fichero supera {MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
        media = guess_media_type(name, media_type)
        text = None if media in IMAGE_TYPES else await asyncio.to_thread(extract_text, path, name, media)
        digest = await asyncio.to_thread(self.blobs.put_path, path)
        if text is not None:
            await asyncio.to_thread(self.blobs.put_text, digest, text)
        info = await self.store.add_attachment(
            sha256=digest,
            name=name,
            media_type=media,
            size=size,
            text_chars=None if text is None else len(text),
        )
        if text is not None and len(text) > MAX_TEXT_CHARS:
            await self.index_attachment(info, text)
        return info

    async def index_attachment(self, info: AttachmentInfo, text: str | None = None) -> None:
        if text is None:
            text = await self.attachment_text(info)
        if text:
            await self.store.index_attachment(info.id, text_windows(text))

    async def attachment_text(self, info: AttachmentInfo) -> str | None:
        cached = await asyncio.to_thread(self.blobs.get_text, info.sha256)
        if cached is not None:
            return cached
        # Adjuntos de antes de la cache de texto: se extrae una vez y se guarda.
        if info.text_chars is None:
            return None
        found = await asyncio.to_thread(
            extract_text, self.blobs.path(info.sha256), info.name, info.media_type
        )
        if found is not None:
            await asyncio.to_thread(self.blobs.put_text, info.sha256, found)
        return found

    async def user_message(self, text: str, attachment_ids: list[str] | None = None) -> Message:
        blocks: list[ContentBlock] = []
        for attachment_id in attachment_ids or []:
            info = await self.store.get_attachment(attachment_id)
            if info is None:
                raise AttachmentError(f"Adjunto desconocido: {attachment_id}")
            if info.media_type in IMAGE_TYPES:
                try:
                    media, data = await asyncio.to_thread(
                        prepare_image, self.blobs.path(info.sha256), info.media_type
                    )
                except AttachmentError as exc:
                    blocks.append(TextBlock(text=f"(imagen {info.name} no enviada: {exc})"))
                    continue
                encoded = base64.b64encode(data).decode()
                blocks.append(
                    ImageBlock(media_type=media, data=encoded, name=info.name, attachment_id=info.id)
                )
                continue
            content = await self.attachment_text(info)
            if content is None:
                content = f"(fichero binario de {info.size} bytes: no se puede leer como texto)"
            blocks.append(
                DocumentBlock(
                    attachment_id=info.id,
                    name=info.name,
                    media_type=info.media_type,
                    text=content[:MAX_TEXT_CHARS],
                    truncated=len(content) > MAX_TEXT_CHARS,
                )
            )
        blocks.append(TextBlock(text=text))
        return Message(role="user", content=blocks)

    async def add_project_file(self, project_id: str, attachment_id: str) -> ProjectInfo:
        info = await self.store.get_attachment(attachment_id)
        if info is None:
            raise AttachmentError(f"Adjunto desconocido: {attachment_id}")
        content = None if info.media_type in IMAGE_TYPES else await self.attachment_text(info)
        await self.store.add_project_file(project_id, attachment_id, chunk_text(content) if content else [])
        project = await self.store.get_project(project_id)
        if project is None:
            raise AttachmentError("Proyecto desconocido")
        return project

    async def conversation_context(
        self, settings: dict[str, Any]
    ) -> tuple[dict[str, Any], ProjectInfo | None]:
        """Ajustes efectivos de una conversacion (el workspace del proyecto si no tiene uno propio)."""
        project_id = settings.get("project_id")
        project = await self.store.get_project(project_id) if project_id else None
        if project and project.workspace and not settings.get("workspace"):
            settings = {**settings, "workspace": project.workspace}
        return settings, project

    async def project_prompt(self, project: ProjectInfo) -> str:
        lines = [f"\n# Proyecto: {project.name}"]
        if project.instructions.strip():
            lines.append(project.instructions.strip())
        texts: list[tuple[str, str]] = []
        for file in project.files:
            if file.media_type in IMAGE_TYPES:
                continue
            content = await self.attachment_text(file)
            if content:
                texts.append((file.name, content))
        if texts:
            total = sum(len(c) for _, c in texts)
            lines.append("\n## Conocimiento del proyecto")
            if total <= PROJECT_INLINE_CHARS:
                lines += [f'<documento nombre="{n}">\n{c}\n</documento>' for n, c in texts]
            else:
                lines.append("Ficheros: " + ", ".join(n for n, _ in texts))
                lines.append("Son demasiado largos para incluirlos: busca en ellos con `project_search`.")
        return "\n".join(lines) + "\n"

    async def complete(self, prompt: str, system: str = "", max_tokens: int | None = 4096) -> str:
        """Una peticion al modelo por defecto, sin herramientas (apps de artefactos, utilidades)."""
        provider = self.overrides.provider or build_provider(self.settings.provider(None), self.secrets)
        model = self.overrides.model or self.settings.model_for(None)
        request = ModelRequest(
            model=model, system=system, messages=[Message.user(prompt)], max_tokens=max_tokens
        )
        parts: list[str] = []
        async for event in provider.stream(request):
            if isinstance(event, PTextDelta):
                parts.append(event.text)
        return "".join(parts)

    def workspace_path(self, conversation_settings: dict[str, Any] | None = None) -> Path:
        conv = conversation_settings or {}
        if self.overrides.workspace is not None:
            return self.overrides.workspace
        if conv.get("workspace"):
            return Path(conv["workspace"])
        if self.settings.workspace:
            return Path(self.settings.workspace)
        default = self.home / "workspace"
        default.mkdir(parents=True, exist_ok=True)
        return default

    def _followup_prompt(self) -> str:
        proactive = self.settings.proactive
        if not proactive.followups_enabled:
            return ""
        return followup_prompt(can_create=proactive.followups_by_yarbis)

    async def _forget_attachments(self, conversation_id: str) -> None:
        for sha in await self.store.forget_attachments_of(conversation_id):
            await asyncio.to_thread(self.blobs.remove, sha)

    async def uploaded_to(self, info: AttachmentInfo, conversation_id: str) -> None:
        """Un adjunto subido a un chat temporal se borra con el, aunque no llegue a enviarse."""
        conversation = await self.store.get_conversation(conversation_id)
        if conversation is not None and not conversation.settings.get("temporary"):
            return
        await self.store.attachment_belongs_to(info.id, conversation_id)
        if await self.store.get_conversation(conversation_id) is None:
            await self._forget_attachments(conversation_id)  # salio del chat mientras subia
            raise AttachmentError("La conversacion ya no existe")

    async def delete_conversation(self, conversation_id: str) -> bool:
        """Borra una conversacion. De una temporal no queda nada: ni adjuntos ni ficheros."""
        info = await self.store.get_conversation(conversation_id)
        if info is None:
            return False
        if info.settings.get("temporary"):
            active = self.runs.active_run(conversation_id)
            if active is not None:
                await self.runs.cancel(active)
            await self._forget_attachments(conversation_id)
            await self.store.delete_setting(f"todos:{conversation_id}")
            await asyncio.to_thread(self.interpreter.forget, conversation_id)
        return await self.store.delete_conversation(conversation_id)

    async def _runner_factory(
        self,
        conversation_id: str,
        approver: Approver,
        forced_mode: str | None = None,
        voice: bool = False,
        research: bool = False,
        tools: frozenset[str] | None = None,
    ) -> tuple[AgentRunner, ToolContext]:
        info = await self.store.get_conversation(conversation_id)
        conv, project = await self.conversation_context(info.settings if info else {})
        provider_id = conv.get("provider")
        provider = self.overrides.provider or build_provider(
            self.settings.provider(provider_id), self.secrets
        )
        model = self.overrides.model or conv.get("model") or self.settings.model_for(provider_id)
        mode = self.overrides.mode or self.conversation_mode(conv)
        if tools is None:
            mode = self._run_mode(mode, forced_mode)
        elif forced_mode is not None and mode is not Mode.PLAN:
            mode = Mode(forced_mode)  # automatizacion: nunca mas permisiva que el modo forzado
        workspace = WorkspaceGuard(self.workspace_path(conv))
        rules = self.settings.permissions.rules()
        if tools is not None:
            # Automatizacion: lo aprobado en la regla y nada mas. Los «Permitir siempre» que diste
            # estando delante no valen aqui; lo que prohibiste, si.
            rules = [r for r in rules if r.action == "deny"]
            rules += [Rule("allow", name) for name in tools]
        policy = PermissionPolicy(mode=mode, rules=rules)
        if forced_mode is None:
            # El permiso de controlar el equipo vale un rato en toda la conversacion (en el
            # modo voz cada frase es una ejecucion). Lo desatendido no lo hereda.
            policy.grants = self.grants.for_conversation(conversation_id)
        if tools is None and self.overrides.mode is None:
            self._track_policy(conversation_id, policy, forced_mode)
            # Registrar y despues releer: un cambio de modo mientras se cargaba la
            # conversacion (o su proyecto) no se pierde.
            await self.refresh_live_policies(conversation_id)

        temporary = bool(conv.get("temporary"))

        async def audit(entry: dict[str, object]) -> None:
            if temporary:  # que herramienta se uso, pero no con que
                entry = {k: v for k, v in entry.items() if k != "input"}
            await self.store.audit(
                str(entry.get("kind", "event")), {**entry, "conversation_id": conversation_id}
            )

        await self.mcp.wait_ready(5.0)
        registry = self.tool_registry()
        if temporary:
            registry = ToolRegistry(
                d
                for n in registry.names()
                if (d := registry.get(n)) is not None
                and d.category not in ("memory", "followups", "automations")
            )
        if tools is not None:
            registry = registry.subset(tools)
        remember = self.remember_permission if tools is None else None
        executor = ToolExecutor(registry, policy, approver=approver, audit=audit, on_remember=remember)
        skills = self.skills(workspace.primary) if tools is None else {}
        base_prompt = system_prompt(
            workspace=str(workspace.primary),
            custom_instructions=self.settings.custom_instructions,
            name=self.settings.appearance.assistant_name,
            extra=prompt_section(skills)
            + (await self.project_prompt(project) if project else "")
            + (TEMPORARY_PROMPT if temporary else self._followup_prompt() if tools is None else "")
            + (VOICE_PROMPT if voice else "")
            + (RESEARCH_PROMPT if research else ""),
        )
        max_turns = max(self.settings.max_turns, 40) if research else self.settings.max_turns
        config = AgentConfig(model=model, system_prompt=base_prompt, max_turns=max_turns)

        async def window() -> int:
            return await self.model_window(provider_id, model)

        async def save_summary(count: int, summary: str) -> None:
            await self.store.save_summary(conversation_id, count, summary)

        compactor = Compactor(
            provider,
            model,
            window,
            saved=await self.store.get_summary(conversation_id),
            save=save_summary,
        )

        def build_subagent(agent: AgentType, depth: int) -> AgentRunner:
            # Interseccion con las herramientas del padre; sin crear mas al limite.
            names = [n for n in registry.names() if agent.tools is None or n in agent.tools]
            if depth >= MAX_DEPTH:
                names = [n for n in names if n not in SPAWN_TOOLS]
            child = ToolExecutor(
                registry.subset(names),
                policy,
                approver=approver,
                audit=audit,
                on_remember=self.remember_permission,
            )
            prompt = f"{agent.prompt}\n\n{base_prompt}"
            return AgentRunner(
                provider,
                child,
                AgentConfig(model=model, system_prompt=prompt),
                Compactor(provider, model, window),
            )

        def subagent_context(parent: ToolContext, hub: SubagentHub) -> ToolContext:
            return ToolContext(
                workspace=parent.workspace,
                run_id=parent.run_id,
                conversation_id=parent.conversation_id,
                store=self.store,
                checkpoints=self.checkpoints,
                extras={
                    "subagents": hub,
                    "forge": self.forge,
                    "memory": self.memory,
                    "browser": self.browser,
                    "computer": self.computer,
                    "skills": skills,
                    "project_id": conv.get("project_id"),
                    "followup_settings": lambda: self.settings.proactive,
                    "attachments": self,
                    "interpreter": self.interpreter,
                    "automations": self.automations,
                    "full_mode": lambda: policy.mode is Mode.FULL,
                    "images": lambda: (self.settings, self.secrets),
                    "web": lambda: (self.settings.web, self.secrets),
                },
            )

        hub = SubagentHub(
            build_runner=build_subagent,
            make_context=subagent_context,
            types=load_agent_types(
                self.home / "agents", self.plugins.agent_dirs(self.settings.disabled_plugins)
            ),
        )
        ctx = ToolContext(
            workspace=workspace,
            store=self.store,
            checkpoints=self.checkpoints,
            extras={
                "subagents": hub,
                "forge": self.forge,
                "memory": self.memory,
                "browser": self.browser,
                "computer": self.computer,
                "skills": skills,
                "project_id": conv.get("project_id"),
                "followup_settings": lambda: self.settings.proactive,
                "attachments": self,
                "interpreter": self.interpreter,
                "automations": self.automations,
                "full_mode": lambda: policy.mode is Mode.FULL,
                "images": lambda: (self.settings, self.secrets),
                "web": lambda: (self.settings.web, self.secrets),
            },
        )
        ctx.on_close.append(hub.close)
        return AgentRunner(provider, executor, config, compactor), ctx
