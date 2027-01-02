"""Ajustes del usuario (se guardan en la tabla `settings`, clave `settings`)."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Literal

import platformdirs
from pydantic import BaseModel, Field, model_validator

from yarbis.permissions import Mode, Rule
from yarbis.providers.openai_compat import OLLAMA_CLOUD_URL, OLLAMA_LOCAL_URL

ProviderKind = Literal["openai_compat", "puter", "fake"]


class ProviderSettings(BaseModel):
    id: str
    kind: ProviderKind
    label: str = ""
    base_url: str = ""
    secret_name: str | None = Field(default=None, description="Nombre del secreto en keyring")
    default_model: str = ""
    context_tokens: int = Field(
        default=0, ge=0, le=10_000_000, description="Ventana de contexto de sus modelos; 0 = automatica"
    )


def default_providers() -> list[ProviderSettings]:
    return [
        ProviderSettings(
            id="ollama",
            kind="openai_compat",
            label="Ollama (local)",
            base_url=OLLAMA_LOCAL_URL,
            default_model="qwen3:8b",
        ),
        ProviderSettings(
            id="ollama-cloud",
            kind="openai_compat",
            label="Ollama Cloud",
            base_url=OLLAMA_CLOUD_URL,
            secret_name="ollama-cloud-api-key",  # noqa: S106 - nombre de la entrada en keyring
            default_model="gpt-oss:120b",
        ),
        ProviderSettings(
            id="puter",
            kind="puter",
            label="Puter",
            base_url="",
            secret_name="puter-worker-secret",  # noqa: S106 - nombre de la entrada en keyring
            default_model="gpt-5-nano",
        ),
    ]


class PermissionSettings(BaseModel):
    mode: Mode = Mode.ASK
    allow: list[str] = Field(default_factory=list[str])
    ask: list[str] = Field(default_factory=list[str])
    deny: list[str] = Field(default_factory=list[str])

    def rules(self) -> list[Rule]:
        return (
            [Rule.parse("deny", r) for r in self.deny]
            + [Rule.parse("allow", r) for r in self.allow]
            + [Rule.parse("ask", r) for r in self.ask]
        )


SECRET_REF = re.compile(r"\$\{secret:([A-Za-z0-9_.-]+)\}")


class McpServerConfig(BaseModel):
    """Un servidor MCP. En `env` y `headers` se puede usar ${secret:nombre} (keyring)."""

    name: str = Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    transport: Literal["stdio", "http"] = "stdio"
    command: str = ""
    args: list[str] = Field(default_factory=list[str])
    env: dict[str, str] = Field(default_factory=dict[str, str])
    cwd: str | None = None
    url: str = ""
    headers: dict[str, str] = Field(default_factory=dict[str, str])
    oauth: bool = Field(default=False, description="Autenticacion OAuth (servidores HTTP remotos)")
    # Para quien no admite registrarse solo (Google): tu propio cliente OAuth.
    oauth_client_id: str = Field(default="", description="ID de cliente OAuth propio")
    oauth_client_secret: str = Field(
        default="", pattern=r"^[A-Za-z0-9_.-]*$", description="Nombre de la clave guardada con su secreto"
    )
    risk: Literal["read", "write", "execute", "external", "critical"] = "external"
    enabled: bool = True
    plugin: str | None = Field(default=None, description="Plugin que lo aporta (no editable)")

    def secret_names(self) -> set[str]:
        values = [*self.env.values(), *self.headers.values()]
        names = {m for v in values for m in SECRET_REF.findall(v)}
        return names | ({self.oauth_client_secret} if self.oauth_client_secret else set())


class MemorySettings(BaseModel):
    embedding_provider: str = Field(default="ollama", description="Proveedor openai_compat de embeddings")
    embedding_model: str = Field(default="", description="p. ej. nomic-embed-text; vacio = solo palabras")


class ScheduledTask(BaseModel):
    """Tarea que Yarbis ejecuta solo, en modo proactivo, segun una expresion cron."""

    id: str = Field(pattern=r"^[a-z0-9-]{1,40}$")
    name: str = Field(min_length=1, max_length=80)
    prompt: str = Field(min_length=1)
    schedule: str = Field(description="Cron de 5 campos, hora local: '0 8 * * 1-5'")
    enabled: bool = True


class ProactiveSettings(BaseModel):
    tasks: list[ScheduledTask] = Field(default_factory=list[ScheduledTask])
    max_runs_per_day: int = Field(default=24, ge=0, le=500)
    approval_hours: float = Field(default=12, gt=0, le=168, description="Espera de una accion aparcada")
    quiet_start: str = Field(default="", pattern=r"^$|^\d{2}:\d{2}$", description="HH:MM sin avisos sonoros")
    quiet_end: str = Field(default="", pattern=r"^$|^\d{2}:\d{2}$")
    notify_app_runs: bool = Field(
        default=True, description="Avisar de respuestas y permisos de conversaciones que no estas mirando"
    )
    followups_enabled: bool = Field(default=True, description="Seguimientos por conversacion")
    followups_by_yarbis: bool = Field(
        default=True, description="Yarbis puede crear seguimientos por su cuenta"
    )


class AutomationSettings(BaseModel):
    """Reglas por eventos (las reglas viven en su propia tabla)."""

    enabled: bool = Field(default=True, description="Pausa general de todas las automatizaciones")
    max_per_hour: int = Field(default=6, ge=1, le=60, description="Ejecuciones con modelo por hora y regla")
    hook_port: int = Field(default=8767, ge=1024, le=65535, description="Puerto local de los webhooks")


class TelegramSettings(BaseModel):
    enabled: bool = False
    chat_id: int | None = Field(
        default=None, description="Chat emparejado (solo ese puede hablar con Yarbis)"
    )


class RemoteSettings(BaseModel):
    """Acceso desde el movil.

    - `tailscale`: HTTPS con certificado valido via `tailscale serve`, solo dentro de tu
      tailnet; el motor sigue escuchando solo en 127.0.0.1 (recomendado, instalable como app).
    - `ip`: el motor escucha tambien en una IP propia (LAN o 100.x de Tailscale), por HTTP.
    """

    enabled: bool = False
    mode: Literal["tailscale", "ip"] = "tailscale"
    host: str = Field(default="", description="Modo ip: IP propia en la que escuchar")
    port: int = Field(default=8766, ge=1024, le=65535, description="Modo ip: puerto")
    https_port: int = Field(default=8444, ge=1, le=65535, description="Modo tailscale: puerto HTTPS")

    @model_validator(mode="before")
    @classmethod
    def _keep_ip_mode(cls, data: Any) -> Any:
        # Ajustes de antes del modo tailscale con una IP elegida: se respetan tal cual.
        if isinstance(data, dict) and "mode" not in data and data.get("host"):
            return {**data, "mode": "ip"}
        return data


HEX_COLOR = r"^#[0-9a-fA-F]{6}$"
MAX_AVATAR_CHARS = 140_000  # ~100 KB de imagen en base64
MAX_BACKGROUND_CHARS = 700_000  # ~500 KB: la app la reduce a 1600 px WebP antes de guardarla
HOUR_MINUTE = r"^([01][0-9]|2[0-3]):[0-5][0-9]$"
_IMAGE_DATA_URL = r"data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+"


# Apariencia por defecto de Yarbis <= 2.3 (preset "yarbis", terracota). Sirve para pasar a
# Oceano a quien nunca la toco, sin pisar a quien la eligio.
_OLD_DEFAULT_LOOK = {
    "theme": "system",
    "preset": "yarbis",
    "accent": None,
    "font": "system",
    "font_scale": 1.0,
    "density": "comfortable",
    "chat_width": "normal",
}


class ImageSettings(BaseModel):
    """Generacion de imagenes: motor y modelo."""

    backend: Literal["auto", "comfyui", "openai", "puter"] = Field(
        default="auto", description="auto = ComfyUI si esta abierto; si no, OpenAI-compatible o Puter"
    )
    provider: str = Field(default="", description="Proveedor openai_compat; vacio = el primero con clave")
    model: str = "gpt-image-1"
    size: str = Field(default="1024x1024", pattern=r"^\d{2,4}x\d{2,4}$")
    comfyui_url: str = "http://127.0.0.1:8188"
    comfyui_checkpoint: str = Field(default="", description="Vacio = el primero instalado")
    puter_model: str = ""


class WebSettings(BaseModel):
    """Busqueda web: motor y claves (las claves viven en el almacen seguro)."""

    search_backend: Literal["auto", "tavily", "brave", "ollama", "searxng", "wikipedia"] = Field(
        default="auto", description="auto = el primero que tenga clave; Wikipedia como ultimo recurso"
    )
    searxng_url: str = Field(default="", description="URL de tu SearXNG (con formato JSON activado)")
    tavily_secret: str = "tavily-api-key"  # noqa: S105 - nombre de la entrada en keyring
    brave_secret: str = "brave-api-key"  # noqa: S105 - nombre de la entrada en keyring
    wikipedia_language: str = Field(default="es", max_length=10)


class VoiceSettings(BaseModel):
    """Conversacion por voz: quien entiende (stt) y quien habla (tts)."""

    stt: Literal["local", "cloud"] = Field(default="local", description="local = Whisper en tu equipo")
    # base: en un PC normal transcribe una frase en ~2 s; small acierta algo mas pero
    # tarda ~3 veces mas, demasiado para conversar. Se puede elegir en Ajustes -> Voz.
    whisper_model: Literal["tiny", "base", "small", "medium", "large-v3-turbo"] = "base"
    tts: Literal["system", "local", "cloud"] = Field(
        default="system", description="system = voces del sistema; local = Piper"
    )
    piper_voice: str = Field(default="es_MX-claude-high", max_length=80)
    system_voice: str = Field(default="", max_length=200, description="Nombre de la voz del sistema")
    cloud_provider: str = Field(default="", description="Proveedor openai_compat; vacio = el predeterminado")
    cloud_stt_model: str = "whisper-1"
    cloud_tts_model: str = "tts-1"
    cloud_voice: str = "alloy"
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    language: str = Field(default="es", max_length=10, description="Idioma al transcribir; vacio = detectar")
    auto_listen: bool = Field(default=True, description="Modo voz: volver a escuchar tras cada respuesta")
    only_my_voice: bool = Field(
        default=False,
        description="«Oye Yarbis» y el modo voz ignoran otras voces (hace falta grabar la tuya)",
    )


APPEARANCE_DEFAULTS_VERSION = 2


class AppearanceSettings(BaseModel):
    """Aspecto de la app (escritorio y movil comparten estos ajustes)."""

    defaults_version: int = Field(
        default=APPEARANCE_DEFAULTS_VERSION, description="Version de los valores por defecto (migraciones)"
    )
    theme: Literal["system", "light", "dark", "schedule"] = Field(
        default="system", description="schedule = claro de dia y oscuro de noche segun las horas de abajo"
    )
    theme_light_from: str = Field(default="07:00", pattern=HOUR_MINUTE)
    theme_dark_from: str = Field(default="20:00", pattern=HOUR_MINUTE)
    preset: Literal[
        "oceano",
        "yarbis",
        "medianoche",
        "bosque",
        "lavanda",
        "alto-contraste",
        "oled",
        "sepia",
        "nord",
        "rosa",
        "holo",
    ] = "oceano"
    accent: str | None = Field(default=None, pattern=HEX_COLOR, description="Color de acento (#rrggbb)")
    font: Literal["system", "serif", "mono", "rounded"] = "system"
    font_scale: float = Field(default=1.0, ge=0.85, le=1.3)
    density: Literal["comfortable", "compact"] = "comfortable"
    chat_width: Literal["narrow", "normal", "wide"] = "normal"
    corners: Literal["square", "normal", "round"] = "normal"
    message_style: Literal["bubbles", "document"] = Field(
        default="bubbles", description="Mensajes en burbujas o como un documento"
    )
    chat_background: Literal["plain", "gradient", "dots", "image"] = "plain"
    chat_background_image: str = Field(
        default="", max_length=MAX_BACKGROUND_CHARS, description="Imagen de fondo del chat (data:image/...)"
    )
    chat_background_blur: int = Field(default=0, ge=0, le=20, description="Desenfoque del fondo en px")
    chat_background_dim: int = Field(default=55, ge=0, le=85, description="Velo sobre el fondo en %")
    sidebar_width: Literal["narrow", "normal", "wide"] = "normal"
    show_previews: bool = Field(default=True, description="Segunda linea con el ultimo mensaje en la lista")
    avatar_shape: Literal["circle", "rounded", "square"] = "circle"
    avatar_bg: str | None = Field(
        default=None,
        pattern=HEX_COLOR,
        description="Color de fondo del avatar emoji (#rrggbb; vacio = sin fondo)",
    )
    animations: Literal["full", "subtle", "off"] = Field(
        default="full",
        description="Orbe que respira y piensa, entradas suaves... (respeta reducir movimiento)",
    )
    boot_animation: bool = Field(
        default=True, description="Secuencia de arranque al abrir la app (tema Holograma)"
    )
    holo_hue: Literal["cian", "ambar", "verde", "rojo"] = Field(
        default="cian", description="Tono del tema Holograma"
    )
    holo_intensity: Literal["baja", "media", "alta"] = Field(
        default="media", description="Cuanto se mueve y brilla el fondo del tema Holograma"
    )
    holo_motion: bool = Field(
        default=True, description="Holograma: el fondo se mueve un poco al inclinar el celular"
    )
    ui_feedback: Literal["off", "sound", "sound_always", "haptic", "both"] = Field(
        default="off",
        description=(
            "Respuesta al enviar y al recibir: sonido (respeta el modo silencio del iPhone), "
            "sonido siempre, vibracion o ambos"
        ),
    )
    assistant_name: str = Field(default="Yarbis", min_length=1, max_length=40)
    app_icon: Literal["orb", "accent", "dark", "light", "avatar", "custom"] = Field(
        default="orb", description="Icono de la app (el PNG lo dibuja la interfaz y se guarda aparte)"
    )
    assistant_avatar: str = Field(
        default="",
        max_length=MAX_AVATAR_CHARS,
        description=(
            "Emoji, avatar vivo (live:nucleo|ondas|particulas|anillos) o imagen "
            "data:image/(png|jpeg|webp);base64,... (vacio = logo de Yarbis)"
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def _sounds_to_feedback(cls, data: Any) -> Any:
        """2.10: `ui_sounds` (si/no) pasa a `ui_feedback` (sonido, vibracion...)."""
        if isinstance(data, dict) and "ui_sounds" in data:
            data = dict(data)  # pyright: ignore[reportUnknownArgumentType]
            sounds = data.pop("ui_sounds")
            data.setdefault("ui_feedback", "sound" if sounds else "off")
        return data

    @model_validator(mode="before")
    @classmethod
    def _oceano_by_default(cls, data: Any) -> Any:
        """2.4: Oceano es el tema por defecto. Ajustes anteriores sin tocar pasan a Oceano."""
        if not isinstance(data, dict) or "defaults_version" in data:
            return data
        untouched = all(data.get(key, value) == value for key, value in _OLD_DEFAULT_LOOK.items())
        return {
            **data,
            "preset": "oceano" if untouched else data.get("preset", "yarbis"),
            "defaults_version": 2,
        }

    @model_validator(mode="after")
    def _check_avatar(self) -> AppearanceSettings:
        avatar = self.assistant_avatar
        if avatar.startswith("data:"):
            if not re.fullmatch(_IMAGE_DATA_URL, avatar):
                raise ValueError("El avatar debe ser una imagen PNG, JPEG o WebP")
        elif avatar.startswith("live:"):
            if not re.fullmatch(r"live:(nucleo|ondas|particulas|anillos)", avatar):
                raise ValueError("Avatar vivo desconocido")
        elif len(avatar) > 16:
            raise ValueError("El avatar debe ser un emoji o una imagen")
        background = self.chat_background_image
        if background and not re.fullmatch(_IMAGE_DATA_URL, background):
            raise ValueError("El fondo debe ser una imagen PNG, JPEG o WebP")
        if self.chat_background == "image" and not background:
            self.chat_background = "plain"
        self.assistant_name = self.assistant_name.strip() or "Yarbis"
        return self


class Settings(BaseModel):
    providers: list[ProviderSettings] = Field(default_factory=default_providers)
    default_provider: str = "ollama"
    default_model: str = ""
    permissions: PermissionSettings = Field(default_factory=PermissionSettings)
    workspace: str | None = None
    max_turns: int = 25
    custom_instructions: str = ""
    mcp_servers: list[McpServerConfig] = Field(default_factory=list[McpServerConfig])
    disabled_plugins: list[str] = Field(default_factory=list[str])
    disabled_skills: list[str] = Field(default_factory=list[str])
    memory: MemorySettings = Field(default_factory=MemorySettings)
    proactive: ProactiveSettings = Field(default_factory=ProactiveSettings)
    automations: AutomationSettings = Field(default_factory=AutomationSettings)
    telegram: TelegramSettings = Field(default_factory=TelegramSettings)
    remote: RemoteSettings = Field(default_factory=RemoteSettings)
    appearance: AppearanceSettings = Field(default_factory=AppearanceSettings)
    voice: VoiceSettings = Field(default_factory=VoiceSettings)
    web: WebSettings = Field(default_factory=WebSettings)
    images: ImageSettings = Field(default_factory=ImageSettings)

    @model_validator(mode="after")
    def _model_lives_in_provider(self) -> Settings:
        # Antes habia un `default_model` global que tapaba el del proveedor: elegir otro
        # modelo en Ajustes no tenia efecto. Ahora el modelo es siempre el del proveedor.
        if self.default_model:
            for provider in self.providers:
                if provider.id == self.default_provider:
                    provider.default_model = self.default_model
                    self.default_model = ""
                    break
        return self

    def provider(self, provider_id: str | None = None) -> ProviderSettings:
        wanted = provider_id or self.default_provider
        for provider in self.providers:
            if provider.id == wanted:
                return provider
        raise KeyError(f"Proveedor no configurado: {wanted}")

    def model_for(self, provider_id: str | None = None) -> str:
        provider = self.provider(provider_id)
        if provider_id in (None, self.default_provider) and self.default_model:
            return self.default_model
        return provider.default_model


def yarbis_home() -> Path:
    """Carpeta de datos: $YARBIS_HOME o la carpeta de datos de usuario del sistema."""
    override = os.environ.get("YARBIS_HOME")
    if override:
        return Path(override).expanduser()
    return Path(platformdirs.user_data_dir("Yarbis", appauthor=False, roaming=False))
