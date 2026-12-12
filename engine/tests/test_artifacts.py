"""F4: artefactos versionados."""

from __future__ import annotations

import json

import httpx

from yarbis.api.app import create_app
from yarbis.core.events import ArtifactUpdated
from yarbis.core.messages import Message
from yarbis.providers.base import ModelRequest, PTextDelta, PToolCall
from yarbis.providers.fake import FakeProvider


async def test_artifact_create_update_rewrite(make_runtime):
    steps = [
        {"command": "create", "kind": "html", "title": "Hola", "content": "<h1>Hola</h1>"},
        {"command": "update", "old_str": "Hola</h1>", "new_str": "Adios</h1>"},
        {"command": "update", "old_str": "no existe", "new_str": "x"},
        {"command": "rewrite", "content": "<p>nuevo</p>", "title": "Nuevo"},
    ]
    state = {"i": 0, "id": None}

    def script(request: ModelRequest):
        last = request.messages[-1]
        if last.tool_results and state["id"] is None:
            state["id"] = json.loads(last.tool_results[0].content)["id"]
        if state["i"] >= len(steps):
            return [PTextDelta(text="listo")]
        args = dict(steps[state["i"]])
        if args["command"] != "create":
            args["id"] = state["id"]
        state["i"] += 1
        return [PToolCall(id=f"t{state['i']}", name="artifact", input=args)]

    runtime = await make_runtime(FakeProvider(script))
    conv = await runtime.store.create_conversation()
    run_id = await runtime.runs.start(conv.id, Message.user("haz una pagina"))
    events = [e async for _, e in runtime.runs.subscribe(run_id, 0)]
    updates = [e for e in events if isinstance(e, ArtifactUpdated)]
    assert [u.version for u in updates] == [1, 2, 3]
    results = {r.tool_use_id: r for m in await runtime.store.load_messages(conv.id) for r in m.tool_results}
    assert results["t3"].is_error and "0 veces" in results["t3"].content

    [info] = await runtime.store.list_artifacts(conv.id)
    assert info.version == 3 and info.title == "Nuevo" and info.kind == "html"
    v2 = await runtime.store.get_artifact(info.id, 2)
    assert v2 is not None and v2.content == "<h1>Adios</h1>" and v2.versions == [1, 2, 3]
    latest = await runtime.store.get_artifact(info.id)
    assert latest is not None and latest.content == "<p>nuevo</p>"


async def test_artifact_is_scoped_to_its_conversation(make_runtime):
    runtime = await make_runtime()
    a = await runtime.store.create_conversation()
    b = await runtime.store.create_conversation()
    saved = await runtime.store.save_artifact(
        conversation_id=a.id, content="x", title="T", kind="code:python"
    )
    assert saved.kind == "code:python"

    def script(request: ModelRequest):
        if request.messages[-1].tool_results:
            return [PTextDelta(text=request.messages[-1].tool_results[0].content)]
        args = {"command": "rewrite", "id": saved.id, "content": "robado"}
        return [PToolCall(id="r", name="artifact", input=args)]

    runtime.overrides.provider = FakeProvider(script)
    run_id = await runtime.runs.start(b.id, Message.user("x"))
    await runtime.runs.wait(run_id)
    assert "No existe" in (await runtime.store.load_messages(b.id))[-1].text
    still = await runtime.store.get_artifact(saved.id)
    assert still is not None and still.content == "x"


async def test_artifacts_api(make_runtime):
    runtime = await make_runtime()
    conv = await runtime.store.create_conversation()
    saved = await runtime.store.save_artifact(
        conversation_id=conv.id, content="# Doc", title="Doc", kind="markdown"
    )
    await runtime.store.save_artifact(conversation_id=conv.id, artifact_id=saved.id, content="# Doc v2")
    app = create_app(runtime, token="t")
    headers = {"Authorization": "Bearer t"}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
    ) as http:
        listed = (await http.get(f"/api/conversations/{conv.id}/artifacts", headers=headers)).json()
        assert [(a["title"], a["version"]) for a in listed] == [("Doc", 2)]
        first = (await http.get(f"/api/artifacts/{saved.id}?version=1", headers=headers)).json()
        assert first["content"] == "# Doc" and first["versions"] == [1, 2]
        assert (await http.get("/api/artifacts/nope", headers=headers)).status_code == 404
