"""API HTTP del motor: REST para comandos y SSE para eventos de ejecucion."""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import subprocess
import time
from collections.abc import AsyncIterator, Iterable
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote, urlencode

import httpx
from fastapi import FastAPI, Form, Header, HTTPException, Query, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from yarbis import __version__, app_icon, export
from yarbis.api.schemas import (
    AppIconStatus,
    ArtifactAnswer,
    ArtifactAsk,
    ArtifactData,
    ArtifactPatch,
    ArtifactShare,
    AutomationActivate,
    AutomationSecret,
    AutomationsStatus,
    AutomationTool,
    ConversationCreate,
    ConversationDetail,
    ConversationFork,
    ConversationPatch,
    DevicePairRequest,
    DevicePairResult,
    EditMessage,
    FollowupCreate,
    FollowupPatch,
    Health,
    LegacyImportRequest,
    MemoryCreate,
    ModelInfo,
    NotificationsRead,
    PairingCode,
    PermissionDecision,
    PluginInstall,
    PresenceUpdate,
    ProjectCreate,
    ProjectFileAdd,
    ProjectPatch,
    ProviderModels,
    PushEndpoint,
    PushInfo,
    PushSubscription,
    RemoteStatus,
    RunRef,
    ScheduledTaskStatus,
    SecretStatus,
    SecretValue,
    SendMessage,
    SentMessage,
    ServiceStatus,
    SettingsView,
    SkillInfo,
    SpeakRequest,
    TelegramStatus,
    ToolInfo,
    Transcription,
)
from yarbis.api.security import DEFAULT_ORIGINS, LocalSecurityMiddleware, new_token
from yarbis.app_updates import UpdateReport, UpdateStatus, UpdateUnavailableError
from yarbis.attachments import IMAGE_TYPES, MAX_UPLOAD_BYTES, AttachmentError
from yarbis.automation_specs import AutomationEventInfo, AutomationInfo, AutomationSpec
from yarbis.automations import AutomationError
from yarbis.channels.telegram import PAIRING_SECONDS, TOKEN_SECRET
from yarbis.checkpoints import CheckpointError, FileChange
from yarbis.config import Settings
from yarbis.core.bus import BusEvent
from yarbis.core.events import Event
from yarbis.core.messages import Message, TextBlock
from yarbis.core.run_manager import ConversationBusyError, UnknownRunError
from yarbis.followups import FollowupError, effective_repeat, parse_when, validate
from yarbis.forge import ForgedVersion, ForgeError, describe_backend
from yarbis.legacy_import import ImportReport, import_legacy
from yarbis.mcp import CatalogEntry, McpServerStatus, load_catalog
from yarbis.plugins import PluginError, PluginInfo
from yarbis.proactive import valid_schedule
from yarbis.providers.factory import friendly_error
from yarbis.remote import local_addresses, service_installed, uninstall_service
from yarbis.remote_pairing import CODE_SECONDS, DevicePairing
from yarbis.runtime import Runtime
from yarbis.search import wants_research
from yarbis.secrets import SecretStoreError
from yarbis.storage import (
    ArtifactDataError,
    ArtifactDetail,
    ArtifactInfo,
    AttachmentInfo,
    ConversationInfo,
    FollowupInfo,
    ForkError,
    MemoryEntry,
    NotificationInfo,
    ProjectInfo,
    SearchHit,
)
from yarbis.tools.base import ToolError
from yarbis.voice import VoiceError, VoiceStatus, WakeResult, WakeUnavailableError
from yarbis.webpush import PushError

API_VERSION = "2"
SSE_KEEPALIVE_SECONDS = 15.0
UPLOAD_BLOCK = 1024 * 1024
MAX_VOICE_BYTES = 25 * 1024 * 1024


def _secret_names(runtime: Runtime) -> list[str]:
    names = {p.secret_name for p in runtime.settings.providers if p.secret_name}
    for server in runtime.mcp_servers():
        names |= server.secret_names()
    names.add(TOKEN_SECRET)
    names |= {runtime.settings.web.tavily_secret, runtime.settings.web.brave_secret}
    return sorted(names)


