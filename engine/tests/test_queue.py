"""Escribir a Yarbis mientras trabaja: cola, entrega entre pasos, enviar ya y detener."""

from __future__ import annotations

import asyncio

import httpx

from yarbis.api.app import create_app
from yarbis.core.messages import (
    INTERRUPTED,
    Message,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    repair_history,
)
from yarbis.providers.base import PTextDelta, PToolCall
from yarbis.providers.fake import FakeProvider

TOKEN = "t0k3n"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def texts(messages: list[Message]) -> list[str]:
    return [m.text for m in messages if m.role == "user" and m.text]


async def drain(runtime, run_id):
    return [e async for _, e in runtime.runs.subscribe(run_id)]


async def until(condition):
    async with asyncio.timeout(5):
        while not condition():  # noqa: ASYNC110
            await asyncio.sleep(0.005)


def valid(messages: list[Message]) -> bool:
    """Cada tool_use tiene su resultado en el mensaje siguiente."""
    for i, m in enumerate(messages):
        if m.tool_uses:
            after = messages[i + 1].tool_results if i + 1 < len(messages) else []
            if {r.tool_use_id for r in after} != {c.id for c in m.tool_uses}:
                return False
    return True


async def test_message_arrives_between_tools_and_answer(make_runtime):
    def script(req):
        if req.messages[-1].text == "mejor en rojo":
            return [PTextDelta(text="vale, rojo")]
        return [PTextDelta(text="miro"), PToolCall(id="l", name="list_dir", input={})]

    provider = FakeProvider(script, delay=0.02)
    runtime = await make_runtime(provider)
    conv = await runtime.store.create_conversation()
    run_id, queued = await runtime.runs.submit(conv.id, Message.user("pintalo"))
    assert queued is None
    same, queued = await runtime.runs.submit(conv.id, Message.user("mejor en rojo"))
    assert same == run_id and queued
    events = await drain(runtime, run_id)
    kinds = [e.type for e in events]
    assert (
        kinds.index("message.queued") < kinds.index("tool.call.finished") < kinds.index("message.delivered")
    )
    assert events[-1].type == "run.finished"
    saved = await runtime.store.load_messages(conv.id)
    assert [m.role for m in saved] == ["user", "assistant", "user", "user", "assistant"]
    assert valid(saved) and saved[-1].text == "vale, rojo"
    assert texts(provider.requests[-1].messages) == ["pintalo", "mejor en rojo"]


async def test_messages_at_the_end_continue_in_order(make_runtime):
    provider = FakeProvider(delay=0.02)
    runtime = await make_runtime(provider)
    conv = await runtime.store.create_conversation()
    run_id, _ = await runtime.runs.submit(conv.id, Message.user("uno"))
    await runtime.runs.submit(conv.id, Message.user("dos"))
    await runtime.runs.submit(conv.id, Message.user("tres"))
    await drain(runtime, run_id)
    saved = await runtime.store.load_messages(conv.id)
    assert [m.text for m in saved] == ["uno", "eco: uno", "dos", "tres", "eco: tres"]


async def test_last_instant_message_is_never_lost(make_runtime):
    """Se manda en cada momento del final, incluido mientras se cierra la ejecucion."""
    runtime = await make_runtime(FakeProvider())
    for ticks in range(0, 40, 3):
        conv = await runtime.store.create_conversation()
        run_id, _ = await runtime.runs.submit(conv.id, Message.user("a"))
        for _ in range(ticks):
            await asyncio.sleep(0)
        second, _ = await runtime.runs.submit(conv.id, Message.user("b"))
        await runtime.runs.wait(run_id)
        await runtime.runs.wait(second)
        saved = await runtime.store.load_messages(conv.id)
        assert texts(saved) == ["a", "b"] and saved[-1].text == "eco: b", ticks


async def test_turn_budget_restarts_with_a_new_message(make_runtime):
    provider = FakeProvider(lambda _r: [PToolCall(id="l", name="list_dir", input={})], delay=0.02)
    runtime = await make_runtime(provider)
    runtime.settings.max_turns = 2
    conv = await runtime.store.create_conversation()
    run_id, _ = await runtime.runs.submit(conv.id, Message.user("a"))
    await until(lambda: len(provider.requests) == 2)
    await runtime.runs.submit(conv.id, Message.user("sigue"))
    events = await drain(runtime, run_id)
    assert events[-1].stop_reason == "max_turns" and len(provider.requests) == 4


