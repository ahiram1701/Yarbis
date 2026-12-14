"""Barra lateral: vista previa del ultimo mensaje, fijar conversaciones y aspecto de proyectos."""

import httpx
import pytest

from yarbis.api.app import create_app
from yarbis.core.messages import Message, TextBlock, ToolResultBlock
from yarbis.providers.fake import FakeProvider

TOKEN = "t" * 32
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
async def api(make_runtime):
    runtime = await make_runtime(FakeProvider([]))
    app = create_app(runtime, token=TOKEN)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000", headers=AUTH
    ) as client:
        yield runtime, client


async def test_preview_is_last_text_message(api):
    runtime, client = api
    conv = await runtime.store.create_conversation("Viaje")
    empty = await runtime.store.create_conversation("Vacia")
    store = runtime.store
    await store.append_message(conv.id, Message(role="user", content=[TextBlock(text="hola")]))
    await store.append_message(
        conv.id, Message(role="assistant", content=[TextBlock(text="  Claro,\n\nvamos " + "a" * 200)])
    )
    await store.append_message(
        conv.id, Message(role="user", content=[ToolResultBlock(tool_use_id="x", content="ok")])
    )
    md = await runtime.store.create_conversation("Markdown")
    await store.append_message(
        md.id,
        Message(role="assistant", content=[TextBlock(text="## Hola\n- **uno** y `dos` [web](http://x)")]),
    )
    listed = {c["id"]: c for c in (await client.get("/api/conversations")).json()}
    assert listed[md.id]["preview"] == "Hola uno y dos web"
    preview = listed[conv.id]["preview"]
    assert preview.startswith("Claro, vamos aaa") and preview.endswith("…") and len(preview) <= 90
    assert listed[empty.id]["preview"] == ""
    assert listed[conv.id]["running"] is False


async def test_pin_does_not_reorder(api):
    runtime, client = api
    old = await runtime.store.create_conversation("Antigua")
    await runtime.store.create_conversation("Nueva")
    response = await client.patch(f"/api/conversations/{old.id}", json={"pinned": True})
    assert response.json()["settings"]["pinned"] is True
    order = [c["title"] for c in (await client.get("/api/conversations")).json()]
    assert order == ["Nueva", "Antigua"]


async def test_project_color_and_emoji(api):
    _, client = api
    created = (
        await client.post("/api/projects", json={"name": "Casa", "color": "#ff8800", "emoji": "🏠"})
    ).json()
    assert (created["color"], created["emoji"]) == ("#ff8800", "🏠")
    patched = await client.patch(f"/api/projects/{created['id']}", json={"color": "", "emoji": "🌱"})
    assert (patched.json()["color"], patched.json()["emoji"]) == ("", "🌱")
    bad = await client.post("/api/projects", json={"name": "X", "color": "rojo"})
    assert bad.status_code == 422
