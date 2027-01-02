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
    # No sale en la lista, no usa la memoria y se borra al cerrarla.
    temporary: bool | None = None


class ConversationFork(BaseModel):
    """Hasta el final de que turno se copia (tus mensajes, desde 1). Sin nada: entera."""

    turn: int | None = Field(default=None, ge=1)
    text: str | None = Field(default=None, description="Texto de ese mensaje, para comprobarlo")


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
    # Con una ejecucion en curso: cuantos mensajes son anteriores a sus eventos.
    active_run_base: int | None = None
    # Hora de cada mensaje (mismo orden que messages); vacio en motores antiguos.
    message_times: list[datetime] = Field(default_factory=list[datetime])


class EditMessage(BaseModel):
    """Texto nuevo para tu ultimo mensaje (se descarta la respuesta y se vuelve a ejecutar)."""

    text: str = Field(min_length=1)


class SendMessage(BaseModel):
    text: str = Field(min_length=1)
    attachment_ids: list[str] = Field(default_factory=list[str], max_length=20)
    voice: bool = Field(default=False, description="Llega por voz: respuesta pensada para escucharla")
    research: bool = Field(default=False, description="Investigacion a fondo (Deep Research)")


class RunRef(BaseModel):
    run_id: str


class SentMessage(RunRef):
    # Yarbis estaba trabajando: el mensaje espera en la cola de esa ejecucion.
    queued_id: str | None = None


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


class FollowupCreate(BaseModel):
    """Seguimiento creado desde la app (fechas ISO 8601; sin zona = hora local del motor)."""

    instruction: str = Field(default="Da seguimiento a lo que hablamos.", min_length=3, max_length=1000)
    kind: Literal["remind", "check", "continue"] = "remind"
    due_at: datetime
    repeat_minutes: int | None = Field(default=None, ge=1)
    until_at: datetime | None = None
    until_done: bool = False


class FollowupPatch(BaseModel):
    instruction: str | None = Field(default=None, min_length=3, max_length=1000)
    kind: Literal["remind", "check", "continue"] | None = None
    due_at: datetime | None = None
    repeat_minutes: int | None = Field(default=None, ge=0, description="0 = no repetir")
    until_at: datetime | None = None
    clear_until: bool = False
    until_done: bool | None = None


class AutomationActivate(BaseModel):
    version: int = Field(ge=1, description="La que el usuario tiene delante: si cambio, no se activa")


class AutomationTool(BaseModel):
    name: str
    server: str
    tool: str


class AutomationsStatus(BaseModel):
    enabled: bool
    running: bool = Field(description="Este motor es el que atiende las automatizaciones")
    hook_url: str = Field(description="Base de los webhooks: se le anade el id de la regla")
    hook_listening: bool
    hook_error: str | None = None
    tools: list[AutomationTool] = Field(description="Herramientas MCP de solo lectura conectadas")


class AutomationSecret(BaseModel):
    """Solo se ve al crearlo: Yarbis guarda su huella, no el secreto."""

    url: str
    secret: str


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


class ArtifactPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    pinned: bool | None = None
    ai_allowed: bool | None = None


class ArtifactShare(BaseModel):
    shared: bool
    token: str | None = None
    # Enlace completo si el acceso movil/remoto esta activo (si no, no se puede abrir fuera).
    url: str | None = None


class ArtifactData(BaseModel):
    value: Any = None


class ArtifactAsk(BaseModel):
    prompt: str = Field(min_length=1, max_length=50_000)
    system: str | None = Field(default=None, max_length=10_000)


class ArtifactAnswer(BaseModel):
    text: str


class Transcription(BaseModel):
    text: str
    # Modo voz con «Solo hacerme caso a mi»: hablo otra persona y no se transcribio.
    other_voice: bool = False


class SpeakRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
