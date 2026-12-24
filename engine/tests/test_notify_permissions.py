"""«Permitir siempre» persistente, avisos de conversaciones desatendidas y renombrar."""

from __future__ import annotations

import asyncio
import time

import httpx
import pytest

from yarbis.api.app import create_app
from yarbis.core.events import PermissionRequested
from yarbis.core.messages import Message
from yarbis.permissions import Mode, Rule
from yarbis.providers.base import ModelRequest, PTextDelta, PToolCall
from yarbis.providers.fake import FakeProvider

TOKEN = "t0k3n"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def writer(request: ModelRequest):
    if request.messages[-1].tool_results:
        return [PTextDelta(text="Hecho.")]
    return [PToolCall(id="w", name="write_file", input={"path": "a.txt", "content": "x"})]


async def run_answering(runtime, conv_id: str, *, allowed: bool, remember: bool) -> list[PermissionRequested]:
    run_id = await runtime.runs.start(conv_id, Message.user("escribe"))
    asked: list[PermissionRequested] = []
    async for _, event in runtime.runs.subscribe(run_id, 0):
        if isinstance(event, PermissionRequested):
            asked.append(event)
            runtime.runs.resolve_permission(run_id, event.request_id, allowed=allowed, remember=remember)
    await runtime.runs.wait(run_id)
    return asked


class TestRememberedRules:
    def test_exact_rule_escapes_wildcards(self):
        rule = Rule.exact("allow", "shell", "ls *.txt")
        assert rule is not None and str(rule) == "shell(ls [*].txt)"
        reparsed = Rule.parse("allow", str(rule))
        assert reparsed.matches("shell", "ls *.txt")
        assert not reparsed.matches("shell", "ls secreto.txt")
        assert Rule.exact("allow", "shell", "echo a\nrm -rf x") is None
        assert str(Rule.exact("allow", "web_search", None)) == "web_search"

    async def test_allow_always_persists_across_runs(self, make_runtime):
        runtime = await make_runtime(FakeProvider(writer))
        conv = await runtime.store.create_conversation()
        first = await run_answering(runtime, conv.id, allowed=True, remember=True)
        assert [a.remember_rule for a in first] == ["write_file(a.txt)"]
        assert runtime.settings.permissions.allow == ["write_file(a.txt)"]
        stored = await runtime.store.get_setting("settings")
        assert stored["permissions"]["allow"] == ["write_file(a.txt)"]

        # Siguiente ejecucion (politica nueva): ya no pregunta.
        assert await run_answering(runtime, conv.id, allowed=False, remember=False) == []
        # Y no se duplica.
        await runtime.remember_permission(Rule.parse("allow", "write_file(a.txt)"))
        assert runtime.settings.permissions.allow == ["write_file(a.txt)"]

    async def test_allow_once_is_not_saved(self, make_runtime):
        runtime = await make_runtime(FakeProvider(writer))
        conv = await runtime.store.create_conversation()
        assert len(await run_answering(runtime, conv.id, allowed=True, remember=False)) == 1
        assert runtime.settings.permissions.allow == []


