"""Proveedor guionizado para tests y e2e (`yarbis serve --fake-provider`)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable, Sequence

from yarbis.providers.base import ModelRequest, ProviderEvent, PStop, PTextDelta, PToolCall

Turn = Sequence[ProviderEvent]
Script = Sequence[Turn] | Callable[[ModelRequest], Turn]


class FakeProvider:
    """Devuelve un turno del guion por cada llamada; registra las peticiones."""

    def __init__(self, script: Script | None = None, *, delay: float = 0.0) -> None:
        self.name = "fake"
        self._script = script
        self._delay = delay
        self.requests: list[ModelRequest] = []

    async def stream(self, request: ModelRequest) -> AsyncIterator[ProviderEvent]:
        self.requests.append(request)
        turn = self._next_turn(request)
        has_stop = False
        for event in turn:
            if self._delay:
                await asyncio.sleep(self._delay)
            has_stop = has_stop or isinstance(event, PStop)
            yield event
        if not has_stop:
            calls = any(isinstance(e, PToolCall) for e in turn)
            yield PStop(reason="tool_use" if calls else "end_turn")

    def _next_turn(self, request: ModelRequest) -> Turn:
        if callable(self._script):
            return self._script(request)
        index = len(self.requests) - 1
        if self._script is None:
            return [PTextDelta(text=f"eco: {request.messages[-1].text}")]
        if index < len(self._script):
            return self._script[index]
        return [PTextDelta(text="(fin del guion)")]
