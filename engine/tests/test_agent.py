from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from yarbis.core.events import (
    MessageCompleted,
    PermissionRequested,
    RunFinished,
    TextDelta,
    ToolCallFinished,
)
from yarbis.core.messages import Message
from yarbis.core.run_manager import ConversationBusyError
from yarbis.permissions import Mode
from yarbis.providers.base import ModelRequest, PTextDelta, PToolCall
from yarbis.providers.fake import FakeProvider


async def drain(runtime, run_id, after: int = 0):
    return [event async for _, event in runtime.runs.subscribe(run_id, after)]


async def test_tool_loop_end_to_end(make_runtime, workspace: Path):
    (workspace / "nota.txt").write_text("secreto 42")
    provider = FakeProvider(
        [
            [PTextDelta(text="Leo. "), PToolCall(id="t1", name="read_file", input={"path": "nota.txt"})],
            [PTextDelta(text="Dice 42.")],
        ]
    )
    runtime = await make_runtime(provider)
    conv = await runtime.store.create_conversation()
    run_id = await runtime.runs.start(conv.id, Message.user("¿que dice nota.txt?"))
    events = await drain(runtime, run_id)

    assert isinstance(events[-1], RunFinished) and events[-1].stop_reason == "end_turn"
    assert "".join(e.text for e in events if isinstance(e, TextDelta)) == "Leo. Dice 42."
    finished = next(e for e in events if isinstance(e, ToolCallFinished))
    assert "secreto 42" in finished.output and not finished.is_error

    # El segundo turno del modelo vio el resultado de la herramienta.
    second: ModelRequest = provider.requests[1]
    assert second.messages[-1].tool_results[0].content.endswith("secreto 42")
    assert {t.name for t in second.tools} >= {"read_file", "shell"}

    # Todo quedo persistido: usuario, asistente+tool, resultado, asistente.
    stored = await runtime.store.load_messages(conv.id)
    assert [m.role for m in stored] == ["user", "assistant", "user", "assistant"]
    assert stored[-1].text == "Dice 42."
    assert await runtime.store.verify_audit_chain()
    assert (await runtime.store.audit_entries())[0].payload["tool"] == "read_file"


async def test_history_is_sent_on_next_run(make_runtime):
    provider = FakeProvider()
    runtime = await make_runtime(provider)
    conv = await runtime.store.create_conversation()
    await drain(runtime, await runtime.runs.start(conv.id, Message.user("uno")))
    await drain(runtime, await runtime.runs.start(conv.id, Message.user("dos")))
    texts = [m.text for m in provider.requests[1].messages]
    assert texts == ["uno", "eco: uno", "dos"]


async def test_permission_flow_through_run_manager(make_runtime, workspace: Path):
    provider = FakeProvider(
        [
            [PToolCall(id="w", name="write_file", input={"path": "out.txt", "content": "hola"})],
            [PTextDelta(text="hecho")],
        ]
    )
    runtime = await make_runtime(provider, mode=Mode.ASK)
    conv = await runtime.store.create_conversation()
    run_id = await runtime.runs.start(conv.id, Message.user("escribe"))

    seen = []
    async for _, event in runtime.runs.subscribe(run_id):
        seen.append(event)
        if isinstance(event, PermissionRequested):
            assert runtime.runs.pending_permissions(run_id)[0].request_id == event.request_id
            assert runtime.runs.resolve_permission(run_id, event.request_id, allowed=True)
    assert (workspace / "out.txt").read_text() == "hola"
    assert isinstance(seen[-1], RunFinished)


async def test_cancel_and_busy_conversation(make_runtime):
    provider = FakeProvider(lambda _req: [PTextDelta(text=str(i)) for i in range(100)], delay=0.02)
    runtime = await make_runtime(provider)
    conv = await runtime.store.create_conversation()
    run_id = await runtime.runs.start(conv.id, Message.user("larga"))
    with pytest.raises(ConversationBusyError):
        await runtime.runs.start(conv.id, Message.user("otra"))
    await asyncio.sleep(0.1)
    assert await runtime.runs.cancel(run_id)
    events = await drain(runtime, run_id)
    assert events[-1].type == "run.cancelled"
    assert runtime.runs.idle


async def test_subscribe_replays_after_seq(make_runtime):
    runtime = await make_runtime(FakeProvider())
    conv = await runtime.store.create_conversation()
    run_id = await runtime.runs.start(conv.id, Message.user("hola"))
    full = [item async for item in runtime.runs.subscribe(run_id)]
    tail = [item async for item in runtime.runs.subscribe(run_id, after=full[1][0])]
    assert tail == full[2:]


async def test_provider_failure_becomes_run_failed(make_runtime):
    def broken(_req):
        raise RuntimeError("sin red")

    runtime = await make_runtime(FakeProvider(broken))
    conv = await runtime.store.create_conversation()
    events = await drain(runtime, await runtime.runs.start(conv.id, Message.user("x")))
    assert events[-1].type == "run.failed" and "sin red" in events[-1].error


async def test_max_turns_stops_tool_loops(make_runtime):
    provider = FakeProvider(lambda _req: [PToolCall(id="l", name="list_dir", input={})])
    runtime = await make_runtime(provider)
    runtime.settings.max_turns = 3
    conv = await runtime.store.create_conversation()
    events = await drain(runtime, await runtime.runs.start(conv.id, Message.user("bucle")))
    assert events[-1].stop_reason == "max_turns"
    assert sum(isinstance(e, MessageCompleted) for e in events) == 6
