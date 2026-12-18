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
