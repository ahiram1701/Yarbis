"""Seguimientos por conversacion: fechas, herramientas, planificador, silencio y API."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from yarbis.api.app import create_app
from yarbis.core.events import PermissionRequested
from yarbis.core.messages import Message
from yarbis.followups import (
    SILENT,
    TRIGGER_PREFIX,
    FollowupError,
    effective_repeat,
    next_due,
    parse_when,
    trigger_text,
    validate,
)
from yarbis.permissions import Mode
from yarbis.providers.base import ModelRequest, PTextDelta, PToolCall
from yarbis.providers.fake import FakeProvider
from yarbis.storage.store import _preview

TOKEN = "t0k3n"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
NOW = datetime(2026, 12, 17, 15, 0, tzinfo=UTC)


def answering(text: str):
    def script(request: ModelRequest):
        return [PTextDelta(text=text)]

    return script


def last_user_text(request: ModelRequest) -> str:
    return next((m.text for m in reversed(request.messages) if m.role == "user" and m.text), "")


async def call_tool(runtime, name: str, args: dict, ctx):
    tool = runtime.tool_registry().get(name)
    assert tool is not None
    return await tool.call(tool.args_model(**args), ctx)


async def past_followup(runtime, conv_id: str, **kwargs):
    return await runtime.store.add_followup(
        conv_id,
        kwargs.pop("instruction", "pregunta como le fue"),
        kwargs.pop("kind", "remind"),
        datetime.now(UTC) - timedelta(minutes=1),
        **kwargs,
    )


class TestDates:
    def test_parse_relative_naive_and_aware(self):
        assert parse_when("+2h", NOW) == NOW + timedelta(hours=2)
        assert parse_when("+30m", NOW) == NOW + timedelta(minutes=30)
        assert parse_when("1d", NOW) == NOW + timedelta(days=1)
        assert parse_when("2026-12-18T09:00:00-06:00") == datetime(2026, 12, 18, 15, 0, tzinfo=UTC)
        assert parse_when("2026-12-18T15:00:00Z") == datetime(2026, 12, 18, 15, 0, tzinfo=UTC)
        naive = parse_when("2026-12-18T09:00")
        assert naive.tzinfo is UTC
        assert naive == datetime(2026, 12, 18, 9, 0).astimezone().astimezone(UTC)
        with pytest.raises(FollowupError):
            parse_when("pasado manana")

    def test_validate_limits(self):
        validate(NOW + timedelta(days=1), repeat_minutes=30, until_at=None, now=NOW)
        with pytest.raises(FollowupError, match="90"):
            validate(NOW + timedelta(days=91), repeat_minutes=None, until_at=None, now=NOW)
        with pytest.raises(FollowupError, match="30"):
            validate(NOW, repeat_minutes=10, until_at=None, now=NOW)
        with pytest.raises(FollowupError, match="anterior"):
            validate(NOW, repeat_minutes=60, until_at=NOW - timedelta(hours=1), now=NOW)
        assert effective_repeat(None, True) == 1440
        assert effective_repeat(None, False) is None
        assert effective_repeat(60, True) == 60

    async def test_next_due_skips_missed_turns_and_stops_at_until(self, make_runtime):
        runtime = await make_runtime()
        conv = await runtime.store.create_conversation()
        info = await runtime.store.add_followup(conv.id, "x", "check", NOW, repeat_minutes=60)
        assert next_due(info, NOW + timedelta(minutes=10)) == NOW + timedelta(hours=1)
        # Equipo apagado 3 h: no recupera las vueltas perdidas.
        assert next_due(info, NOW + timedelta(hours=3, minutes=5)) == NOW + timedelta(hours=4)
        limited = info.model_copy(update={"until_at": NOW + timedelta(minutes=90)})
        assert next_due(limited, NOW + timedelta(hours=1, minutes=5)) is None
        assert next_due(info.model_copy(update={"repeat_minutes": None}), NOW) is None

    def test_trigger_text_by_kind(self):
        base = {"id": 7, "conversation_id": "c", "instruction": "el envio", "due_at": NOW, "created_at": NOW}
        from yarbis.storage import FollowupInfo

        check = trigger_text(FollowupInfo(kind="check", **base))
        assert check.startswith(f"{TRIGGER_PREFIX}7 · revisar] el envio") and SILENT in check
        assert "followup_complete con id=7" in trigger_text(FollowupInfo(kind="continue", **base))
        assert "No uses herramientas" in trigger_text(FollowupInfo(kind="remind", **base))


class TestTools:
    async def test_yarbis_creates_lists_and_respects_limits(self, make_runtime):
        def script(request: ModelRequest):
            if request.messages[-1].tool_results:
                return [PTextDelta(text="Te pregunto manana.")]
            return [
                PToolCall(id="f", name="followup_create", input={"instruction": "como le fue", "when": "+1d"})
            ]

        runtime = await make_runtime(FakeProvider(script))
        conv = await runtime.store.create_conversation()
        run_id = await runtime.runs.start(conv.id, Message.user("manana tengo entrevista"))
        await runtime.runs.wait(run_id)
        [info] = await runtime.store.list_followups(conv.id)
        assert (info.created_by, info.kind, info.instruction) == ("yarbis", "remind", "como le fue")
        assert timedelta(hours=23) < info.due_at - datetime.now(UTC) <= timedelta(days=1)

        for _ in range(4):
            await runtime.store.add_followup(conv.id, "otro", "remind", NOW + timedelta(days=1))
        ctx = (await runtime._runner_factory(conv.id, None))[1]  # type: ignore[arg-type]
        ctx.conversation_id = conv.id
        result = await call_tool(runtime, "followup_list", {}, ctx)
        assert str(result).count("#") == 5
        with pytest.raises(Exception, match="Ya hay 5"):
            await call_tool(runtime, "followup_create", {"instruction": "uno mas", "when": "+1h"}, ctx)

    async def test_setting_blocks_yarbis_creation(self, make_runtime):
        runtime = await make_runtime()
        runtime.settings.proactive.followups_by_yarbis = False
        conv = await runtime.store.create_conversation()
        ctx = (await runtime._runner_factory(conv.id, None))[1]  # type: ignore[arg-type]
        ctx.conversation_id = conv.id
        with pytest.raises(Exception, match="desactivo"):
            await call_tool(runtime, "followup_create", {"instruction": "hola hola", "when": "+1h"}, ctx)


class TestScheduler:
    async def test_due_followup_runs_in_its_conversation_and_notifies(self, make_runtime):
        runtime = await make_runtime(FakeProvider(answering("¿Como te fue en la entrevista?")))
        conv = await runtime.store.create_conversation("Entrevista")
        info = await past_followup(runtime, conv.id)
        future = await runtime.store.add_followup(conv.id, "luego", "remind", NOW + timedelta(days=30))
        [run_id] = await runtime.scheduler.tick()
        await runtime.runs.wait(run_id)
        await runtime.scheduler.settle()
        messages = await runtime.store.load_messages(conv.id)
        assert messages[0].text.startswith(f"{TRIGGER_PREFIX}{info.id}")
        assert messages[-1].text == "¿Como te fue en la entrevista?"
        done = await runtime.store.get_followup(info.id)
        assert done and (done.status, done.runs, done.last_result) == ("done", 1, "reported")
        assert (await runtime.store.get_followup(future.id)).status == "active"  # type: ignore[union-attr]
        # En la lista de la barra lateral, el disparador se resume.
        content = json.dumps(Message.user(trigger_text(info)).model_dump()["content"])
        assert _preview(content) == "Seguimiento · recordar: pregunta como le fue"
        assert [n.kind for n in await runtime.store.list_notifications()] == ["reply"]
        assert await runtime.scheduler.tick() == []  # ya no vuelve a lanzarse

    async def test_check_without_news_leaves_no_trace(self, make_runtime):
        runtime = await make_runtime(FakeProvider(answering(SILENT)))
        conv = await runtime.store.create_conversation()
        await runtime.store.append_message(conv.id, Message.user("vigila el precio"))
        await runtime.store.append_message(conv.id, Message.assistant("Vale."))
        info = await past_followup(runtime, conv.id, kind="check", repeat_minutes=60)
        [run_id] = await runtime.scheduler.tick()
        await runtime.runs.wait(run_id)
        await runtime.scheduler.settle()
        assert [m.text for m in await runtime.store.load_messages(conv.id)] == ["vigila el precio", "Vale."]
        assert await runtime.store.list_notifications() == []
        again = await runtime.store.get_followup(info.id)
        assert again and (again.status, again.last_result) == ("active", "silent")
        assert again.due_at > datetime.now(UTC) + timedelta(minutes=50)

    async def test_silent_cleanup_keeps_a_message_written_right_after(self, make_runtime):
        runtime = await make_runtime(FakeProvider(answering(SILENT)))
        conv = await runtime.store.create_conversation()
        await past_followup(runtime, conv.id, kind="check")
        [run_id] = await runtime.scheduler.tick()
        await runtime.runs.wait(run_id)
        # Escribes justo al terminar, antes de que se limpie el seguimiento.
        await runtime.store.append_message(conv.id, Message.user("oye otra cosa"))
        await runtime.scheduler.settle()
        assert [m.text for m in await runtime.store.load_messages(conv.id)] == ["oye otra cosa"]

    async def test_busy_conversation_does_not_spend_budget(self, make_runtime):
        runtime = await make_runtime()
        runtime.settings.proactive.max_runs_per_day = 1
        conv = await runtime.store.create_conversation()
        info = await past_followup(runtime, conv.id)
        runtime.runs._active[conv.id] = "otra"  # ya corre algo en ese chat
        assert await runtime.scheduler.run_followup(info) is None
        assert await runtime.scheduler.run_followup(info) is None
        del runtime.runs._active[conv.id]
        assert await runtime.scheduler.reserve_run(datetime.now().astimezone())  # intacto

    async def test_full_mode_followup_never_asks(self, make_runtime):
        def writer(request: ModelRequest):
            if request.messages[-1].tool_results:
                return [PTextDelta(text="Listo.")]
            return [PToolCall(id="w", name="write_file", input={"path": "a.txt", "content": "x"})]

        runtime = await make_runtime(FakeProvider(writer))
        runtime.overrides.mode = None  # como en la app: el modo sale de la conversacion
        conv = await runtime.store.create_conversation(mode="full")
        await past_followup(runtime, conv.id, kind="continue")
        [run_id] = await runtime.scheduler.tick()
        assert await asyncio.wait_for(runtime.runs.wait(run_id), 10) == "finished"
        events = [e for _, e in runtime.runs.get(run_id).events]
        assert not any(isinstance(e, PermissionRequested) for e in events)
        [done] = [e for e in events if e.type == "tool.call.finished"]
        assert not done.is_error
        await runtime.scheduler.settle()

    @pytest.mark.parametrize("mode", [Mode.ACCEPT_EDITS, Mode.AUTO])
    async def test_other_modes_run_followups_in_proactive_mode(self, make_runtime, mode):
        def writer(request: ModelRequest):
            if request.messages[-1].tool_results:
                return [PTextDelta(text="Listo.")]
            return [PToolCall(id="w", name="write_file", input={"path": "a.txt", "content": "x"})]

        # Aunque la conversacion este en «auto», el seguimiento desatendido pide permiso.
        runtime = await make_runtime(FakeProvider(writer), mode=mode)
        conv = await runtime.store.create_conversation()
        await past_followup(runtime, conv.id, kind="continue")
        [run_id] = await runtime.scheduler.tick()
        asked = None
        async for _, event in runtime.runs.subscribe(run_id, 0):
            if isinstance(event, PermissionRequested):
                asked = event
                break
        assert asked is not None and asked.tool == "write_file"
        # Mientras espera tu permiso, otro seguimiento del mismo chat se pospone.
        other = await past_followup(runtime, conv.id)
        assert await runtime.scheduler.tick() == []
        later = await runtime.store.get_followup(other.id)
        assert later and later.due_at > datetime.now(UTC) + timedelta(minutes=4)
        runtime.runs.resolve_permission(run_id, asked.request_id, allowed=False)
        await runtime.runs.wait(run_id)
        await runtime.scheduler.settle()

    async def test_disabled_and_deleted(self, make_runtime):
        runtime = await make_runtime(FakeProvider(answering("hola")))
        conv = await runtime.store.create_conversation()
        await past_followup(runtime, conv.id)
        runtime.settings.proactive.followups_enabled = False
        assert await runtime.scheduler.tick() == []
        await runtime.store.delete_conversation(conv.id)
        assert await runtime.store.list_followups(active_only=False) == []


@pytest.fixture
async def api(make_runtime):
    runtime = await make_runtime(FakeProvider(answering("¿Que tal?")))
    app = create_app(runtime, token=TOKEN)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000", headers=AUTH
    ) as client:
        yield runtime, client


class TestApi:
    async def test_crud_run_and_list_marker(self, api):
        runtime, client = api
        conv = await runtime.store.create_conversation()
        due = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
        created = await client.post(
            f"/api/conversations/{conv.id}/followups",
            json={"kind": "check", "due_at": due, "until_done": True},
        )
        assert created.status_code == 201
        body = created.json()
        assert (body["created_by"], body["repeat_minutes"], body["until_done"]) == ("user", 1440, True)
        fid = body["id"]

        listed = (await client.get("/api/conversations")).json()
        assert listed[0]["next_followup_at"] is not None

        bad = await client.post(
            f"/api/conversations/{conv.id}/followups", json={"due_at": due, "repeat_minutes": 5}
        )
        assert bad.status_code == 422
        assert (
            await client.post("/api/conversations/nada/followups", json={"due_at": due})
        ).status_code == 404

        patched = await client.patch(
            f"/api/followups/{fid}", json={"instruction": "revisa el envio", "repeat_minutes": 120}
        )
        assert patched.json()["instruction"] == "revisa el envio" and patched.json()["repeat_minutes"] == 120

        ran = await client.post(f"/api/followups/{fid}/run")
        assert ran.status_code == 202
        await runtime.runs.wait(ran.json()["run_id"])
        await runtime.scheduler.settle()
        assert (await runtime.store.load_messages(conv.id))[-1].text == "¿Que tal?"

        assert (await client.delete(f"/api/followups/{fid}")).status_code == 204
        assert (await client.post(f"/api/followups/{fid}/run")).status_code == 409  # cancelado
        assert (await client.get("/api/followups", params={"conversation_id": conv.id})).json() == []
        assert (await client.get("/api/conversations")).json()[0]["next_followup_at"] is None
        assert (await client.patch("/api/followups/999", json={})).status_code == 404
