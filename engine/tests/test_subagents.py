from __future__ import annotations

import asyncio
from pathlib import Path

from yarbis.agents import MAX_DEPTH, load_agent_types, parse_agent_file
from yarbis.core.events import PermissionRequested, SubagentEvent
from yarbis.core.messages import Message
from yarbis.permissions import Mode
from yarbis.providers.base import ModelRequest, PTextDelta, PToolCall
from yarbis.providers.fake import FakeProvider


def is_child(request: ModelRequest) -> bool:
    return "subagente" in request.system


def tool_names(request: ModelRequest) -> set[str]:
    return {t.name for t in request.tools}


async def run(runtime, text: str):
    conv = await runtime.store.create_conversation()
    run_id = await runtime.runs.start(conv.id, Message.user(text))
    events = [e async for _, e in runtime.runs.subscribe(run_id, 0)]
    return conv, run_id, events


def results(messages: list[Message]) -> dict[str, str]:
    return {r.tool_use_id: r.content for m in messages for r in m.tool_results}


def test_agent_types_builtin_and_user(tmp_path: Path):
    user = tmp_path / "agents"
    user.mkdir()
    (user / "reviewer.md").write_text(
        "---\nname: reviewer\ndescription: Revisa\ntools: read_file\n---\nRevisa.\n"
    )
    types = load_agent_types(user)
    assert {"general", "explorer", "coder", "researcher", "reviewer"} <= set(types)
    assert types["explorer"].tools is not None and "write_file" not in types["explorer"].tools
    assert types["general"].tools is None
    assert parse_agent_file("sin cabecera", "x").prompt == "sin cabecera"


async def test_spawn_returns_child_result_and_restricts_tools(make_runtime, workspace: Path):
    (workspace / "a.txt").write_text("contenido A")
    seen_child_tools: list[set[str]] = []

    def script(request: ModelRequest):
        last = request.messages[-1]
        if is_child(request):
            seen_child_tools.append(tool_names(request))
            if not last.tool_results:
                return [PToolCall(id="r", name="read_file", input={"path": "a.txt"})]
            return [PTextDelta(text="El archivo dice: contenido A")]
        if last.tool_results:
            return [PTextDelta(text="Listo.")]
        return [PToolCall(id="s", name="spawn_agent", input={"task": "lee a.txt", "agent_type": "explorer"})]

    runtime = await make_runtime(FakeProvider(script))
    conv, _, events = await run(runtime, "delega")
    assert results(await runtime.store.load_messages(conv.id))["s"] == "El archivo dice: contenido A"
    # explorer: solo lectura y sin poder crear mas subagentes de escritura.
    assert "write_file" not in seen_child_tools[0] and "read_file" in seen_child_tools[0]
    sub = [e for e in events if isinstance(e, SubagentEvent)]
    kinds = [e.event["type"] for e in sub]
    assert kinds[0] == "subagent.started" and kinds[-1] == "subagent.finished"
    assert "tool.call.finished" in kinds


async def test_child_permissions_go_through_parent_approver(make_runtime, workspace: Path):
    def script(request: ModelRequest):
        last = request.messages[-1]
        if is_child(request):
            if not last.tool_results:
                return [PToolCall(id="w", name="write_file", input={"path": "x.txt", "content": "1"})]
            return [PTextDelta(text=last.tool_results[0].content)]
        if last.tool_results:
            return [PTextDelta(text="fin")]
        return [PToolCall(id="s", name="spawn_agent", input={"task": "escribe", "agent_type": "coder"})]

    runtime = await make_runtime(FakeProvider(script), mode=Mode.ASK)
    conv = await runtime.store.create_conversation()
    run_id = await runtime.runs.start(conv.id, Message.user("x"))

    async def deny_when_asked():
        for _ in range(300):
            pending = runtime.runs.pending_permissions(run_id)
            if pending:
                runtime.runs.resolve_permission(run_id, pending[0].request_id, allowed=False)
                return pending[0]
            await asyncio.sleep(0.01)
        raise AssertionError("no se pidio permiso")

    request = await deny_when_asked()
    events = [e async for _, e in runtime.runs.subscribe(run_id, 0)]
    # El permiso del hijo llega SIN envolver al padre (la UI lo muestra).
    assert any(isinstance(e, PermissionRequested) and e.request_id == request.request_id for e in events)
    assert not (workspace / "x.txt").exists()
    assert "deneg" in results(await runtime.store.load_messages(conv.id))["s"].lower()


async def test_depth_limit(make_runtime):
    depth_tools: list[set[str]] = []

    def script(request: ModelRequest):
        last = request.messages[-1]
        names = tool_names(request)
        if last.tool_results:
            return [PTextDelta(text=f"nivel listo: {last.tool_results[0].content[:40]}")]
        depth_tools.append(names)
        if "spawn_agent" in names:
            return [PToolCall(id=f"s{len(depth_tools)}", name="spawn_agent", input={"task": "baja un nivel"})]
        return [PTextDelta(text="hoja")]

    runtime = await make_runtime(FakeProvider(script))
    await run(runtime, "recursion")
    # padre (0) -> hijo (1) -> nieto (2, sin spawn_agent)
    assert len(depth_tools) == MAX_DEPTH + 1
    assert "spawn_agent" in depth_tools[0] and "spawn_agent" in depth_tools[1]
    assert "spawn_agent" not in depth_tools[2]


async def test_background_agents_in_parallel_and_wait(make_runtime):
    started: list[float] = []

    def script(request: ModelRequest):
        last = request.messages[-1]
        if is_child(request):
            started.append(asyncio.get_running_loop().time())
            return [PTextDelta(text=f"hecho: {last.text}")]
        if not last.tool_results:
            return [
                PToolCall(id="a", name="spawn_agent", input={"task": "tarea A", "background": True}),
                PToolCall(id="b", name="spawn_agent", input={"task": "tarea B", "background": True}),
            ]
        if any(r.tool_use_id == "w" for r in last.tool_results):
            return [PTextDelta(text="todo listo")]
        ids = [r.content.removeprefix("Lanzado ") for r in last.tool_results]
        return [PToolCall(id="w", name="wait_agents", input={"agent_ids": ids, "max_wait": 30})]

    runtime = await make_runtime(FakeProvider(script, delay=0.05))
    conv, _, _ = await run(runtime, "paralelo")
    waited = results(await runtime.store.load_messages(conv.id))["w"]
    assert "hecho: tarea A" in waited and "hecho: tarea B" in waited
    assert len(started) == 2 and abs(started[0] - started[1]) < 0.5  # en paralelo


async def test_background_agents_cancelled_when_run_ends(make_runtime):
    child_started = asyncio.Event()

    def script(request: ModelRequest):
        if is_child(request):
            child_started.set()
            return [PTextDelta(text=".") for _ in range(400)]  # largo: ~8 s
        if not request.messages[-1].tool_results:
            return [PToolCall(id="a", name="spawn_agent", input={"task": "larga", "background": True})]
        return [PTextDelta(text="me voy sin esperar")]

    runtime = await make_runtime(FakeProvider(script, delay=0.02))
    _, run_id, events = await run(runtime, "x")
    await asyncio.wait_for(runtime.runs.wait(run_id), 3)  # no espera los ~8 s del hijo
    finished = [e for e in events if isinstance(e, SubagentEvent) and e.event["type"] == "subagent.finished"]
    assert child_started.is_set() and finished == []
    assert runtime.runs.idle  # el hijo no deja la ejecucion colgada