def create_app(
    runtime: Runtime,
    *,
    token: str,
    allowed_origins: Iterable[str] = DEFAULT_ORIGINS,
    ui_dir: Path | None = None,
) -> FastAPI:
    origins = list(allowed_origins)
    # Version del contrato de la API (no la del producto: asi openapi.json no cambia en cada release).
    app = FastAPI(title="Yarbis", version=API_VERSION, docs_url=None, redoc_url=None)
    app.add_middleware(
        LocalSecurityMiddleware,
        token=token,
        allowed_origins=origins,
        extra_hosts=runtime.remote_hosts,
        extra_origins=runtime.remote_origins,
        extra_tokens=lambda: [runtime.remote_token or ""],
    )
    # La PWA movil es del mismo origen que la API: no necesita CORS. Esto es para la app y Vite.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Last-Event-ID"],
    )
    app.state.runtime = runtime

    async def require_conversation(conversation_id: str) -> ConversationInfo:
        info = await runtime.store.get_conversation(conversation_id)
        if info is None:
            raise HTTPException(404, "Conversacion no encontrada")
        return info

    # ----------------------------------------------------------------- general

    @app.get("/api/health")
    async def health() -> Health:
        return Health(version=__version__, idle=runtime.runs.idle)

    # ------------------------------------------- actualizaciones de la app

    @app.get("/api/app/update")
    async def app_update() -> UpdateStatus:
        """Version actual y la nueva que encontro la app de escritorio (si hay)."""
        return runtime.updates.status()

    @app.post("/api/app/update/status")
    async def app_update_report(body: UpdateReport) -> UpdateStatus:
        """La app de escritorio informa lo que encontro y en que paso va."""
        return await runtime.updates.report(body)

    @app.post("/api/app/update/check")
    async def app_update_check() -> UpdateStatus:
        """Pide a la app de escritorio que busque una version nueva ya."""
        try:
            return runtime.updates.request_check()
        except UpdateUnavailableError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/api/app/update/install")
    async def app_update_install() -> UpdateStatus:
        """Pide a la app de escritorio que instale (espera a que el motor quede libre)."""
        try:
            status = runtime.updates.request_install()
        except UpdateUnavailableError as exc:
            raise HTTPException(409, str(exc)) from exc
        await runtime.store.audit("app.update.requested", {"version": status.available})
        return status

    @app.get("/api/events")
    async def engine_events() -> StreamingResponse:
        """Cambios de cualquier cliente (conversaciones, ejecuciones, avisos), en vivo."""

        async def stream() -> AsyncIterator[str]:
            iterator = runtime.events.subscribe().__aiter__()
            next_item: asyncio.Task[BusEvent] | None = None
            yield "event: ready\ndata: {}\n\n"
            try:
                while True:
                    next_item = next_item or asyncio.ensure_future(iterator.__anext__())
                    done, _ = await asyncio.wait({next_item}, timeout=SSE_KEEPALIVE_SECONDS)
                    if not done:
                        yield ": keepalive\n\n"
                        continue
                    try:
                        event = next_item.result()
                    except StopAsyncIteration:
                        return
                    next_item = None
                    yield f"event: {event.type}\ndata: {event.model_dump_json(exclude_none=True)}\n\n"
            finally:
                if next_item is not None and not next_item.done():
                    next_item.cancel()
                    with contextlib.suppress(asyncio.CancelledError, StopAsyncIteration):
                        await next_item
                await iterator.aclose()  # type: ignore[attr-defined]

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/tools")
    async def tools() -> list[ToolInfo]:
        out: list[ToolInfo] = []
        registry = runtime.tool_registry()
        for name in registry.names():
            definition = registry.get(name)
            if definition is None:
                continue
            spec = definition.spec()
            out.append(
                ToolInfo(
                    name=name,
                    description=spec.description,
                    risk=str(definition.risk),
                    category=definition.category,
                    input_schema=spec.input_schema,
                )
            )
        return out

    # ----------------------------------------------------------------- ajustes

    def settings_view() -> SettingsView:
        statuses = []
        for name in _secret_names(runtime):
            try:
                configured = runtime.secrets.get(name) is not None
            except SecretStoreError:
                configured = False
            statuses.append(SecretStatus(name=name, configured=configured))
        return SettingsView(settings=runtime.settings, secrets=statuses)

    @app.get("/api/settings")
    async def get_settings() -> SettingsView:
        return settings_view()

    @app.put("/api/settings")
    async def put_settings(settings: Settings) -> SettingsView:
        try:
            settings.permissions.rules()
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        await runtime.save_settings(settings)
        return settings_view()

    @app.put("/api/secrets/{name}", status_code=204)
    async def put_secret(name: str, body: SecretValue) -> Response:
        if name not in _secret_names(runtime):
            raise HTTPException(404, "Secreto desconocido")
        try:
            runtime.secrets.set(name, body.value)
        except SecretStoreError as exc:
            raise HTTPException(500, str(exc)) from exc
        runtime.forget_models()
        await runtime.mcp.secret_changed(name)
        return Response(status_code=204)

    @app.delete("/api/secrets/{name}", status_code=204)
    async def delete_secret(name: str) -> Response:
        runtime.secrets.delete(name)
        return Response(status_code=204)

    @app.get("/api/providers/{provider_id}/models")
    async def provider_models(provider_id: str, refresh: bool = False) -> list[ModelInfo]:
        try:
            runtime.settings.provider(provider_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        result = await runtime.provider_models(provider_id, refresh=refresh)
        if result.error:
            raise HTTPException(502, result.error)
        return result.models

    @app.get("/api/models")
    async def all_models(refresh: bool = False) -> list[ProviderModels]:
        """Modelos de todos los proveedores; el fallo de uno no tapa a los demas."""
        ids = [p.id for p in runtime.settings.providers]
        results = await asyncio.gather(*(runtime.provider_models(i, refresh=refresh) for i in ids))
        return [
            ProviderModels(provider=r.provider, label=r.label, models=r.models, error=r.error)
            for r in results
        ]

    # ---------------------------------------------------------- conversaciones

    @app.get("/api/conversations")
    async def list_conversations(
        include_archived: bool = False, project_id: str | None = None
    ) -> list[ConversationInfo]:
        items = await runtime.store.list_conversations(include_archived=include_archived)
        if project_id is not None:
            items = [c for c in items if c.settings.get("project_id") == (project_id or None)]
        for item in items:
            item.running = runtime.runs.active_run(item.id) is not None
        return items

    @app.post("/api/conversations", status_code=201)
    async def create_conversation(body: ConversationCreate) -> ConversationInfo:
        settings = body.model_dump(exclude={"title"}, exclude_none=True, mode="json")
        return await runtime.store.create_conversation(body.title, **settings)

    @app.get("/api/conversations/{conversation_id}")
    async def get_conversation(conversation_id: str) -> ConversationDetail:
        info = await require_conversation(conversation_id)
        # Antes que los mensajes: si termina mientras se cargan, los eventos cuentan el final.
        active = runtime.runs.active_run(conversation_id)
        messages = await runtime.store.load_messages(conversation_id)
        base = runtime.runs.get(active).base_count if active else None
        return ConversationDetail(
            conversation=info,
            messages=messages,
            active_run_id=active,
            active_run_base=(len(messages) if base is None else base) if active else None,
            message_times=await runtime.store.message_times(conversation_id),
        )

    @app.patch("/api/conversations/{conversation_id}")
    async def patch_conversation(conversation_id: str, body: ConversationPatch) -> ConversationInfo:
        await require_conversation(conversation_id)
        settings: dict[str, Any] = body.model_dump(
            exclude={"title", "archived"}, exclude_unset=True, mode="json"
        )
        info = await runtime.store.update_conversation(
            conversation_id, title=body.title, archived=body.archived, settings=settings or None
        )
        if info is None:
            raise HTTPException(404, "Conversacion no encontrada")
        if "mode" in settings:
            # Vale ya: si una respuesta esta pidiendo permisos, deja de pedirlos.
            await runtime.refresh_live_policies(conversation_id)
        return info

    @app.delete("/api/conversations/{conversation_id}", status_code=204)
    async def delete_conversation(conversation_id: str) -> Response:
        info = await require_conversation(conversation_id)
        if runtime.runs.active_run(conversation_id) and not info.settings.get("temporary"):
            raise HTTPException(409, "La conversacion tiene una ejecucion en curso")
        if not await runtime.delete_conversation(conversation_id):
            raise HTTPException(404, "Conversacion no encontrada")
        return Response(status_code=204)

    @app.post("/api/conversations/{conversation_id}/fork", status_code=201)
    async def fork_conversation(conversation_id: str, body: ConversationFork) -> ConversationInfo:
        """Continua en otra conversacion desde un punto de esta (que no cambia)."""
        info = await require_conversation(conversation_id)
        if info.settings.get("temporary"):
            raise HTTPException(409, "Un chat temporal no se puede ramificar")
        try:
            fork = await runtime.store.fork_conversation(conversation_id, turn=body.turn, text=body.text)
        except ForkError as exc:
            raise HTTPException(409, str(exc)) from exc
        if fork is None:
            raise HTTPException(404, "Conversacion no encontrada")
        return fork

    @app.post("/api/conversations/{conversation_id}/messages", status_code=202)
    async def send_message(conversation_id: str, body: SendMessage) -> SentMessage:
        info = await require_conversation(conversation_id)
        if info.title in ("Nueva conversación", "Nueva conversacion"):
            await runtime.store.update_conversation(
                conversation_id, title=body.text.strip().splitlines()[0][:60]
            )
        try:
            message = await runtime.user_message(body.text, body.attachment_ids)
        except AttachmentError as exc:
            raise HTTPException(422, str(exc)) from exc
        research = body.research or wants_research(body.text)
        run_id, queued_id = await runtime.runs.submit(
            conversation_id, message, voice=body.voice, research=research
        )
        return SentMessage(run_id=run_id, queued_id=queued_id)

    @app.post("/api/conversations/{conversation_id}/regenerate", status_code=202)
    async def regenerate(conversation_id: str) -> RunRef:
        """Descarta la ultima respuesta y vuelve a ejecutar el ultimo mensaje del usuario."""
        await require_conversation(conversation_id)
        if runtime.runs.active_run(conversation_id):
            raise HTTPException(409, "La conversación tiene una ejecución en curso")
        message = await runtime.store.pop_last_turn(conversation_id)
        if message is None:
            raise HTTPException(422, "No hay ningún mensaje que regenerar")
        try:
            run_id = await runtime.runs.start(conversation_id, message)
        except ConversationBusyError as exc:
            # Otra peticion se adelanto entre la comprobacion y el arranque: se repone el turno.
            await runtime.store.append_message(conversation_id, message)
            raise HTTPException(409, str(exc)) from exc
        return RunRef(run_id=run_id)

    @app.post("/api/conversations/{conversation_id}/edit", status_code=202)
    async def edit_last_message(conversation_id: str, body: EditMessage) -> RunRef:
        """Cambia el texto de tu ultimo mensaje y vuelve a ejecutarlo (conserva los adjuntos)."""
        await require_conversation(conversation_id)
        if runtime.runs.active_run(conversation_id):
            raise HTTPException(409, "La conversación tiene una ejecución en curso")
        message = await runtime.store.pop_last_turn(conversation_id)
        if message is None:
            raise HTTPException(422, "No hay ningún mensaje que editar")
        others = [block for block in message.content if block.type != "text"]
        edited = Message(role="user", content=[*others, TextBlock(text=body.text)])
        try:
            run_id = await runtime.runs.start(conversation_id, edited)
        except ConversationBusyError as exc:
            await runtime.store.append_message(conversation_id, message)
            raise HTTPException(409, str(exc)) from exc
        return RunRef(run_id=run_id)

    @app.get("/api/search")
    async def search(q: Annotated[str, Query(min_length=1, max_length=200)]) -> list[SearchHit]:
        """Busca en los titulos y en el texto de los mensajes de todas las conversaciones."""
        return await runtime.store.search(q)

    # --------------------------------------------------------------- ejecuciones

    def get_run(run_id: str):  # type: ignore[no-untyped-def]
        try:
            return runtime.runs.get(run_id)
        except UnknownRunError as exc:
            raise HTTPException(404, "Ejecucion no encontrada") from exc

    @app.get("/api/runs/{run_id}/events", response_class=StreamingResponse)
    async def run_events(
        run_id: str,
        after: Annotated[int, Query(ge=0)] = 0,
        last_event_id: Annotated[str | None, Header()] = None,
    ) -> StreamingResponse:
        get_run(run_id)
        start = after
        if last_event_id and last_event_id.isdigit():
            start = max(start, int(last_event_id))

        async def stream() -> AsyncIterator[str]:
            iterator = runtime.runs.subscribe(run_id, start).__aiter__()
            next_item: asyncio.Task[tuple[int, Event]] | None = None
            try:
                while True:
                    next_item = next_item or asyncio.ensure_future(iterator.__anext__())
                    done, _ = await asyncio.wait({next_item}, timeout=SSE_KEEPALIVE_SECONDS)
                    if not done:
                        yield ": keepalive\n\n"
                        continue
                    try:
                        seq, event = next_item.result()
                    except StopAsyncIteration:
                        return
                    next_item = None
                    payload = event.model_dump_json()
                    yield f"id: {seq}\nevent: {event.type}\ndata: {payload}\n\n"
            finally:
                # Cliente desconectado: hay que esperar a que la tarea pendiente
                # termine de cancelarse antes de cerrar el generador.
                if next_item is not None and not next_item.done():
                    next_item.cancel()
                    with contextlib.suppress(asyncio.CancelledError, StopAsyncIteration):
                        await next_item
                await iterator.aclose()  # type: ignore[attr-defined]

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/api/runs/{run_id}/cancel", status_code=204)
    async def cancel_run(run_id: str) -> Response:
        get_run(run_id)
        await runtime.runs.cancel(run_id)
        return Response(status_code=204)

    @app.delete("/api/runs/{run_id}/queue/{queued_id}", status_code=204)
    async def unqueue_message(run_id: str, queued_id: str) -> Response:
        """Quita un mensaje que aun espera a que Yarbis lo lea."""
        get_run(run_id)
        if not await runtime.runs.unqueue(run_id, queued_id):
            raise HTTPException(404, "Ese mensaje ya no esta en espera")
        return Response(status_code=204)

    @app.post("/api/runs/{run_id}/queue/now", status_code=202)
    async def send_queue_now(run_id: str) -> RunRef:
        """Detiene lo que hace y atiende ya los mensajes en espera."""
        get_run(run_id)
        started = await runtime.runs.send_queue_now(run_id)
        if started is None:
            raise HTTPException(404, "Ya no hay mensajes en espera")
        return RunRef(run_id=started)

    @app.post("/api/runs/{run_id}/permissions/{request_id}", status_code=204)
    async def decide_permission(run_id: str, request_id: str, body: PermissionDecision) -> Response:
        get_run(run_id)
        if not runtime.runs.resolve_permission(
            run_id, request_id, allowed=body.allowed, remember=body.remember
        ):
            raise HTTPException(404, "No hay una solicitud de permiso pendiente con ese id")
        return Response(status_code=204)

    # ------------------------------------------------------- cambios (checkpoints)

    async def run_workspace(run_id: str):  # type: ignore[no-untyped-def]
        try:
            state = runtime.runs.get(run_id)
        except UnknownRunError:
            return None
        info = await runtime.store.get_conversation(state.conversation_id)
        settings, _ = await runtime.conversation_context(info.settings if info else {})
        return runtime.workspace_path(settings)

    @app.get("/api/runs/{run_id}/changes")
    async def run_changes(run_id: str) -> list[FileChange]:
        try:
            return runtime.checkpoints.changes(run_id, relative_to=await run_workspace(run_id))
        except CheckpointError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/runs/{run_id}/revert")
    async def revert_run(run_id: str) -> list[str]:
        try:
            state = runtime.runs.get(run_id)
            if state.status == "running":
                raise HTTPException(409, "La ejecucion sigue en curso")
        except UnknownRunError:
            pass
        try:
            reverted = runtime.checkpoints.revert(run_id)
        except CheckpointError as exc:
            raise HTTPException(400, str(exc)) from exc
        await runtime.store.audit("run.reverted", {"run_id": run_id, "files": reverted})
        return reverted

    # ------------------------------------------------- proactivo y Telegram

    @app.get("/api/notifications")
    async def list_notifications(limit: Annotated[int, Query(ge=1, le=200)] = 50) -> list[NotificationInfo]:
        return await runtime.store.list_notifications(limit)

    @app.post("/api/notifications/read", status_code=204)
    async def read_notifications(body: NotificationsRead) -> Response:
        await runtime.store.mark_notifications_read(body.ids)
        return Response(status_code=204)

    @app.delete("/api/notifications", status_code=204)
    async def clear_notifications() -> Response:
        await runtime.store.clear_notifications()
        return Response(status_code=204)

    @app.post("/api/presence", status_code=204)
    async def presence(body: PresenceUpdate) -> Response:
        runtime.notifier.presence.update(body.client_id, body.conversation_id, body.visible)
        if body.visible and body.conversation_id:
            # Al abrir la conversacion, sus avisos ya estan vistos.
            await runtime.store.mark_notifications_read(conversation_id=body.conversation_id)
        return Response(status_code=204)

    @app.get("/api/proactive")
    async def proactive_status() -> list[ScheduledTaskStatus]:
        upcoming = runtime.scheduler.upcoming()
        last = await runtime.scheduler.last_runs()
        return [
            ScheduledTaskStatus(
                id=t.id,
                name=t.name,
                schedule=t.schedule,
                enabled=t.enabled,
                valid=valid_schedule(t.schedule),
                next_run=upcoming.get(t.id),
                last_run=last.get(t.id, {}).get("last_run"),
                conversation_id=last.get(t.id, {}).get("conversation_id"),
            )
            for t in runtime.settings.proactive.tasks
        ]

    @app.post("/api/proactive/{task_id}/run", status_code=202)
    async def run_task_now(task_id: str) -> RunRef:
        task = next((t for t in runtime.settings.proactive.tasks if t.id == task_id), None)
        if task is None:
            raise HTTPException(404, "Tarea no encontrada")
        run_id = await runtime.scheduler.run_task(task)
        if run_id is None:
            raise HTTPException(409, "No se pudo lanzar (en curso o presupuesto agotado)")
        return RunRef(run_id=run_id)

    # ------------------------------------------------------------ seguimientos

    async def _followup(followup_id: int) -> FollowupInfo:
        info = await runtime.store.get_followup(followup_id)
        if info is None:
            raise HTTPException(404, "Seguimiento no encontrado")
        return info

    @app.get("/api/followups")
    async def list_followups(conversation_id: str | None = None) -> list[FollowupInfo]:
        return await runtime.store.list_followups(conversation_id)

    @app.post("/api/conversations/{conversation_id}/followups", status_code=201)
    async def create_followup(conversation_id: str, body: FollowupCreate) -> FollowupInfo:
        info = await require_conversation(conversation_id)
        if info.settings.get("temporary"):
            raise HTTPException(409, "Un chat temporal no admite seguimientos")
        try:
            due_at = parse_when(body.due_at)
            until_at = parse_when(body.until_at) if body.until_at else None
            repeat = effective_repeat(body.repeat_minutes, body.until_done)
            validate(due_at, repeat_minutes=repeat, until_at=until_at)
        except FollowupError as exc:
            raise HTTPException(422, str(exc)) from exc
        return await runtime.store.add_followup(
            conversation_id,
            body.instruction.strip(),
            body.kind,
            due_at,
            repeat_minutes=repeat,
            until_at=until_at,
            until_done=body.until_done,
            created_by="user",
        )

    @app.patch("/api/followups/{followup_id}")
    async def patch_followup(followup_id: int, body: FollowupPatch) -> FollowupInfo:
        info = await _followup(followup_id)
        fields: dict[str, Any] = {}
        if body.instruction is not None:
            fields["instruction"] = body.instruction.strip()
        if body.kind is not None:
            fields["kind"] = body.kind
        until_done = info.until_done if body.until_done is None else body.until_done
        fields["until_done"] = until_done
        try:
            due_at = parse_when(body.due_at) if body.due_at else info.due_at
            until_at = (
                None if body.clear_until else parse_when(body.until_at) if body.until_at else info.until_at
            )
            repeat = info.repeat_minutes if body.repeat_minutes is None else (body.repeat_minutes or None)
            repeat = effective_repeat(repeat, until_done)
            validate(due_at, repeat_minutes=repeat, until_at=until_at)
        except FollowupError as exc:
            raise HTTPException(422, str(exc)) from exc
        fields |= {"due_at": due_at, "until_at": until_at, "repeat_minutes": repeat, "status": "active"}
        updated = await runtime.store.update_followup(followup_id, **fields)
        if updated is None:
            raise HTTPException(404, "Seguimiento no encontrado")
        return updated

    @app.delete("/api/followups/{followup_id}", status_code=204)
    async def cancel_followup(followup_id: int) -> Response:
        await _followup(followup_id)
        await runtime.store.update_followup(followup_id, status="cancelled")
        return Response(status_code=204)

    @app.post("/api/followups/{followup_id}/run", status_code=202)
    async def run_followup_now(followup_id: int) -> RunRef:
        info = await _followup(followup_id)
        if info.status != "active":
            raise HTTPException(409, "Ese seguimiento ya no esta activo")
        if runtime.runs.active_run(info.conversation_id) is not None:
            raise HTTPException(409, "Esa conversacion tiene una respuesta en curso")
        run_id = await runtime.scheduler.run_followup(info)
        if run_id is None:
            raise HTTPException(409, "No se pudo lanzar (presupuesto diario agotado)")
        return RunRef(run_id=run_id)

    # ---------------------------------------------------------- automatizaciones

    async def _automation(automation_id: str) -> AutomationInfo:
        rule = await runtime.store.get_automation(automation_id)
        if rule is None:
            raise HTTPException(404, "Automatización no encontrada")
        return rule

    def _hook_url() -> str:
        return f"http://127.0.0.1:{runtime.settings.automations.hook_port}/hooks"

    @app.get("/api/automations")
    async def list_automations() -> list[AutomationInfo]:
        return await runtime.store.list_automations()

    @app.get("/api/automations/status")
    async def automations_status() -> AutomationsStatus:
        engine = runtime.automations
        return AutomationsStatus(
            enabled=runtime.settings.automations.enabled,
            running=runtime.background,
            hook_url=_hook_url(),
            hook_listening=engine.hooks.port is not None,
            hook_error=engine.hooks.error,
            tools=[
                AutomationTool(name=name, server=server, tool=tool)
                for name, (server, tool) in sorted(engine.read_tools().items())
            ],
        )

    @app.post("/api/automations", status_code=201)
    async def create_automation(body: AutomationSpec) -> AutomationInfo:
        try:
            return await runtime.automations.create(body)
        except AutomationError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.put("/api/automations/{automation_id}")
    async def replace_automation(automation_id: str, body: AutomationSpec) -> AutomationInfo:
        """Cambiarla la deja propuesta: hay que volver a activarla."""
        try:
            runtime.automations.check(body)
        except AutomationError as exc:
            raise HTTPException(422, str(exc)) from exc
        rule = await runtime.store.replace_automation(automation_id, body)
        if rule is None:
            raise HTTPException(404, "Automatización no encontrada")
        return rule

    @app.delete("/api/automations/{automation_id}", status_code=204)
    async def delete_automation(automation_id: str) -> Response:
        await _automation(automation_id)
        await runtime.store.delete_automation(automation_id)
        runtime.automations.wake()
        return Response(status_code=204)

    @app.post("/api/automations/{automation_id}/activate")
    async def activate_automation(automation_id: str, body: AutomationActivate) -> AutomationInfo:
        await _automation(automation_id)
        try:
            rule = await runtime.automations.activate(automation_id, body.version)
        except AutomationError as exc:
            raise HTTPException(422, str(exc)) from exc
        if rule is None:
            raise HTTPException(409, "La regla cambió: revísala otra vez antes de activarla")
        return rule

    @app.post("/api/automations/{automation_id}/pause")
    async def pause_automation(automation_id: str) -> AutomationInfo:
        rule = await _automation(automation_id)
        if rule.status != "active":
            return rule
        return await runtime.automations.pause(rule) or rule

    @app.post("/api/automations/{automation_id}/test", status_code=202)
    async def test_automation(automation_id: str) -> Response:
        rule = await _automation(automation_id)
        if not runtime.background:
            raise HTTPException(409, "Otro Yarbis está atendiendo las automatizaciones en este equipo")
        try:
            await runtime.automations.test(rule)
        except (AutomationError, ToolError, OSError, httpx.HTTPError) as exc:
            raise HTTPException(422, str(exc) or "No pude hacer la consulta") from exc
        return Response(status_code=202)

    @app.post("/api/automations/{automation_id}/secret")
    async def renew_automation_secret(automation_id: str) -> AutomationSecret:
        rule = await _automation(automation_id)
        if rule.trigger.kind != "hook":
            raise HTTPException(409, "Esa automatización no usa webhook")
        secret = await runtime.automations.new_secret(rule)
        return AutomationSecret(url=f"{_hook_url()}/{rule.id}", secret=secret)

    @app.get("/api/automations/{automation_id}/events")
    async def automation_events(automation_id: str) -> list[AutomationEventInfo]:
        await _automation(automation_id)
        return await runtime.store.list_automation_events(automation_id)

    @app.get("/api/telegram")
    async def telegram_status() -> TelegramStatus:
        return TelegramStatus(
            enabled=runtime.settings.telegram.enabled,
            token_set=bool(runtime.optional_secret(TOKEN_SECRET)),
            running=runtime.telegram is not None,
            paired=runtime.settings.telegram.chat_id is not None,
        )

    @app.post("/api/telegram/pairing")
    async def telegram_pairing() -> PairingCode:
        if runtime.telegram is None:
            raise HTTPException(409, "Activa Telegram y guarda el token del bot primero")
        return PairingCode(code=runtime.telegram.new_pairing_code(), expires_in=PAIRING_SECONDS)

    @app.delete("/api/telegram/pairing", status_code=204)
    async def telegram_unpair() -> Response:
        settings = runtime.settings.model_copy(deep=True)
        settings.telegram.chat_id = None
        await runtime.save_settings(settings)
        return Response(status_code=204)

    # ----------------------------------------------------------------- movil

    @app.get("/api/remote")
    async def remote_status() -> RemoteStatus:
        remote = runtime.settings.remote
        url = None
        if remote.mode == "tailscale":
            base = runtime.remote_url
            active = bool(base)
        else:
            base = f"http://{remote.host}:{remote.port}" if remote.host else None
            active = runtime.remote_listening
        if remote.enabled and base and runtime.remote_token:
            # El token va en el fragmento (#): no viaja en la peticion ni queda en registros.
            url = f"{base}/#{urlencode({'token': runtime.remote_token})}"
        return RemoteStatus(
            enabled=remote.enabled,
            mode=remote.mode,
            host=remote.host,
            port=remote.port,
            https_port=remote.https_port,
            active=active,
            url=base if remote.enabled and active else None,
            error=runtime.remote_error if remote.enabled else None,
            ui_available=ui_dir is not None,
            pairing_url=url,
            addresses=local_addresses(),
        )

    @app.get("/api/service")
    async def service_info() -> ServiceStatus:
        """Servicio de usuario de la terminal: con la bandeja del escritorio ya no hace falta."""
        try:
            installed = await asyncio.to_thread(service_installed)
        except (OSError, subprocess.SubprocessError):
            installed = False
        return ServiceStatus(installed=installed)

    @app.delete("/api/service")
    async def service_remove() -> ServiceStatus:
        try:
            await asyncio.to_thread(uninstall_service)
        except (OSError, subprocess.SubprocessError) as exc:
            raise HTTPException(500, f"No pude quitar el servicio: {exc}") from exc
        return await service_info()

    @app.post("/api/remote/retry")
    async def remote_retry() -> RemoteStatus:
        """Reintenta publicar por Tailscale (p. ej. tras activar HTTPS en la tailnet)."""
        await runtime.apply_remote()
        return await remote_status()

    @app.post("/api/remote/token")
    async def remote_new_token() -> RemoteStatus:
        """Crea (o renueva, revocando los moviles emparejados) el token de dispositivo."""
        runtime.set_remote_token(new_token())
        return await remote_status()

    pairing = DevicePairing()

    @app.post("/api/remote/pairing")
    async def remote_pairing_code() -> PairingCode:
        """Codigo de 6 digitos para emparejar dentro de la app instalada (iPhone)."""
        if not runtime.settings.remote.enabled:
            raise HTTPException(409, "Activa primero el acceso desde el movil")
        if not runtime.remote_token:
            runtime.set_remote_token(new_token())
        return PairingCode(code=pairing.new_code(), expires_in=CODE_SECONDS)

    @app.post("/api/remote/pair")
    async def remote_pair(body: DevicePairRequest) -> DevicePairResult:
        """Publico (aun no hay token): canjea el codigo por el token del dispositivo."""
        token = runtime.remote_token
        if not runtime.settings.remote.enabled or not token or not pairing.redeem(body.code):
            await asyncio.sleep(1)  # frena a quien pruebe codigos
            raise HTTPException(403, "Codigo incorrecto o caducado. Pide uno nuevo en Yarbis (escritorio).")
        await runtime.store.audit("remote.paired", {"via": "code"})
        return DevicePairResult(token=token)

    # ------------------------------------------------- avisos push (PWA)

    @app.get("/api/push")
    async def push_info() -> PushInfo:
        return PushInfo(public_key=runtime.push.vapid().public_key)

    @app.post("/api/push/subscriptions", status_code=204)
    async def push_subscribe(body: PushSubscription) -> Response:
        try:
            runtime.push.subscribe(body.endpoint, body.keys.p256dh, body.keys.auth)
        except (PushError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc
        return Response(status_code=204)

    @app.post("/api/push/unsubscribe", status_code=204)
    async def push_unsubscribe(body: PushEndpoint) -> Response:
        runtime.push.unsubscribe(body.endpoint)
        return Response(status_code=204)

    @app.post("/api/push/test", status_code=204)
    async def push_test(body: PushEndpoint) -> Response:
        """Aviso de prueba a este dispositivo."""
        sub = next((s for s in runtime.push.subscriptions() if s.get("endpoint") == body.endpoint), None)
        if sub is None:
            raise HTTPException(404, "Este dispositivo no tiene los avisos activados")
        message = {
            "title": "Yarbis",
            "body": "Los avisos funcionan en este dispositivo.",
            "tag": "yarbis-test",
        }
        try:
            await runtime.push.send(sub, message)
        except (PushError, httpx.HTTPError) as exc:
            raise HTTPException(502, f"No pude enviar el aviso: {exc}") from exc
        return Response(status_code=204)

    @app.delete("/api/remote/token", status_code=204)
    async def remote_revoke() -> Response:
        runtime.set_remote_token(None)
        return Response(status_code=204)

    # ------------------------------------------------------- importar 0.x

    @app.post("/api/import-legacy")
    async def import_legacy_api(body: LegacyImportRequest) -> ImportReport:
        """Importa el state.json de Yarbis 0.x (acepta la carpeta de la instalacion)."""

        def locate() -> Path | None:
            path = Path(body.path).expanduser()
            path = path / "state.json" if path.is_dir() else path
            return path if path.is_file() else None

        path = await asyncio.to_thread(locate)
        if path is None:
            raise HTTPException(404, f"No encuentro state.json en {body.path}")
        return await import_legacy(runtime, path, force=body.force)

    # ---------------------------------------------------------------- memoria

    @app.get("/api/memories")
    async def list_memories(
        q: str = "", limit: Annotated[int, Query(ge=1, le=500)] = 100
    ) -> list[MemoryEntry]:
        return await runtime.memory.search(q, limit)

    @app.post("/api/memories", status_code=201)
    async def add_memory(body: MemoryCreate) -> MemoryEntry:
        return await runtime.memory.save(body.content, body.tags, source="user")

    @app.delete("/api/memories/{memory_id}", status_code=204)
    async def delete_memory(memory_id: int) -> Response:
        if not await runtime.store.delete_memory(memory_id):
            raise HTTPException(404, "Recuerdo no encontrado")
        return Response(status_code=204)

    # -------------------------------------------------------------- artefactos

    @app.get("/api/conversations/{conversation_id}/artifacts")
    async def list_artifacts(conversation_id: str) -> list[ArtifactInfo]:
        await require_conversation(conversation_id)
        return await runtime.store.list_artifacts(conversation_id)

    @app.get("/api/artifacts/{artifact_id}")
    async def get_artifact(artifact_id: str, version: int | None = None) -> ArtifactDetail:
        found = await runtime.store.get_artifact(artifact_id, version)
        if found is None:
            raise HTTPException(404, "Artefacto no encontrado")
        if not found.ai_allowed and await runtime.full_mode(found.conversation_id):
            found.ai_allowed = True  # «Todo permitido»: vale mientras dure el modo, no se guarda
        return found

    @app.get("/api/artifacts")
    async def gallery(q: str = "") -> list[ArtifactInfo]:
        return await runtime.store.all_artifacts(q)

    @app.patch("/api/artifacts/{artifact_id}")
    async def patch_artifact(artifact_id: str, body: ArtifactPatch) -> ArtifactDetail:
        if not await runtime.store.update_artifact(
            artifact_id, title=body.title, pinned=body.pinned, ai_allowed=body.ai_allowed
        ):
            raise HTTPException(404, "Artefacto no encontrado")
        return await get_artifact(artifact_id)

    @app.delete("/api/artifacts/{artifact_id}", status_code=204)
    async def delete_artifact(artifact_id: str) -> Response:
        if not await runtime.store.delete_artifact(artifact_id):
            raise HTTPException(404, "Artefacto no encontrado")
        return Response(status_code=204)

    def share_url(token: str) -> str | None:
        base = runtime.remote_url
        return f"{base.rstrip('/')}/?share={token}" if base else None

    @app.get("/api/artifacts/{artifact_id}/share")
    async def artifact_share(artifact_id: str) -> ArtifactShare:
        found = await get_artifact(artifact_id)
        if not found.shared:
            return ArtifactShare(shared=False)
        token = await runtime.store.set_artifact_share(artifact_id, True)
        return ArtifactShare(shared=True, token=token, url=share_url(token or ""))

    @app.post("/api/artifacts/{artifact_id}/share")
    async def share_artifact(artifact_id: str) -> ArtifactShare:
        token = await runtime.store.set_artifact_share(artifact_id, True)
        if token is None:
            raise HTTPException(404, "Artefacto no encontrado")
        return ArtifactShare(shared=True, token=token, url=share_url(token))

    @app.delete("/api/artifacts/{artifact_id}/share", status_code=204)
    async def unshare_artifact(artifact_id: str) -> Response:
        if await runtime.store.set_artifact_share(artifact_id, False) is None:
            raise HTTPException(404, "Artefacto no encontrado")
        return Response(status_code=204)

    # Publico (fuera de /api): solo lectura y solo con el token del enlace.
    @app.get("/share/{token}.json")
    async def shared_artifact(token: str) -> ArtifactDetail:
        found = await runtime.store.artifact_by_share(token)
        if found is None:
            raise HTTPException(404, "Enlace no valido o revocado")
        return found.model_copy(update={"conversation_id": "", "ai_allowed": False})

    @app.get("/api/artifacts/{artifact_id}/export")
    async def export_artifact(artifact_id: str, format: Literal["docx", "xlsx"]) -> Response:
        found = await get_artifact(artifact_id)
        try:
            if format == "docx":
                data = await asyncio.to_thread(export.markdown_to_docx, found.content, found.title)
                media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            else:
                data = await asyncio.to_thread(
                    export.artifact_to_xlsx, found.kind, found.content, found.title
                )
                media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        except export.ExportError as exc:
            raise HTTPException(422, str(exc)) from exc
        name = re.sub(r'[\\/:*?"<>|]+', "_", found.title).strip() or "artefacto"
        return Response(
            data,
            media_type=media,
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}.{format}"},
        )

    # ------------------------------------------------- datos e IA de las apps

    @app.get("/api/artifacts/{artifact_id}/data")
    async def artifact_data_keys(artifact_id: str) -> list[str]:
        await get_artifact(artifact_id)
        return await runtime.store.artifact_data_keys(artifact_id)

    @app.get("/api/artifacts/{artifact_id}/data/{key}")
    async def get_artifact_data(artifact_id: str, key: str) -> ArtifactData:
        raw = await runtime.store.get_artifact_data(artifact_id, key)
        return ArtifactData(value=None if raw is None else json.loads(raw))

    @app.put("/api/artifacts/{artifact_id}/data/{key}", status_code=204)
    async def put_artifact_data(artifact_id: str, key: str, body: ArtifactData) -> Response:
        if not key or len(key) > 200:
            raise HTTPException(422, "Clave no valida")
        try:
            await runtime.store.put_artifact_data(
                artifact_id, key, json.dumps(body.value, ensure_ascii=False)
            )
        except KeyError as exc:
            raise HTTPException(404, "Artefacto no encontrado") from exc
        except ArtifactDataError as exc:
            raise HTTPException(413, str(exc)) from exc
        return Response(status_code=204)

    @app.delete("/api/artifacts/{artifact_id}/data/{key}", status_code=204)
    async def delete_artifact_data(artifact_id: str, key: str) -> Response:
        await runtime.store.delete_artifact_data(artifact_id, key)
        return Response(status_code=204)

    @app.post("/api/artifacts/{artifact_id}/ask")
    async def artifact_ask(artifact_id: str, body: ArtifactAsk) -> ArtifactAnswer:
        found = await get_artifact(artifact_id)
        if not found.ai_allowed:
            raise HTTPException(403, "Esta app aun no tiene permiso para usar la IA")
        try:
            text = await runtime.complete(body.prompt, body.system or "")
        except Exception as exc:
            raise HTTPException(502, friendly_error(runtime.settings.provider(None), exc)) from exc
        return ArtifactAnswer(text=text)

    # -------------------------------------------------------------------- voz

    @app.get("/api/voice/status")
    async def voice_status() -> VoiceStatus:
        return runtime.voice.status()

    @app.post("/api/voice/prepare")
    async def voice_prepare() -> VoiceStatus:
        return runtime.voice.prepare()

    @app.post("/api/voice/transcribe")
    async def voice_transcribe(
        file: UploadFile,
        prompt: Annotated[str, Form(max_length=2000)] = "",
        check_speaker: Annotated[bool, Form()] = False,
    ) -> Transcription:
        audio = await file.read(MAX_VOICE_BYTES + 1)
        if len(audio) > MAX_VOICE_BYTES:
            raise HTTPException(413, "El audio es demasiado largo")
        # Modo voz: si no eres tu (la tele, otra persona), ni se transcribe.
        if check_speaker and await runtime.voice.other_voice(audio):
            return Transcription(text="", other_voice=True)
        try:
            text = await runtime.voice.transcribe(audio, file.filename or "voz.wav", context=prompt)
        except VoiceError as exc:
            raise HTTPException(422, str(exc)) from exc
        return Transcription(text=text)

    @app.post("/api/voice/wake")
    async def voice_wake(file: UploadFile) -> WakeResult:
        """¿Empieza la frase por el nombre del asistente? (escucha manos libres)."""
        audio = await file.read(MAX_VOICE_BYTES + 1)
        if len(audio) > MAX_VOICE_BYTES:
            raise HTTPException(413, "El audio es demasiado largo")
        try:
            return await runtime.voice.wake(audio)
        except WakeUnavailableError as exc:
            raise HTTPException(409, str(exc)) from exc
        except VoiceError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/voice/enroll")
    async def voice_enroll(file: UploadFile) -> VoiceStatus:
        """Una frase tuya mas para reconocer tu voz."""
        audio = await file.read(MAX_VOICE_BYTES + 1)
        if len(audio) > MAX_VOICE_BYTES:
            raise HTTPException(413, "El audio es demasiado largo")
        try:
            return await runtime.voice.enroll(audio)
        except VoiceError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.delete("/api/voice/enroll")
    async def voice_forget() -> VoiceStatus:
        return runtime.voice.forget_voice()

    @app.post("/api/voice/speak")
    async def voice_speak(body: SpeakRequest) -> Response:
        try:
            media, audio = await runtime.voice.speak(body.text)
        except VoiceError as exc:
            raise HTTPException(422, str(exc)) from exc
        return Response(audio, media_type=media, headers={"Cache-Control": "no-store"})

    # ---------------------------------------------------- adjuntos y proyectos

    @app.post("/api/attachments", status_code=201)
    async def upload_attachment(file: UploadFile, conversation_id: str | None = None) -> AttachmentInfo:
        # Por bloques a un temporal del almacen: un fichero de 2 GB no pasa entero por la RAM.
        tmp = runtime.blobs.temp_path()
        try:
            size = 0
            with tmp.open("wb") as handle:
                while block := await file.read(UPLOAD_BLOCK):
                    size += len(block)
                    if size > MAX_UPLOAD_BYTES:
                        limit = MAX_UPLOAD_BYTES // (1024 * 1024 * 1024)
                        raise HTTPException(413, f"El fichero supera {limit} GB")
                    await asyncio.to_thread(handle.write, block)
            info = await runtime.ingest_file(tmp, file.filename or "adjunto", file.content_type)
            if conversation_id:
                await runtime.uploaded_to(info, conversation_id)
            return info
        except AttachmentError as exc:
            raise HTTPException(422, str(exc)) from exc
        finally:
            tmp.unlink(missing_ok=True)

    @app.get("/api/images/comfyui/checkpoints")
    async def comfyui_checkpoints(url: str | None = None) -> list[str]:
        """Checkpoints de ComfyUI (la URL de Ajustes o la que se esta escribiendo)."""
        from yarbis.images import ImageError, comfy_checkpoints

        try:
            return await comfy_checkpoints(url or runtime.settings.images.comfyui_url)
        except (httpx.HTTPError, ImageError, KeyError, ValueError) as exc:
            raise HTTPException(502, f"No pude hablar con ComfyUI: {exc}") from exc

    @app.post("/api/screen/capture", status_code=201)
    async def capture_screen(conversation_id: str | None = None) -> AttachmentInfo:
        """Captura la pantalla del equipo del motor y la guarda como adjunto ("Compartir pantalla")."""
        from yarbis.computer import ComputerError

        try:
            screen = await runtime.computer.screenshot()
        except ComputerError as exc:
            raise HTTPException(503, str(exc)) from exc
        stamp = time.strftime("%H%M%S")
        info = await runtime.ingest(screen.png, f"pantalla-{stamp}.png", "image/png")
        if conversation_id:
            try:
                await runtime.uploaded_to(info, conversation_id)
            except AttachmentError as exc:
                raise HTTPException(422, str(exc)) from exc
        return info

    @app.get("/api/attachments/{attachment_id}")
    async def attachment_info(attachment_id: str) -> AttachmentInfo:
        info = await runtime.store.get_attachment(attachment_id)
        if info is None:
            raise HTTPException(404, "Adjunto no encontrado")
        return info

    @app.get("/api/attachments/{attachment_id}/content")
    async def attachment_content(attachment_id: str) -> Response:
        info = await attachment_info(attachment_id)
        # Desde disco (puede pesar GB). Nunca se sirve como HTML ejecutable en el origen de la API.
        return FileResponse(
            runtime.blobs.path(info.sha256),
            media_type=info.media_type if info.media_type in IMAGE_TYPES else "application/octet-stream",
            headers={"Content-Disposition": "attachment", "X-Content-Type-Options": "nosniff"},
        )

    async def require_project(project_id: str) -> ProjectInfo:
        project = await runtime.store.get_project(project_id)
        if project is None:
            raise HTTPException(404, "Proyecto no encontrado")
        return project

    @app.get("/api/projects")
    async def list_projects() -> list[ProjectInfo]:
        return await runtime.store.list_projects()

    @app.post("/api/projects", status_code=201)
    async def create_project(body: ProjectCreate) -> ProjectInfo:
        return await runtime.store.create_project(
            body.name, body.instructions, body.workspace or None, color=body.color, emoji=body.emoji
        )

    @app.get("/api/projects/{project_id}")
    async def get_project(project_id: str) -> ProjectInfo:
        return await require_project(project_id)

    @app.patch("/api/projects/{project_id}")
    async def patch_project(project_id: str, body: ProjectPatch) -> ProjectInfo:
        await require_project(project_id)
        project = await runtime.store.update_project(project_id, **body.model_dump(exclude_unset=True))
        if project is None:
            raise HTTPException(404, "Proyecto no encontrado")
        return project

    @app.delete("/api/projects/{project_id}", status_code=204)
    async def delete_project(project_id: str) -> Response:
        if not await runtime.store.delete_project(project_id):
            raise HTTPException(404, "Proyecto no encontrado")
        return Response(status_code=204)

    @app.post("/api/projects/{project_id}/files")
    async def add_project_file(project_id: str, body: ProjectFileAdd) -> ProjectInfo:
        await require_project(project_id)
        try:
            return await runtime.add_project_file(project_id, body.attachment_id)
        except AttachmentError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.delete("/api/projects/{project_id}/files/{attachment_id}")
    async def remove_project_file(project_id: str, attachment_id: str) -> ProjectInfo:
        await require_project(project_id)
        await runtime.store.remove_project_file(project_id, attachment_id)
        return await require_project(project_id)

    # ------------------------------------------------------- MCP, skills y plugins

    @app.get("/api/mcp")
    async def mcp_status() -> list[McpServerStatus]:
        return runtime.mcp.status()

    @app.get("/api/mcp/catalog")
    async def mcp_catalog() -> list[CatalogEntry]:
        return load_catalog()

    @app.post("/api/mcp/{name}/reconnect", status_code=204)
    async def mcp_reconnect(name: str) -> Response:
        try:
            await runtime.mcp.reconnect(name)
        except KeyError as exc:
            raise HTTPException(404, "Servidor MCP no activo") from exc
        return Response(status_code=204)

    @app.post("/api/mcp/{name}/logout", status_code=204)
    async def mcp_logout(name: str) -> Response:
        await runtime.mcp.logout(name)
        await runtime.store.audit("mcp.logout", {"name": name})
        return Response(status_code=204)

    @app.get("/api/skills")
    async def skills() -> list[SkillInfo]:
        disabled = set(runtime.settings.disabled_skills)
        found = runtime.skills(runtime.workspace_path(), include_disabled=True)
        return [
            SkillInfo(name=s.name, description=s.description, source=s.source, enabled=s.name not in disabled)
            for s in sorted(found.values(), key=lambda s: s.name)
        ]

    @app.get("/api/plugins")
    async def plugins() -> list[PluginInfo]:
        return runtime.plugins.info(runtime.settings.disabled_plugins)

    @app.post("/api/plugins")
    async def install_plugin(body: PluginInstall) -> list[PluginInfo]:
        try:
            manifest = await asyncio.to_thread(runtime.plugins.install, body.source, replace=body.replace)
        except PluginError as exc:
            raise HTTPException(422, str(exc)) from exc
        await runtime.store.audit("plugin.installed", {"name": manifest.name, "source": body.source})
        await runtime.apply_extensions()
        return runtime.plugins.info(runtime.settings.disabled_plugins)

    @app.delete("/api/plugins/{name}", status_code=204)
    async def remove_plugin(name: str) -> Response:
        try:
            runtime.plugins.remove(name)
        except PluginError as exc:
            raise HTTPException(404, str(exc)) from exc
        await runtime.store.audit("plugin.removed", {"name": name})
        await runtime.apply_extensions()
        return Response(status_code=204)

    # ------------------------------------------------------------------ forja

    @app.get("/api/forge")
    async def forge_list() -> list[ForgedVersion]:
        return runtime.forge.list()

    @app.get("/api/forge/sandbox")
    async def forge_sandbox() -> dict[str, Any]:
        return describe_backend()

    async def forge_transition(name: str, version: int, status: str) -> ForgedVersion:
        try:
            entry = runtime.forge.set_status(name, version, status)  # type: ignore[arg-type]
        except ForgeError as exc:
            raise HTTPException(409, str(exc)) from exc
        await runtime.store.audit(f"forge.{status}", {"name": name, "version": version})
        return entry

    @app.post("/api/forge/{name}/{version}/approve")
    async def forge_approve(name: str, version: int) -> ForgedVersion:
        return await forge_transition(name, version, "approved")

    @app.post("/api/forge/{name}/{version}/revoke")
    async def forge_revoke(name: str, version: int) -> ForgedVersion:
        return await forge_transition(name, version, "revoked")

    # Tipos para la UI: el esquema de eventos SSE no aparece en OpenAPI por si solo.
    @app.get("/api/_schema/event", include_in_schema=True, response_model=Event)
    async def _event_schema() -> None:  # pragma: no cover - solo para el esquema
        raise HTTPException(404)

    # ------------------------------------------------------------ icono de la app

    def icon_status() -> AppIconStatus:
        version = app_icon.icon_version(runtime.home)
        return AppIconStatus(custom=version is not None, version=version)

    @app.get("/api/appearance/icon")
    async def get_app_icon() -> AppIconStatus:
        return icon_status()

    @app.put("/api/appearance/icon")
    async def put_app_icon(file: UploadFile) -> AppIconStatus:
        """PNG cuadrado ya dibujado por la interfaz (orbe con tu acento, avatar o imagen propia)."""
        data = await file.read(app_icon.MAX_BYTES + 1)
        try:
            await asyncio.to_thread(app_icon.save_icon, runtime.home, data)
        except app_icon.IconError as exc:
            raise HTTPException(422, str(exc)) from exc
        runtime.events.publish("settings.updated")
        return icon_status()

    @app.delete("/api/appearance/icon")
    async def delete_app_icon() -> AppIconStatus:
        await asyncio.to_thread(app_icon.remove_icon, runtime.home)
        runtime.events.publish("settings.updated")
        return icon_status()

    # Publicos como el resto de la interfaz: el navegador los pide sin token.
    @app.get("/manifest.json", include_in_schema=False)
    async def web_manifest() -> JSONResponse:
        look = runtime.settings.appearance
        body = app_icon.manifest(
            name=look.assistant_name,
            accent=look.accent or app_icon.PRESET_ACCENTS.get(look.preset, "#22a3c4"),
            background="#0c171c" if look.theme == "dark" else "#f2f7f9",
            version=app_icon.icon_version(runtime.home),
        )
        return JSONResponse(
            body, media_type="application/manifest+json", headers={"Cache-Control": "no-cache"}
        )

    @app.get("/app-icon-{size}.png", include_in_schema=False)
    async def app_icon_png(size: int) -> FileResponse:
        path = app_icon.icon_path(runtime.home, size)
        if size not in app_icon.SIZES or not path.exists():
            raise HTTPException(404)
        return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-cache"})

    # 2.9.1 guardaba un diagnostico del movil; ya no se usa.
    with contextlib.suppress(OSError):
        (runtime.home / "client-diagnostics.jsonl").unlink(missing_ok=True)

    if ui_dir is not None:
        app.mount("/", UiFiles(directory=ui_dir, html=True), name="ui")

    return app


class UiFiles(StaticFiles):
    """Interfaz web del movil. La pagina, el service worker y el manifiesto se revalidan
    siempre: si Safari los guardara (sin Cache-Control lo hace a ojo), seguiria cargando
    la version anterior de la app aunque el escritorio ya se haya actualizado. Los
    archivos de assets/ llevan un hash en el nombre y si pueden guardarse para siempre."""

    async def get_response(self, path: str, scope: Any) -> Response:
        response = await super().get_response(path, scope)
        if path.replace("\\", "/").startswith("assets/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            response.headers["Cache-Control"] = "no-cache"
        return response


def openapi_json(app: FastAPI) -> str:
    return json.dumps(app.openapi(), indent=2, ensure_ascii=False)
