"""Ramificar una conversacion y chat temporal (que no debe dejar rastro)."""

from __future__ import annotations

import httpx
import pytest

from yarbis.api.app import create_app
from yarbis.core.messages import Message, TextBlock, ToolResultBlock, ToolUseBlock
from yarbis.permissions import Mode
from yarbis.providers.base import PTextDelta, PToolCall
from yarbis.providers.fake import FakeProvider
from yarbis.storage import ForkError

TOKEN = "t0k3n"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def assistant(text: str) -> Message:
    return Message(role="assistant", content=[TextBlock(text=text)])


def web(runtime) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=create_app(runtime, token=TOKEN))
    return httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1", headers=AUTH)


async def drain(runtime, run_id):
    return [e async for _, e in runtime.runs.subscribe(run_id)]


async def history(runtime):
    """uno -> herramienta -> R1; dos -> R2; tres -> R3"""
    conv = await runtime.store.create_conversation("Viaje", mode="plan", pinned=True, origin="telegram")
    call = ToolUseBlock(id="t", name="list_dir", input={})
    for message in (
        Message.user("uno"),
        Message(role="assistant", content=[call]),
        Message(role="user", content=[ToolResultBlock(tool_use_id="t", content="a.txt")]),
        assistant("R1"),
        Message.user("dos"),
        assistant("R2"),
        Message.user("tres"),
        assistant("R3"),
    ):
        await runtime.store.append_message(conv.id, message)
    return conv


async def test_fork_copies_up_to_the_end_of_the_turn(make_runtime):
    runtime = await make_runtime()
    conv = await history(runtime)
    fork = await runtime.store.fork_conversation(conv.id, turn=1, text="uno")
    copied = await runtime.store.load_messages(fork.id)
    assert [m.text for m in copied] == ["uno", "", "", "R1"]
    assert fork.title == "Rama de Viaje"
    assert fork.settings == {"mode": "plan"}  # ni fijada ni de Telegram
    assert len(await runtime.store.load_messages(conv.id)) == 8
    whole = await runtime.store.fork_conversation(fork.id)
    assert whole.title == "Rama de Viaje"
    assert len(await runtime.store.load_messages(whole.id)) == 4


async def test_fork_trusts_the_text_over_a_stale_number(make_runtime):
    runtime = await make_runtime()
    conv = await history(runtime)
    fork = await runtime.store.fork_conversation(conv.id, turn=1, text="dos")
    assert (await runtime.store.load_messages(fork.id))[-1].text == "R2"
    with pytest.raises(ForkError):
        await runtime.store.fork_conversation(conv.id, turn=2, text="ya no existe")
    with pytest.raises(ForkError):
        await runtime.store.fork_conversation(conv.id, turn=9)


async def test_fork_keeps_a_summary_only_if_it_fits(make_runtime):
    runtime = await make_runtime()
    conv = await history(runtime)
    await runtime.store.save_summary(conv.id, 4, "resumen")
    late = await runtime.store.fork_conversation(conv.id, turn=2)
    early = await runtime.store.fork_conversation(late.id, turn=1)
    assert await runtime.store.get_summary(late.id) == (4, "resumen")
    saved = await runtime.store.get_summary(early.id)
    assert saved is None or saved[0] <= len(await runtime.store.load_messages(early.id))


async def test_fork_over_http(make_runtime):
    runtime = await make_runtime()
    conv = await history(runtime)
    async with web(runtime) as client:
        made = await client.post(f"/api/conversations/{conv.id}/fork", json={"turn": 2, "text": "dos"})
        assert made.status_code == 201
        assert made.json()["title"] == "Rama de Viaje"
        gone = await client.post(f"/api/conversations/{conv.id}/fork", json={"turn": 7})
        assert gone.status_code == 409
        assert (await client.post("/api/conversations/nada/fork", json={})).status_code == 404


async def test_temporary_chat_leaves_nothing(make_runtime):
    seen = []

    def script(req):
        seen.append(req)
        if req.messages[-1].tool_results:
            return [PTextDelta(text="hecho SECRETO")]
        return [PToolCall(id="l", name="list_dir", input={"path": "SECRETO"})]

    runtime = await make_runtime(FakeProvider(script), mode=Mode.FULL)
    async with web(runtime) as client:
        made = (await client.post("/api/conversations", json={"title": "T", "temporary": True})).json()
        cid = made["id"]
        file = {"file": ("nota.txt", b"SECRETO en fichero", "text/plain")}
        attached = (await client.post("/api/attachments", files=file)).json()
        sent = await client.post(
            f"/api/conversations/{cid}/messages",
            json={"text": "SECRETO", "attachment_ids": [attached["id"]]},
        )
        await drain(runtime, sent.json()["run_id"])

        tools = {t.name for t in seen[0].tools}
        assert "list_dir" in tools
        assert not {n for n in tools if "memory" in n or "remember" in n or "followup" in n}
        assert "Chat temporal" in seen[0].system
        assert (await client.get("/api/conversations")).json() == []
        assert await runtime.store.search("SECRETO") == []
        assert await runtime.store.all_artifacts() == []
        fork = await client.post(f"/api/conversations/{cid}/fork", json={})
        assert fork.status_code == 409
        audit = [e for e in await runtime.store.audit_entries() if e.kind == "tool_call"]
        assert audit
        assert "SECRETO" not in str(audit)
        await runtime.store.set_setting(f"todos:{cid}", ["SECRETO"])

        assert (await client.delete(f"/api/conversations/{cid}")).status_code == 204
    assert await runtime.store.load_messages(cid) == []
    assert await runtime.store.get_setting(f"todos:{cid}") is None
    assert await runtime.store.get_attachment(attached["id"]) is None
    stored = [p for p in (runtime.home / "blobs").rglob("*") if p.is_file()] if runtime.home else []
    assert stored == []


