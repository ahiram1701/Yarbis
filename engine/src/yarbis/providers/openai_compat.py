"""Proveedor OpenAI-compatible con streaming: Ollama (/v1), OpenRouter, etc."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import openai

from yarbis.providers.base import (
    ContextOverflowError,
    ModelRequest,
    ProviderError,
    ProviderEvent,
    PStop,
    PTextDelta,
    PThinkingDelta,
    PToolCall,
    PUsage,
    StopReason,
    is_context_overflow,
)
from yarbis.providers.openai_format import parse_tool_arguments, to_openai_messages, to_openai_tools

OLLAMA_LOCAL_URL = "http://localhost:11434/v1"
OLLAMA_CLOUD_URL = "https://ollama.com/v1"

_FINISH_REASONS: dict[str, StopReason] = {
    "tool_calls": "tool_use",
    "function_call": "tool_use",
    "length": "max_tokens",
}


class OpenAICompatProvider:
    def __init__(
        self,
        *,
        name: str = "ollama",
        base_url: str = OLLAMA_LOCAL_URL,
        api_key: str | None = None,
        timeout: float = 300.0,
        client: openai.AsyncOpenAI | None = None,
    ) -> None:
        self.name = name
        # Ollama local no exige clave, pero el SDK necesita una no vacia.
        self._client = client or openai.AsyncOpenAI(
            base_url=base_url, api_key=api_key or "ollama", timeout=timeout, max_retries=1
        )

    async def stream(self, request: ModelRequest) -> AsyncIterator[ProviderEvent]:
        kwargs: dict[str, Any] = {
            "model": request.model,
            "messages": to_openai_messages(request.system, request.messages),
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if request.tools:
            kwargs["tools"] = to_openai_tools(request.tools)
        if request.max_tokens is not None:
            kwargs["max_tokens"] = request.max_tokens
        if request.temperature is not None:
            kwargs["temperature"] = request.temperature

        calls: dict[int, dict[str, str]] = {}
        finish: str | None = None
        try:
            stream = await self._client.chat.completions.create(**kwargs)
            async for chunk in stream:
                if chunk.usage is not None:
                    yield PUsage(
                        input_tokens=chunk.usage.prompt_tokens or 0,
                        output_tokens=chunk.usage.completion_tokens or 0,
                    )
                for choice in chunk.choices:
                    delta = choice.delta
                    extra = delta.model_extra or {}
                    reasoning = extra.get("reasoning") or extra.get("reasoning_content")
                    if isinstance(reasoning, str) and reasoning:
                        yield PThinkingDelta(text=reasoning)
                    if delta.content:
                        yield PTextDelta(text=delta.content)
                    for call in delta.tool_calls or []:
                        slot = calls.setdefault(call.index, {"id": "", "name": "", "arguments": ""})
                        if call.id:
                            slot["id"] = call.id
                        if call.function is not None:
                            slot["name"] += call.function.name or ""
                            slot["arguments"] += call.function.arguments or ""
                    if choice.finish_reason:
                        finish = choice.finish_reason
        except openai.APIConnectionError as exc:
            hint = " ¿Esta Ollama abierto?" if self.name == "ollama" else ""
            raise ProviderError(f"No pude conectar con {self.name} ({self._client.base_url}).{hint}") from exc
        except openai.APIStatusError as exc:
            if exc.status_code in (400, 413, 422, 500) and is_context_overflow(exc.message):
                raise ContextOverflowError(
                    f"La conversacion no cabe en la ventana de contexto de {request.model}."
                ) from exc
            raise ProviderError(
                status_message(self.name, request.model, exc.status_code, exc.message)
            ) from exc

        for index in sorted(calls):
            slot = calls[index]
            yield PToolCall(
                id=slot["id"] or f"call_{index}",
                name=slot["name"],
                input=parse_tool_arguments(slot["arguments"]),
            )
        reason: StopReason = "tool_use" if calls else _FINISH_REASONS.get(finish or "", "end_turn")
        yield PStop(reason=reason)


def status_message(provider: str, model: str, status: int, detail: str) -> str:
    """Error del proveedor en palabras del usuario, con lo que puede hacer."""
    low = detail.lower()
    if status == 404 and "model" in low:
        pull = f" o descargalo con `ollama pull {model}`" if provider == "ollama" else ""
        return (
            f"El modelo «{model}» no esta disponible en {provider}. "
            f"Elige otro en el selector de modelo (arriba del chat){pull}."
        )
    if status in (401, 403):
        return f"{provider} rechazo la clave de API ({status}). Revisala en Ajustes → Claves."
    if status == 429:
        return f"{provider} esta limitando las peticiones (429). Espera un momento y vuelve a intentarlo."
    return f"{provider} respondio {status}: {detail}"
