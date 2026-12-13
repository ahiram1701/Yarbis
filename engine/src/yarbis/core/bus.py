"""Bus de cambios del motor: avisa a todos los clientes (escritorio, movil, otras pestanas).

Cada cliente se suscribe por SSE (`GET /api/events`) y recibe eventos pequenos del tipo
`{"type": "conversation.created", "conversation_id": "..."}`; con eso vuelve a pedir
lo que le interesa. Sin historial: al reconectar, el cliente recarga y sigue en vivo.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from typing import Any

from pydantic import BaseModel

log = logging.getLogger(__name__)

QUEUE_LIMIT = 256


class BusEvent(BaseModel):
    type: str
    conversation_id: str | None = None
    run_id: str | None = None
    notification_id: int | None = None


class EventBus:
    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[BusEvent | None]] = set()

    @property
    def subscribers(self) -> int:
        return len(self._subscribers)

    def publish(self, type_: str, **data: Any) -> None:
        event = BusEvent(type=type_, **data)
        for queue in list(self._subscribers):
            if queue.qsize() >= QUEUE_LIMIT:
                # Cliente que no lee: se le corta para que recargue al reconectar.
                self._subscribers.discard(queue)
                queue.put_nowait(None)
                continue
            queue.put_nowait(event)

    async def subscribe(self) -> AsyncIterator[BusEvent]:
        queue: asyncio.Queue[BusEvent | None] = asyncio.Queue()
        self._subscribers.add(queue)
        try:
            while True:
                event = await queue.get()
                if event is None:
                    return
                yield event
        finally:
            self._subscribers.discard(queue)
