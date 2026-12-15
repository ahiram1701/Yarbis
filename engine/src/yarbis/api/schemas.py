"""Modelos de peticion/respuesta de la API (de aqui salen los tipos TS de la UI)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from yarbis.config import Settings
from yarbis.core.messages import Message
from yarbis.permissions import Mode
from yarbis.providers.factory import ModelInfo
from yarbis.storage import ConversationInfo


class Health(BaseModel):
    status: str = "ok"
    version: str
    idle: bool


class ConversationCreate(BaseModel):
    title: str = "Nueva conversación"
    provider: str | None = None
    model: str | None = None
    mode: Mode | None = None
    workspace: str | None = None
    project_id: str | None = None


class ConversationPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    archived: bool | None = None
    provider: str | None = None
    model: str | None = None
    mode: Mode | None = None
    workspace: str | None = None
    project_id: str | None = None
    pinned: bool | None = None

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = " ".join(value.split())
        if not value:
            raise ValueError("El titulo no puede estar vacio")
        return value


class ConversationDetail(BaseModel):
    conversation: ConversationInfo
    messages: list[Message]
    active_run_id: str | None = None


class SendMessage(BaseModel):
    text: str = Field(min_length=1)
    attachment_ids: list[str] = Field(default_factory=list[str], max_length=20)


class RunRef(BaseModel):
    run_id: str


class PermissionDecision(BaseModel):
    allowed: bool
    remember: bool = False


class SecretValue(BaseModel):
    value: str = Field(min_length=1)


class SecretStatus(BaseModel):
    name: str
    configured: bool


class ProviderModels(BaseModel):
    provider: str
    label: str
    models: list[ModelInfo]
    error: str | None = None


class SettingsView(BaseModel):
    settings: Settings
    secrets: list[SecretStatus]


class ToolInfo(BaseModel):
    name: str
    description: str
    risk: str
    category: str
    input_schema: dict[str, Any]


class MemoryCreate(BaseModel):
    content: str = Field(min_length=1)
    tags: list[str] = []


class SkillInfo(BaseModel):
    name: str
    description: str
    source: str
    enabled: bool


class PluginInstall(BaseModel):
    source: str = Field(min_length=1, description="Carpeta local o URL https de git")
    replace: bool = False


class ScheduledTaskStatus(BaseModel):
    id: str
    name: str
    schedule: str
    enabled: bool
    valid: bool
    next_run: datetime | None = None
    last_run: str | None = None
    conversation_id: str | None = None


class TelegramStatus(BaseModel):
    enabled: bool
    token_set: bool
    running: bool
    paired: bool


class LegacyImportRequest(BaseModel):
    path: str
    force: bool = False


class PushInfo(BaseModel):
    public_key: str = Field(description="applicationServerKey (VAPID) para PushManager.subscribe")


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=10, max_length=100)


class PushSubscription(BaseModel):
    endpoint: str = Field(min_length=10, max_length=1000)
    keys: PushKeys


class PushEndpoint(BaseModel):
    endpoint: str = Field(min_length=10, max_length=1000)


class RemoteStatus(BaseModel):
    enabled: bool
    mode: Literal["tailscale", "ip"] = "ip"
    host: str
    port: int
    https_port: int = 8444
    active: bool
    url: str | None = None
    error: str | None = None
    ui_available: bool
    pairing_url: str | None
    addresses: list[str]


class ServiceStatus(BaseModel):
    installed: bool


class AppIconStatus(BaseModel):
    custom: bool
    version: int | None = None


class PairingCode(BaseModel):
    code: str
    expires_in: int


class DevicePairRequest(BaseModel):
    code: str = Field(min_length=6, max_length=12)


class DevicePairResult(BaseModel):
    token: str


class NotificationsRead(BaseModel):
    ids: list[int] | None = None


class PresenceUpdate(BaseModel):
    """Latido de una ventana de la app: que conversacion tiene delante el usuario."""

    client_id: str = Field(min_length=8, max_length=64)
    conversation_id: str | None = None
    visible: bool = True


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    instructions: str = ""
    workspace: str | None = None
    color: str = Field(default="", pattern=r"^(#[0-9a-fA-F]{6})?$", description="Color (#rrggbb) o vacio")
    emoji: str = Field(default="", max_length=16, description="Emoji del proyecto o vacio")


class ProjectPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    instructions: str | None = None
    workspace: str | None = None
    color: str | None = Field(default=None, pattern=r"^(#[0-9a-fA-F]{6})?$")
    emoji: str | None = Field(default=None, max_length=16)


class ProjectFileAdd(BaseModel):
    attachment_id: str


class ClientDiagnostic(BaseModel):
    """Medidas de la interfaz que envia un dispositivo (p. ej. el iPhone) para depurar
    fallos de dibujo que solo ocurren alli. Se guardan en local, en el propio equipo."""

    kind: str = Field(min_length=1, max_length=40, pattern=r"^[a-z0-9_.-]+$")
    data: dict[str, Any] = Field(default_factory=dict[str, Any])