async def test_unqueue_and_cancel_return_messages(make_runtime):
    provider = FakeProvider(lambda _r: [PTextDelta(text=f"{i} ") for i in range(200)], delay=0.01)
    runtime = await make_runtime(provider)
    conv = await runtime.store.create_conversation()
    run_id, _ = await runtime.runs.submit(conv.id, Message.user("larga"))
    _, first = await runtime.runs.submit(conv.id, Message.user("quitame"))
    await runtime.runs.submit(conv.id, Message.user("vuelve"))
    assert await runtime.runs.unqueue(run_id, first)
    assert not await runtime.runs.unqueue(run_id, first)
    await until(lambda: any(e.type == "text.delta" for _, e in runtime.runs.get(run_id).events))
    # Dos pulsaciones seguidas de Detener no estropean el cierre.
    assert await asyncio.gather(runtime.runs.cancel(run_id), runtime.runs.cancel(run_id)) == [True, True]
    events = await drain(runtime, run_id)
    assert [e.reason for e in events if e.type == "message.unqueued"] == ["removed", "returned"]
    assert events[-1].type == "run.cancelled"
    saved = await runtime.store.load_messages(conv.id)
    assert texts(saved) == ["larga"]
    assert saved[-1].role == "assistant" and saved[-1].text.startswith("0 ")  # lo ya leido se conserva


async def test_failure_returns_messages(make_runtime):
    def script(_req):
        raise RuntimeError("sin red")

    runtime = await make_runtime(FakeProvider(script))
    conv = await runtime.store.create_conversation()
    run_id, _ = await runtime.runs.submit(conv.id, Message.user("a"))
    await runtime.runs.submit(conv.id, Message.user("b"))
    events = await drain(runtime, run_id)
    assert [e.type for e in events[-2:]] == ["message.unqueued", "run.failed"]
    assert events[-2].reason == "returned"


async def test_send_now_interrupts_tool_and_keeps_history_valid(make_runtime):
    def script(req):
        if req.messages[-1].text:
            if req.messages[-1].text == "para":
                return [PTextDelta(text="parado")]
            return [
                PToolCall(id="ok", name="list_dir", input={}),
                PToolCall(id="w", name="write_file", input={"path": "a.txt", "content": "x"}),
            ]
        return [PTextDelta(text="fin")]

    provider = FakeProvider(script)
    runtime = await make_runtime(provider)
    conv = await runtime.store.create_conversation()
    run_id, _ = await runtime.runs.submit(conv.id, Message.user("escribe"))
    await until(lambda: runtime.runs.pending_permissions(run_id))
    assert await runtime.runs.send_queue_now(run_id) is None  # sin nada en espera no detiene nada
    assert not runtime.runs.get(run_id).finished
    await runtime.runs.submit(conv.id, Message.user("espera"))
    await runtime.runs.submit(conv.id, Message.user("para"))
    second = await runtime.runs.send_queue_now(run_id)
    assert second and second != run_id
    await runtime.runs.wait(second)
    saved = await runtime.store.load_messages(conv.id)
    assert texts(saved) == ["escribe", "espera", "para"] and saved[-1].text == "parado"
    assert valid(saved) and valid(provider.requests[-1].messages)
    results = {r.tool_use_id: r for m in saved for r in m.tool_results}
    assert not results["ok"].is_error  # la que si termino conserva su resultado
    assert results["w"].content == INTERRUPTED


async def test_unattended_run_gets_its_own_turn_afterwards(make_runtime):
    provider = FakeProvider(delay=0.02)
    runtime = await make_runtime(provider)
    conv = await runtime.store.create_conversation()
    run_id = await runtime.runs.start(conv.id, Message.user("seguimiento"), mode="proactive")
    moved: list[str] = []
    await runtime.runs.submit(conv.id, Message.user("hola"), on_moved=moved.append)
    events = await drain(runtime, run_id)
    assert "message.delivered" not in [e.type for e in events]
    assert next(e for e in events if e.type == "message.unqueued").reason == "moved"
    await until(lambda: moved)
    assert moved[0] != run_id and runtime.runs.get(moved[0]).mode is None
    await runtime.runs.wait(moved[0])
    # Un seguimiento sin novedades se borra: lo que escribiste se queda.
    await runtime.store.delete_run_messages(conv.id, run_id)
    assert texts(await runtime.store.load_messages(conv.id)) == ["hola"]


