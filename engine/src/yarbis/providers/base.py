"""Interfaz comun de proveedores de modelo (ADR 0003)."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

from yarbis.core.messages import Message


class ToolSpec(BaseModel):
    name: str
    description: str
    input_schema: dict[str, Any]


class ModelRequest(BaseModel):
    model: str
    system: str = ""
    messages: list[Message]
    tools: list[ToolSpec] = Field(default_factory=list[ToolSpec])
    max_tokens: int | None = None
    temperature: float | None = None


class PTextDelta(BaseModel):
    kind: Literal["text"] = "text"
    text: str


class PThinkingDelta(BaseModel):
    kind: Literal["thinking"] = "thinking"
    text: str


class PToolCall(BaseModel):
    kind: Literal["tool_call"] = "tool_call"
    id: str
    name: str
    input: dict[str, Any]


class PUsage(BaseModel):
    kind: Literal["usage"] = "usage"
    input_tokens: int = 0
    output_tokens: int = 0


StopReason = Literal["end_turn", "tool_use", "max_tokens"]


class PStop(BaseModel):
    kind: Literal["stop"] = "stop"
    reason: StopReason


ProviderEvent = PTextDelta | PThinkingDelta | PToolCall | PUsage | PStop


class ProviderError(RuntimeError):
    """Fallo del proveedor con un mensaje apto para el usuario."""


class ContextOverflowError(ProviderError):
    """La conversacion no cabe en la ventana del modelo."""


_OVERFLOW = re.compile(
    r"context[ _]?(length|window|size)|maximum context|prompt is too long|input is too long"
    r"|too many (input )?tokens|exceeds? .{0,40}(token|context)",
    re.IGNORECASE,
)


def is_context_overflow(detail: str) -> bool:
    return _OVERFLOW.search(detail) is not None


class ModelProvider(Protocol):
    name: str

    def stream(self, request: ModelRequest) -> AsyncIterator[ProviderEvent]: ...
