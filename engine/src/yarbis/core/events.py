"""Eventos que emite una ejecucion del agente (se transmiten por SSE a la UI)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, TypeAdapter

from yarbis.core.messages import Message


class RunStarted(BaseModel):
    type: Literal["run.started"] = "run.started"
    run_id: str
    conversation_id: str
    model: str


class TextDelta(BaseModel):
    type: Literal["text.delta"] = "text.delta"
    run_id: str
    text: str


class ThinkingDelta(BaseModel):
    type: Literal["thinking.delta"] = "thinking.delta"
    run_id: str
    text: str


class ToolCallStarted(BaseModel):
    type: Literal["tool.call.started"] = "tool.call.started"
    run_id: str
    call_id: str
    name: str
    input: dict[str, Any]


class ToolCallFinished(BaseModel):
    type: Literal["tool.call.finished"] = "tool.call.finished"
    run_id: str
    call_id: str
    name: str
    output: str
    is_error: bool = False
    duration_ms: int = 0


class PermissionRequested(BaseModel):
    type: Literal["permission.requested"] = "permission.requested"
    run_id: str
    request_id: str
    call_id: str
    tool: str
    input: dict[str, Any]
    risk: str
    reason: str
    # Regla que se guardara si el usuario elige "Permitir siempre" (None: no se ofrece).
    remember_rule: str | None = None
    # Permiso que se puede dar para toda la tarea ("computer"); "recordar" lo concede.
    task_grant: str | None = None


class PermissionResolved(BaseModel):
    type: Literal["permission.resolved"] = "permission.resolved"
    run_id: str
    request_id: str
    allowed: bool
    remember: bool = False


class MessageCompleted(BaseModel):
    type: Literal["message.completed"] = "message.completed"
    run_id: str
    message: Message


class MessageQueued(BaseModel):
    """El usuario escribio con la ejecucion en marcha: su mensaje espera al siguiente paso."""

    type: Literal["message.queued"] = "message.queued"
    run_id: str
    queued_id: str
    message: Message


class MessageDelivered(BaseModel):
    """Un mensaje en espera entra en la conversacion (aqui es cuando se guarda)."""

    type: Literal["message.delivered"] = "message.delivered"
    run_id: str
    queued_id: str
    message: Message


class MessageUnqueued(BaseModel):
    """Un mensaje en espera sale de la cola sin entregarse en esta ejecucion.

    - removed: lo quito el usuario.
    - returned: la ejecucion se detuvo o fallo; vuelve al cuadro de texto.
    - moved: pasa a una ejecucion nueva ("Enviar ya" o tras un seguimiento)."""

    type: Literal["message.unqueued"] = "message.unqueued"
    run_id: str
    queued_id: str
    reason: Literal["removed", "returned", "moved"]


class Usage(BaseModel):
    type: Literal["usage"] = "usage"
    run_id: str
    input_tokens: int = 0
    output_tokens: int = 0


class SubagentEvent(BaseModel):
    """Evento de un subagente, anidado bajo la ejecucion del padre (F6)."""

    type: Literal["subagent.event"] = "subagent.event"
    run_id: str
    agent_id: str
    event: dict[str, Any]


class ArtifactUpdated(BaseModel):
    """Se creo o cambio un artefacto (F4)."""

    type: Literal["artifact.updated"] = "artifact.updated"
    run_id: str
    artifact_id: str
    version: int
    title: str
    kind: str


class ContextCompacted(BaseModel):
    """La conversacion no cabia en la ventana del modelo: se resume lo antiguo al enviarla."""

    type: Literal["context.compacted"] = "context.compacted"
    run_id: str
    status: Literal["started", "done", "failed"]


class RunFinished(BaseModel):
    type: Literal["run.finished"] = "run.finished"
    run_id: str
    stop_reason: str


class RunFailed(BaseModel):
    type: Literal["run.failed"] = "run.failed"
    run_id: str
    error: str


class RunCancelled(BaseModel):
    type: Literal["run.cancelled"] = "run.cancelled"
    run_id: str


Event = Annotated[
    RunStarted
    | TextDelta
    | ThinkingDelta
    | ToolCallStarted
    | ToolCallFinished
    | PermissionRequested
    | PermissionResolved
    | MessageCompleted
    | MessageQueued
    | MessageDelivered
    | MessageUnqueued
    | Usage
    | SubagentEvent
    | ArtifactUpdated
    | ContextCompacted
    | RunFinished
    | RunFailed
    | RunCancelled,
    Field(discriminator="type"),
]

EventAdapter: TypeAdapter[Event] = TypeAdapter(Event)

TERMINAL_EVENT_TYPES = frozenset({"run.finished", "run.failed", "run.cancelled"})
