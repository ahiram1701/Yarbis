"""Mensajes canonicos por bloques, independientes del proveedor (ADR 0003)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field


class TextBlock(BaseModel):
    type: Literal["text"] = "text"
    text: str


class ImageBlock(BaseModel):
    type: Literal["image"] = "image"
    media_type: str
    data: str  # base64
    name: str | None = None
    attachment_id: str | None = None


class DocumentBlock(BaseModel):
    """Adjunto con texto extraido (PDF, DOCX, texto...). El proveedor lo recibe como texto."""

    type: Literal["document"] = "document"
    attachment_id: str
    name: str
    media_type: str
    text: str
    truncated: bool = False


class ThinkingBlock(BaseModel):
    type: Literal["thinking"] = "thinking"
    text: str


class ToolUseBlock(BaseModel):
    type: Literal["tool_use"] = "tool_use"
    id: str
    name: str
    input: dict[str, Any] = Field(default_factory=dict[str, Any])


class ToolResultBlock(BaseModel):
    type: Literal["tool_result"] = "tool_result"
    tool_use_id: str
    content: str
    is_error: bool = False
    images: list[ImageBlock] = Field(default_factory=list[ImageBlock])


ContentBlock = Annotated[
    TextBlock | ImageBlock | DocumentBlock | ThinkingBlock | ToolUseBlock | ToolResultBlock,
    Field(discriminator="type"),
]

Role = Literal["user", "assistant"]


class Message(BaseModel):
    role: Role
    content: list[ContentBlock] = Field(default_factory=list[ContentBlock])

    @classmethod
    def user(cls, text: str) -> Message:
        return cls(role="user", content=[TextBlock(text=text)])

    @classmethod
    def assistant(cls, text: str) -> Message:
        return cls(role="assistant", content=[TextBlock(text=text)])

    @property
    def text(self) -> str:
        return "".join(block.text for block in self.content if isinstance(block, TextBlock))

    @property
    def tool_uses(self) -> list[ToolUseBlock]:
        return [block for block in self.content if isinstance(block, ToolUseBlock)]

    @property
    def tool_results(self) -> list[ToolResultBlock]:
        return [block for block in self.content if isinstance(block, ToolResultBlock)]


INTERRUPTED = "Interrumpido: la herramienta no llego a terminar. Puede haber hecho parte del trabajo."


def repair_history(messages: list[Message]) -> list[Message]:
    """Pone un resultado a cada `tool_use` que se quedo sin el (se detuvo o se cerro a medias).

    Los proveedores exigen que cada llamada tenga su resultado justo despues. Se mira solo el
    mensaje siguiente: los ids se pueden repetir a lo largo de la conversacion."""
    out: list[Message] = []
    for index, message in enumerate(messages):
        previous = messages[index - 1] if index else None
        if previous is not None and previous.role == "assistant" and message.role == "user":
            missing = _missing_results(previous, message)
            if missing:
                message = Message(role="user", content=[*message.tool_results, *missing, *_others(message)])
        elif previous is not None and previous.role == "assistant" and previous.tool_uses:
            out.append(Message(role="user", content=list(_missing_results(previous, None))))
        out.append(message)
    if out and out[-1].role == "assistant" and out[-1].tool_uses:
        out.append(Message(role="user", content=list(_missing_results(out[-1], None))))
    return out


def _missing_results(assistant: Message, after: Message | None) -> list[ToolResultBlock]:
    done = {r.tool_use_id for r in after.tool_results} if after else set[str]()
    return [
        ToolResultBlock(tool_use_id=call.id, content=INTERRUPTED, is_error=True)
        for call in assistant.tool_uses
        if call.id not in done
    ]


def _others(message: Message) -> list[ContentBlock]:
    return [block for block in message.content if not isinstance(block, ToolResultBlock)]
