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


def demo_script(request: ModelRequest) -> Turn:
    """Guion de `yarbis serve --fake-provider` (e2e y demos sin modelo real).

    - "escribe <texto>": pide `write_file` de nota.txt (dispara un permiso en modo ask).
    - "delega <tarea>": lanza un subagente explorer que responde con la tarea.
    - tras un resultado de herramienta: "Hecho." / "No pude: ...".
    - cualquier otra cosa: eco en varios deltas, con algo de markdown.
    """
    last = request.messages[-1]
    if "subagente" in request.system:  # dentro de un subagente
        return [PTextDelta(text=f"Subagente informa: {request.messages[0].text}")]
    if last.tool_results and last.tool_results[0].tool_use_id == "demo-agent":
        return [PTextDelta(text=f"Resultado: {last.tool_results[0].content}")]
    if last.tool_results:
        result = last.tool_results[0]
        text = f"No pude: {result.content}" if result.is_error else "Hecho. He escrito **nota.txt**."
        return [PTextDelta(text=text)]
    text = last.text.strip()
    if text.lower().startswith("delega "):
        args = {"task": text[7:], "agent_type": "explorer"}
        return [PToolCall(id="demo-agent", name="spawn_agent", input=args)]
    if text.lower().startswith("escribe "):
        return [
            PToolCall(id="demo-write", name="write_file", input={"path": "nota.txt", "content": text[8:]})
        ]
    words = f"**eco:** {text}".split(" ")
    return [PTextDelta(text=word + (" " if i < len(words) - 1 else "")) for i, word in enumerate(words)]
