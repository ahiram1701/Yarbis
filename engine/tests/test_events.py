"""Bus de cambios: lo que hace un cliente (movil) le llega en vivo a los demas (escritorio)."""

from __future__ import annotations

import asyncio
import json

import httpx

from yarbis.api.app import create_app
from yarbis.core.bus import EventBus
from yarbis.providers.base import PTextDelta
from yarbis.providers.fake import FakeProvider

TOKEN = "t0k3n"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


async def collect(bus: EventBus, count: int) -> list[str]:
    seen: list[str] = []

    async def run() -> None:
        async for event in bus.subscribe():
            seen.append(event.type)
            if len(seen) >= count:
                return

    task = asyncio.create_task(run())
    await asyncio.sleep(0)  # que la suscripcion exista antes de publicar
    return await asyncio.wait_for(_finish(task, seen), 5.0)


async def _finish(task: asyncio.Task[None], seen: list[str]) -> list[str]:
    await task
    return seen


async def test_bus_drops_slow_subscribers():
    from yarbis.core import bus as bus_module

    bus = EventBus()
    received: list[str] = []

    async def reader() -> None:
        async for event in bus.subscribe():
            received.append(event.type)

    task = asyncio.create_task(reader())
    await asyncio.sleep(0)
    for _ in range(bus_module.QUEUE_LIMIT + 5):
        bus.publish("x")
    await asyncio.wait_for(task, 2)  # termina: el cliente lento queda fuera y recargara
    assert bus.subscribers == 0


async def test_store_and_runs_publish_changes(make_runtime):
    runtime = await make_runtime(FakeProvider([[PTextDelta(text="hola")]]))
    waiting = asyncio.create_task(collect(runtime.events, 6))
    await asyncio.sleep(0)
    conv = await runtime.store.create_conversation("desde el movil")
    await runtime.store.update_conversation(conv.id, title="renombrada")
    from yarbis.core.messages import Message, TextBlock

    run_id = await runtime.runs.start(conv.id, Message(role="user", content=[TextBlock(text="hola")]))
    await runtime.runs.wait(run_id)
    types = await waiting
    assert types[:2] == ["conversation.created", "conversation.updated"]
    assert "message.created" in types
    assert "run.started" in types


async def test_events_endpoint_streams_over_http(make_runtime):
    import uvicorn

    from yarbis.api.server import bind_socket

    runtime = await make_runtime(FakeProvider([[PTextDelta(text="ok")]]))
    sock = bind_socket(0)
    port = sock.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(create_app(runtime, token=TOKEN), log_level="error", log_config=None, lifespan="off")
    )
    serving = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        async with httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{port}", headers=AUTH, timeout=10
        ) as desktop:
            for _ in range(100):
                if server.started:
                    break
                await asyncio.sleep(0.02)
            events: list[dict[str, str]] = []
            async with desktop.stream("GET", "/api/events") as stream:
                assert stream.status_code == 200
                lines = stream.aiter_lines()
                async for line in lines:
                    if line == "data: {}":  # evento ready
                        break
                # Otro dispositivo (el movil) crea una conversacion.
                async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", headers=AUTH) as phone:
                    created = (await phone.post("/api/conversations", json={"title": "movil"})).json()
                async for line in lines:
                    if line.startswith("data: "):
                        events.append(json.loads(line[6:]))
                        break
            assert events == [{"type": "conversation.created", "conversation_id": created["id"]}]
    finally:
        server.should_exit = True
        await serving


async def test_events_endpoint_requires_token(make_runtime):
    runtime = await make_runtime()
    app = create_app(runtime, token=TOKEN)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as c:
        assert (await c.get("/api/events")).status_code == 401