async def test_temporary_chat_keeps_attachments_used_elsewhere(make_runtime):
    runtime = await make_runtime()
    async with web(runtime) as client:
        file = {"file": ("n.txt", b"compartido", "text/plain")}
        attached = (await client.post("/api/attachments", files=file)).json()
        ids = []
        for temporary in (True, False):
            conv = await client.post("/api/conversations", json={"temporary": temporary})
            ids.append(conv.json()["id"])
            body = {"text": "hola", "attachment_ids": [attached["id"]]}
            sent = await client.post(f"/api/conversations/{ids[-1]}/messages", json=body)
            await drain(runtime, sent.json()["run_id"])
        await client.delete(f"/api/conversations/{ids[0]}")
    info = await runtime.store.get_attachment(attached["id"])
    assert info is not None
    assert runtime.blobs.get(info.sha256) == b"compartido"


async def test_deleting_a_working_temporary_chat_stops_it(make_runtime):
    runtime = await make_runtime(FakeProvider(lambda _r: [PTextDelta(text="x")] * 200, delay=0.02))
    conv = await runtime.store.create_conversation("T", temporary=True)
    run_id, _ = await runtime.runs.submit(conv.id, Message.user("a"))
    assert await runtime.delete_conversation(conv.id)
    assert runtime.runs.get(run_id).finished
    assert await runtime.store.load_messages(conv.id) == []


async def test_leftover_temporary_chats_go_at_startup(make_runtime):
    runtime = await make_runtime()
    left = await runtime.store.create_conversation("T", temporary=True)
    kept = await runtime.store.create_conversation("normal")
    assert await runtime.start_background()
    assert await runtime.store.get_conversation(left.id) is None
    assert await runtime.store.get_conversation(kept.id) is not None


async def test_a_failed_purge_does_not_stop_the_background(make_runtime, monkeypatch):
    runtime = await make_runtime()
    await runtime.store.create_conversation("T", temporary=True)

    async def broken(_id):
        raise OSError("ocupado")

    monkeypatch.setattr(runtime, "delete_conversation", broken)
    assert await runtime.start_background()
    assert runtime.scheduler._task is not None


async def test_a_locked_attachment_does_not_keep_the_chat(make_runtime, monkeypatch):
    runtime = await make_runtime()
    conv = await runtime.store.create_conversation("T", temporary=True)
    async with web(runtime) as client:
        attached = (
            await client.post("/api/attachments", files={"file": ("n.txt", b"x", "text/plain")})
        ).json()
        body = {"text": "hola", "attachment_ids": [attached["id"]]}
        sent = await client.post(f"/api/conversations/{conv.id}/messages", json=body)
        await drain(runtime, sent.json()["run_id"])

    def locked(*_args, **_kwargs):
        raise PermissionError("en uso")

    with monkeypatch.context() as patch:
        patch.setattr("pathlib.Path.unlink", locked)
        assert await runtime.delete_conversation(conv.id)
    assert await runtime.store.get_conversation(conv.id) is None


async def test_uploads_never_sent_go_with_the_temporary_chat(make_runtime):
    runtime = await make_runtime()
    ids = {t: (await runtime.store.create_conversation("T", temporary=t)).id for t in (True, False)}
    async with web(runtime) as client:

        async def upload(conversation_id: str, data: bytes):
            return await client.post(
                f"/api/attachments?conversation_id={conversation_id}",
                files={"file": ("n.txt", data, "text/plain")},
            )

        secret, kept = [(await upload(ids[t], b"a%d" % t)).json() for t in (True, False)]
        for conversation_id in ids.values():
            assert (await client.delete(f"/api/conversations/{conversation_id}")).status_code == 204
        assert await runtime.store.get_attachment(secret["id"]) is None
        assert await runtime.store.get_attachment(kept["id"]) is not None
        # La subida acaba despues de salir del chat.
        assert (await upload(ids[True], b"tarde")).status_code == 422
    stored = [p for p in (runtime.home / "blobs").rglob("*") if p.is_file()] if runtime.home else []
    assert {p.read_bytes() for p in stored} == {b"a0"}