class TestAppNotifications:
    async def test_unwatched_conversation_notifies_and_watched_does_not(self, make_runtime):
        runtime = await make_runtime(FakeProvider(writer))
        conv = await runtime.store.create_conversation("Informe")
        await run_answering(runtime, conv.id, allowed=True, remember=False)
        kinds = [(n.kind, n.read) for n in await runtime.store.list_notifications()]
        # La respuesta (sin leer) y la aprobacion, ya leida porque se respondio.
        assert kinds == [("reply", False), ("approval", True)]

        await runtime.store.clear_notifications()
        runtime.notifier.poll = 0.01
        runtime.notifier.presence.update("ventana-1", conv.id, visible=True)
        await run_answering(runtime, conv.id, allowed=True, remember=False)
        # Sigue delante (llega su latido): ni la respuesta ni el permiso respondido avisan.
        runtime.notifier.presence.update("ventana-1", conv.id, visible=True)
        await runtime.notifier.settle()
        assert await runtime.store.list_notifications() == []

        # Mirando otra conversacion (o la ventana oculta) vuelve a avisar.
        runtime.notifier.presence.update("ventana-1", "otra", visible=True)
        await run_answering(runtime, conv.id, allowed=True, remember=False)
        assert {n.kind for n in await runtime.store.list_notifications()} == {"reply", "approval"}

    async def test_stale_presence_still_notifies_pending_approval(self, make_runtime):
        """Saliste de la app (iOS la congela sin avisar): el permiso pendiente si avisa."""
        runtime = await make_runtime(FakeProvider(writer))
        runtime.notifier.poll = 0.01
        runtime.notifier.presence.ttl = 1.0  # holgura para un equipo cargado
        conv = await runtime.store.create_conversation("Informe")
        runtime.notifier.presence.update("iphone", conv.id, visible=True)
        run_id = await runtime.runs.start(conv.id, Message.user("escribe"))
        async for _, event in runtime.runs.subscribe(run_id, 0):
            if isinstance(event, PermissionRequested):
                break
        assert await runtime.store.list_notifications() == []  # aun parece que miras
        for _ in range(100):
            if await runtime.store.list_notifications():
                break
            await asyncio.sleep(0.02)
        assert [(n.kind, n.read) for n in await runtime.store.list_notifications()] == [("approval", False)]
        runtime.runs.resolve_permission(run_id, event.request_id, allowed=True, remember=False)
        await runtime.runs.wait(run_id)
        await runtime.notifier.settle()
        # Respondido: el aviso queda leido. La respuesta tambien avisa (ya no hay nadie).
        assert sorted((n.kind, n.read) for n in await runtime.store.list_notifications()) == [
            ("approval", True),
            ("reply", False),
        ]

    async def test_leaving_the_conversation_releases_the_reply(self, make_runtime):
        runtime = await make_runtime(FakeProvider(writer))
        runtime.notifier.poll = 0.01
        conv = await runtime.store.create_conversation()
        runtime.notifier.presence.update("ventana-1", conv.id, visible=True)
        await run_answering(runtime, conv.id, allowed=True, remember=False)
        runtime.notifier.presence.update("ventana-1", conv.id, visible=False)
        await runtime.notifier.settle()
        assert [n.kind for n in await runtime.store.list_notifications()] == ["reply"]

    async def test_answered_approval_while_watching_never_notifies(self, make_runtime):
        runtime = await make_runtime(FakeProvider(writer))
        runtime.notifier.poll = 0.05
        conv = await runtime.store.create_conversation()
        runtime.notifier.presence.update("ventana-1", conv.id, visible=True)
        run_id = await runtime.runs.start(conv.id, Message.user("escribe"))
        async for _, event in runtime.runs.subscribe(run_id, 0):
            if isinstance(event, PermissionRequested):
                runtime.runs.resolve_permission(run_id, event.request_id, allowed=True, remember=False)
        await runtime.runs.wait(run_id)
        runtime.notifier.presence.update("ventana-1", None, visible=False)
        await runtime.notifier.settle()
        # Solo la respuesta (te fuiste antes del latido); el permiso ya estaba respondido.
        assert [n.kind for n in await runtime.store.list_notifications()] == ["reply"]

    async def test_voice_replies_do_not_notify(self, make_runtime):
        """«Oye Yarbis» con la ventana en la bandeja: la respuesta ya se oyo en voz alta."""
        runtime = await make_runtime(FakeProvider(writer))
        conv = await runtime.store.create_conversation("Manos libres")
        run_id = await runtime.runs.start(conv.id, Message.user("escribe"), voice=True)
        async for _, event in runtime.runs.subscribe(run_id, 0):
            if isinstance(event, PermissionRequested):
                runtime.runs.resolve_permission(run_id, event.request_id, allowed=True, remember=False)
        await runtime.runs.wait(run_id)
        # El permiso si avisa (se puede responder desde el aviso); la respuesta no.
        assert [n.kind for n in await runtime.store.list_notifications()] == ["approval"]

    async def test_setting_disables_app_notifications(self, make_runtime):
        runtime = await make_runtime(FakeProvider(writer))
        runtime.settings.proactive.notify_app_runs = False
        conv = await runtime.store.create_conversation()
        await run_answering(runtime, conv.id, allowed=True, remember=False)
        assert await runtime.store.list_notifications() == []

    def test_presence_expires(self):
        from yarbis.proactive import Presence

        presence = Presence(ttl=0)
        presence.update("a", "c1", visible=True)
        assert not presence.watching("c1")
        presence = Presence()
        presence.update("a", "c1", visible=True)
        assert presence.watching("c1")
        presence.update("a", "c1", visible=False)
        assert not presence.watching("c1")
        # «since»: solo cuenta un latido posterior.
        presence.update("a", "c1", visible=True)
        mark = time.monotonic()
        assert presence.watching("c1") and not presence.watching("c1", since=mark)
        time.sleep(0.01)
        presence.update("a", "c1", visible=True)
        assert presence.watching("c1", since=mark)