def test_repair_history():
    call = Message(role="assistant", content=[ToolUseBlock(id="1", name="a"), ToolUseBlock(id="2", name="b")])
    done = Message(role="user", content=[ToolResultBlock(tool_use_id="1", content="ok"), TextBlock(text="x")])
    for history in (
        [call],
        [call, Message.user("sigue")],
        [call, done],
        [call, Message.assistant("y"), call],
    ):
        assert valid(repair_history(history))
    partial = repair_history([call, done])
    assert len(partial) == 2 and partial[1].text == "x" and partial[1].tool_results[0].content == "ok"
    whole = [Message.user("a"), Message.assistant("b")]
    assert repair_history(whole) == whole


async def test_queue_over_http(make_runtime):
    provider = FakeProvider(lambda _r: [PTextDelta(text=".") for _ in range(300)], delay=0.01)
    runtime = await make_runtime(provider)
    app = create_app(runtime, token=TOKEN)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1", headers=AUTH) as http:
        conv = await runtime.store.create_conversation()
        url = f"/api/conversations/{conv.id}"
        first = (await http.post(f"{url}/messages", json={"text": "a"})).json()
        assert first["queued_id"] is None
        run = first["run_id"]
        second = (await http.post(f"{url}/messages", json={"text": "b"})).json()
        assert second["run_id"] == run and second["queued_id"]
        detail = (await http.get(url)).json()
        assert detail["active_run_id"] == run and detail["active_run_base"] == 1
        assert (await http.delete(f"/api/runs/{run}/queue/{second['queued_id']}")).status_code == 204
        assert (await http.delete(f"/api/runs/{run}/queue/{second['queued_id']}")).status_code == 404
        assert (await http.post(f"/api/runs/{run}/queue/now")).status_code == 404
        await until(lambda: any(e.type == "text.delta" for _, e in runtime.runs.get(run).events))
        await http.post(f"{url}/messages", json={"text": "c"})
        now = await http.post(f"/api/runs/{run}/queue/now")
        assert now.status_code == 202 and now.json()["run_id"] != run
        detail = (await http.get(url)).json()
        assert detail["active_run_base"] == len(detail["messages"]) == 3  # a, lo parcial y c
        await http.post(f"/api/runs/{now.json()['run_id']}/cancel")


async def test_writing_during_a_silent_followup_starts_clean(make_runtime):
    """Lo que escribes no arranca con los mensajes del seguimiento a medio borrar."""
    from datetime import UTC, datetime, timedelta

    from yarbis.followups import SILENT

    def script(request):
        last = next(m.text for m in reversed(request.messages) if m.role == "user" and m.text)
        return [PTextDelta(text="eco" if last == "hola" else SILENT)]

    runtime = await make_runtime(FakeProvider(script, delay=0.05))
    conv = await runtime.store.create_conversation()
    await runtime.store.append_message(conv.id, Message.user("vigila"))
    await runtime.store.append_message(conv.id, Message.assistant("Vale."))
    due = datetime.now(UTC) - timedelta(minutes=1)
    info = await runtime.store.add_followup(conv.id, "mira", "check", due)
    [run_id] = await runtime.scheduler.tick()
    moved: list[str] = []
    await runtime.runs.submit(conv.id, Message.user("hola"), on_moved=moved.append)
    await until(lambda: moved)
    assert runtime.runs.get(moved[0]).base_count == 3
    await runtime.runs.wait(moved[0])
    await runtime.scheduler.settle()
    assert runtime.runs.get(run_id).status == "finished"
    saved = await runtime.store.load_messages(conv.id)
    assert [m.text for m in saved] == ["vigila", "Vale.", "hola", "eco"]
    done = await runtime.store.get_followup(info.id)
    assert done is not None and done.last_result == "silent"
