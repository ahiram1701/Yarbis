"""Proveedor Puter via la pasarela `engine/gateway/puter_worker.js` (sin streaming)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import httpx

from yarbis.core.messages import TextBlock, ThinkingBlock
from yarbis.providers.base import (
    ContextOverflowError,
    ModelRequest,
    ProviderError,
    ProviderEvent,
    PStop,
    PTextDelta,
    PThinkingDelta,
    PToolCall,
    is_context_overflow,
)
from yarbis.providers.openai_format import message_from_openai, to_openai_messages, to_openai_tools


class PuterProvider:
    def __init__(
        self,
        *,
        worker_url: str,
        secret: str,
        timeout: float = 300.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not worker_url:
            raise ProviderError("Falta la URL del Worker de Puter.")
        self.name = "puter"
        self._url = worker_url.rstrip("/") + "/chat"
        self._secret = secret
        self._timeout = timeout
        self._client = client

    async def stream(self, request: ModelRequest) -> AsyncIterator[ProviderEvent]:
        body: dict[str, Any] = {
            "model": request.model,
            "messages": to_openai_messages(request.system, request.messages),
        }
        if request.tools:
            body["tools"] = to_openai_tools(request.tools)
        if request.max_tokens is not None:
            body["max_tokens"] = request.max_tokens
        if request.temperature is not None:
            body["temperature"] = request.temperature

        client = self._client or httpx.AsyncClient(timeout=self._timeout)
        try:
            response = await client.post(self._url, json=body, headers={"X-Puter-Secret": self._secret})
        except httpx.HTTPError as exc:
            raise ProviderError(f"No pude conectar con el Worker de Puter: {exc}") from exc
        finally:
            if self._client is None:
                await client.aclose()

        if response.status_code == 401:
            raise ProviderError("El Worker de Puter rechazo el secreto (401).")
        overflow = f"La conversacion no cabe en la ventana de contexto de {request.model}."
        if response.status_code >= 400 and is_context_overflow(response.text[:2000]):
            raise ContextOverflowError(overflow)
        if response.status_code >= 400:
            raise ProviderError(f"El Worker de Puter respondio {response.status_code}: {response.text[:300]}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise ProviderError("Respuesta no JSON del Worker de Puter.") from exc
        if "error" in payload:
            if is_context_overflow(str(payload["error"])):
                raise ContextOverflowError(overflow)
            raise ProviderError(f"Puter: {payload['error']}")

        message = message_from_openai(payload.get("message") or {})
        for block in message.content:
            if isinstance(block, ThinkingBlock):
                yield PThinkingDelta(text=block.text)
            elif isinstance(block, TextBlock):
                yield PTextDelta(text=block.text)
        for call in message.tool_uses:
            yield PToolCall(id=call.id, name=call.name, input=call.input)
        yield PStop(reason="tool_use" if message.tool_uses else "end_turn")
