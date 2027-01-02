"""Forma de una automatizacion: que la dispara, con que condicion y que hace.

Solo datos (pydantic): los guardan el almacen y la API, y los ejecuta `yarbis.automations`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

MIN_WATCH_MINUTES = 1
MAX_WATCH_MINUTES = 7 * 24 * 60


class HookTrigger(BaseModel):
    """Otra app o script llama a Yarbis (POST /hooks/<id> en este equipo)."""

    kind: Literal["hook"] = "hook"


class FolderTrigger(BaseModel):
    """Archivo nuevo o cambiado en una carpeta."""

    kind: Literal["folder"] = "folder"
    path: str = Field(min_length=1, max_length=1000)
    pattern: str = Field(default="*", min_length=1, max_length=200, description="p. ej. *.pdf")
    recursive: bool = False


class StartupTrigger(BaseModel):
    """Yarbis arranca (con el inicio automatico: al entrar en la sesion)."""

    kind: Literal["startup"] = "startup"


class WatchTrigger(BaseModel):
    """Repite una consulta de lectura y dispara si cambia el resultado."""

    kind: Literal["watch"] = "watch"
    source: Literal["web", "mcp"] = "web"
    url: str = Field(default="", max_length=2000)
    tool: str = Field(default="", max_length=200, description="Herramienta MCP de solo lectura")
    args: dict[str, Any] = Field(default_factory=dict[str, Any])
    every_minutes: int = Field(default=15, ge=MIN_WATCH_MINUTES, le=MAX_WATCH_MINUTES)
    match_line: str = Field(default="", max_length=200, description="Solo las lineas con este texto")

    @model_validator(mode="after")
    def _complete(self) -> WatchTrigger:
        if self.source == "web" and not self.url.startswith(("http://", "https://")):
            raise ValueError("Falta la URL http(s) que vigilar.")
        if self.source == "mcp" and not self.tool:
            raise ValueError("Falta la herramienta que consultar.")
        return self


Trigger = Annotated[HookTrigger | FolderTrigger | StartupTrigger | WatchTrigger, Field(discriminator="kind")]


class Condition(BaseModel):
    op: Literal["any", "contains", "above", "below"] = "any"
    value: str = Field(default="", max_length=200)

    @model_validator(mode="after")
    def _complete(self) -> Condition:
        if self.op == "contains" and not self.value.strip():
            raise ValueError("Falta el texto de la condicion.")
        if self.op in ("above", "below"):
            try:
                float(self.value)
            except ValueError as exc:
                raise ValueError("La condicion necesita un numero, p. ej. 1500 o 99.5.") from exc
        return self


class Action(BaseModel):
    """`notify`: avisa sin usar el modelo. `agent`: Yarbis lo lee y te avisa."""

    kind: Literal["notify", "agent"] = "agent"
    prompt: str = Field(default="", max_length=4000)
    tools: list[str] = Field(
        default_factory=list[str],
        max_length=20,
        description="Herramientas MCP de solo lectura que puede usar",
    )

    @model_validator(mode="after")
    def _complete(self) -> Action:
        if self.kind == "agent" and not self.prompt.strip():
            raise ValueError("Faltan las instrucciones para Yarbis.")
        return self


class AutomationSpec(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    trigger: Trigger
    condition: Condition = Field(default_factory=Condition)
    action: Action

    @field_validator("name")
    @classmethod
    def _one_line(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Falta el nombre.")
        return value


AutomationState = Literal["proposed", "active", "paused"]
EventState = Literal["pending", "running", "done", "failed", "skipped", "interrupted"]


class AutomationInfo(AutomationSpec):
    id: str
    status: AutomationState = "proposed"
    version: int = 1
    """Sube con cada cambio: se activa la version que el usuario tiene delante."""
    created_by: Literal["user", "yarbis"] = "user"
    conversation_id: str | None = None
    next_check_at: datetime | None = None
    last_fired_at: datetime | None = None
    last_result: str | None = None
    last_error: str | None = None
    failures: int = 0
    has_secret: bool = False
    created_at: datetime


class AutomationEventInfo(BaseModel):
    id: int
    automation_id: str
    summary: str
    payload: str = ""
    status: EventState
    detail: str = ""
    test: bool = False
    run_id: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