@pytest.fixture
async def api(make_runtime):
    runtime = await make_runtime(FakeProvider(writer), mode=Mode.ASK)
    app = create_app(runtime, token=TOKEN)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000", headers=AUTH
    ) as client:
        yield runtime, client


class TestApi:
    async def test_rename_cleans_and_rejects_empty(self, api):
        _, client = api
        conv = (await client.post("/api/conversations", json={})).json()
        renamed = await client.patch(f"/api/conversations/{conv['id']}", json={"title": "  Plan   de viaje "})
        assert renamed.status_code == 200 and renamed.json()["title"] == "Plan de viaje"
        assert (
            await client.patch(f"/api/conversations/{conv['id']}", json={"title": "   "})
        ).status_code == 422
        assert (
            await client.patch(f"/api/conversations/{conv['id']}", json={"title": "x" * 201})
        ).status_code == 422

    async def test_move_to_project(self, api):
        _, client = api
        project = (await client.post("/api/projects", json={"name": "Casa"})).json()
        conv = (await client.post("/api/conversations", json={})).json()
        moved = await client.patch(f"/api/conversations/{conv['id']}", json={"project_id": project["id"]})
        assert moved.json()["settings"]["project_id"] == project["id"]
        listed = await client.get("/api/conversations", params={"project_id": project["id"]})
        assert [c["id"] for c in listed.json()] == [conv["id"]]

    async def test_presence_marks_read_and_clear(self, api):
        runtime, client = api
        conv = await runtime.store.create_conversation()
        await runtime.store.add_notification("reply", "t", "b", conversation_id=conv.id)
        await runtime.store.add_notification("reply", "t", "b", conversation_id="otra")
        response = await client.post(
            "/api/presence", json={"client_id": "ventana-abc", "conversation_id": conv.id, "visible": True}
        )
        assert response.status_code == 204
        assert runtime.notifier.presence.watching(conv.id)
        read = {n.conversation_id: n.read for n in await runtime.store.list_notifications()}
        assert read == {conv.id: True, "otra": False}
        assert (await client.delete("/api/notifications")).status_code == 204
        assert await runtime.store.list_notifications() == []


async def test_allow_always_on_a_url_remembers_the_whole_site(workspace):
    from yarbis.core.events import Event
    from yarbis.core.messages import ToolUseBlock
    from yarbis.permissions import PermissionPolicy, Risk, WorkspaceGuard
    from yarbis.tools.base import ToolContext, ToolRegistry, tool
    from yarbis.tools.executor import PermissionAnswer, ToolExecutor

    @tool(risk=Risk.EXTERNAL, subject="url")
    async def fetch(url: str) -> str:
        """Trae una URL."""
        return "ok"

    registry = ToolRegistry()
    registry.register(fetch)
    asked: list[PermissionRequested] = []

    async def approver(request: PermissionRequested) -> PermissionAnswer:
        asked.append(request)
        return PermissionAnswer(allowed=True, remember=True)

    async def emit(_event: Event) -> None:
        pass

    executor = ToolExecutor(registry, PermissionPolicy(mode=Mode.AUTO), approver=approver)
    ctx = ToolContext(workspace=WorkspaceGuard(workspace), run_id="r")
    for n, url in enumerate(["https://example.com/a", "https://example.com/b", "https://otro.com/"]):
        await executor.execute([ToolUseBlock(id=f"f{n}", name="fetch", input={"url": url})], ctx, emit)
    assert [a.remember_rule for a in asked] == ["fetch(https://example.com/*)", "fetch(https://otro.com/*)"]
