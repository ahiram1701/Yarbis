"""Traduccion entre mensajes canonicos y el formato de chat de OpenAI."""

from __future__ import annotations

import json
from typing import Any

from yarbis.core.messages import (
    DocumentBlock,
    ImageBlock,
    Message,
    TextBlock,
    ThinkingBlock,
    ToolResultBlock,
    ToolUseBlock,
)
from yarbis.providers.base import ToolSpec


def to_openai_messages(system: str, messages: list[Message]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if system:
        out.append({"role": "system", "content": system})
    for message in messages:
        if message.role == "assistant":
            out.append(_assistant_message(message))
            continue
        # Mensaje de usuario: los resultados de herramienta van como mensajes "tool".
        parts: list[dict[str, Any]] = []
        for block in message.content:
            if isinstance(block, ToolResultBlock):
                content = f"ERROR: {block.content}" if block.is_error else block.content
                out.append({"role": "tool", "tool_call_id": block.tool_use_id, "content": content})
                # Los mensajes "tool" solo admiten texto: las capturas van en un mensaje de usuario.
                if block.images:
                    parts.append(
                        {"type": "text", "text": f"[Imagen devuelta por la herramienta {block.tool_use_id}]"}
                    )
                    parts.extend(
                        {"type": "image_url", "image_url": {"url": f"data:{i.media_type};base64,{i.data}"}}
                        for i in block.images
                    )
            elif isinstance(block, TextBlock):
                parts.append({"type": "text", "text": block.text})
            elif isinstance(block, DocumentBlock):
                note = (
                    f' id="{block.attachment_id}" recortado="si: lee el resto con attachment_read'
                    ' o busca con attachment_search"'
                    if block.truncated
                    else ""
                )
                wrapped = f'\n<documento nombre="{block.name}"{note}>\n{block.text}\n</documento>\n'
                parts.append({"type": "text", "text": wrapped})
            elif isinstance(block, ImageBlock):
                url = f"data:{block.media_type};base64,{block.data}"
                parts.append({"type": "image_url", "image_url": {"url": url}})
        if parts:
            if all(part["type"] == "text" for part in parts):
                out.append({"role": "user", "content": "".join(part["text"] for part in parts)})
            else:
                out.append({"role": "user", "content": parts})
    return out


def _assistant_message(message: Message) -> dict[str, Any]:
    text = "".join(b.text for b in message.content if isinstance(b, TextBlock))
    entry: dict[str, Any] = {"role": "assistant", "content": text or None}
    calls = [
        {
            "id": block.id,
            "type": "function",
            "function": {"name": block.name, "arguments": json.dumps(block.input, ensure_ascii=False)},
        }
        for block in message.content
        if isinstance(block, ToolUseBlock)
    ]
    if calls:
        entry["tool_calls"] = calls
    if entry["content"] is None and not calls:
        entry["content"] = ""
    return entry


def to_openai_tools(tools: list[ToolSpec]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {"name": t.name, "description": t.description, "parameters": t.input_schema},
        }
        for t in tools
    ]


def parse_tool_arguments(raw: str | dict[str, Any] | None) -> dict[str, Any]:
    """Los modelos devuelven los argumentos como JSON en texto (o ya como dict)."""
    if raw is None or raw == "":
        return {}
    if isinstance(raw, dict):
        return raw
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return {"__invalid_json__": raw}
    return value if isinstance(value, dict) else {"__invalid_json__": raw}


def message_from_openai(data: dict[str, Any]) -> Message:
    """Convierte un mensaje de respuesta (no streaming) a un Message canonico."""
    blocks: list[TextBlock | ThinkingBlock | ToolUseBlock] = []
    reasoning = data.get("reasoning") or data.get("reasoning_content")
    if isinstance(reasoning, str) and reasoning:
        blocks.append(ThinkingBlock(text=reasoning))
    content = data.get("content")
    if isinstance(content, str) and content:
        blocks.append(TextBlock(text=content))
    elif isinstance(content, list):
        for part in content:
            if isinstance(part, dict) and part.get("type") == "text" and part.get("text"):
                blocks.append(TextBlock(text=str(part["text"])))
    for index, call in enumerate(data.get("tool_calls") or []):
        function = call.get("function") or {}
        blocks.append(
            ToolUseBlock(
                id=str(call.get("id") or f"call_{index}"),
                name=str(function.get("name") or ""),
                input=parse_tool_arguments(function.get("arguments")),
            )
        )
    return Message(role="assistant", content=list(blocks))
