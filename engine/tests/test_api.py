from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from yarbis.api.app import create_app
from yarbis.permissions import Mode
from yarbis.providers.base import PTextDelta, PToolCall
from yarbis.providers.fake import FakeProvider

TOKEN = "t0k3n"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
async def client_for(make_runtime):
    clients: list[httpx.AsyncClient] = []

    async def factory(provider: FakeProvider | None = None, mode: Mode = Mode.ASK) -> httpx.AsyncClient:
        runtime = await make_runtime(provider, mode=mode)
        app = create_app(runtime, token=TOKEN)
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000")
        clients.append(client)
        return client

    yield factory
    for client in clients:
        await client.aclose()


def parse_sse(text: str) -> list[dict]:
    events = []
    for block in text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines() if not line.startswith(":"))
        if "data" in fields:
            events.append(
                {"id": int(fields["id"]), "event": fields["event"], "data": json.loads(fields["data"])}
            )
    return events


class TestSecurity:
    async def test_health_is_public_rest_needs_token(self, client_for):
        client = await client_for()
        assert (await client.get("/api/health")).status_code == 200
        assert (await client.get("/api/conversations")).status_code == 401
        bad = await client.get("/api/conversations", headers={"Authorization": "Bearer otro"})
        assert bad.status_code == 401
        assert (await client.get("/api/conversations", headers=AUTH)).status_code == 200

    async def test_rejects_foreign_host_and_origin(self, client_for):
        client = await client_for()
        rebinding = await client.get("/api/health", headers={"Host": "evil.example:8000"})
        assert rebinding.status_code == 421
        csrf = await client.get("/api/conversations", headers={**AUTH, "Origin": "https://evil.example"})
        assert csrf.status_code == 403
        tauri = await client.get("/api/conversations", headers={**AUTH, "Origin": "tauri://localhost"})
        assert tauri.status_code == 200


class TestConversationsAndRuns:
    async def test_full_chat_flow_over_sse(self, client_for):
        provider = FakeProvider([[PTextDelta(text="Hola "), PTextDelta(text="humano")]])
        client = await client_for(provider)
        conv = (await client.post("/api/conversations", json={}, headers=AUTH)).json()
        run = await client.post(
            f"/api/conversations/{conv['id']}/messages", json={"text": "saluda"}, headers=AUTH
        )
        assert run.status_code == 202
        run_id = run.json()["run_id"]

        stream = await client.get(f"/api/runs/{run_id}/events", headers=AUTH)
        assert stream.headers["content-type"].startswith("text/event-stream")
        events = parse_sse(stream.text)
        assert events[0]["event"] == "run.started"
        assert "".join(e["data"]["text"] for e in events if e["event"] == "text.delta") == "Hola humano"
        assert events[-1]["event"] == "run.finished"

        # Reanudacion con Last-Event-ID: solo lo posterior.
        resumed = parse_sse(
            (
                await client.get(
                    f"/api/runs/{run_id}/events", headers={**AUTH, "Last-Event-ID": str(events[-2]["id"])}
                )
            ).text
        )
        assert [e["id"] for e in resumed] == [events[-1]["id"]]

        detail = (await client.get(f"/api/conversations/{conv['id']}", headers=AUTH)).json()
        assert detail["conversation"]["title"] == "saluda"
        assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
        assert detail["active_run_id"] is None

    async def test_regenerate_replaces_last_turn(self, client_for):
        provider = FakeProvider(
            [
                [PTextDelta(text="primera")],
                [PToolCall(id="r", name="read_file", input={"path": "nada.txt"})],
                [PTextDelta(text="con herramienta")],
                [PTextDelta(text="otra vez")],
            ]
        )
        client = await client_for(provider)
        conv = (await client.post("/api/conversations", json={}, headers=AUTH)).json()
        url = f"/api/conversations/{conv['id']}"

        nothing = await client.post(f"{url}/regenerate", headers=AUTH)
        assert nothing.status_code == 422

        for text in ("uno", "dos"):
            run_id = (await client.post(f"{url}/messages", json={"text": text}, headers=AUTH)).json()[
                "run_id"
            ]
            await client.get(f"/api/runs/{run_id}/events", headers=AUTH)
        before = (await client.get(url, headers=AUTH)).json()["messages"]
        # El segundo turno usa una herramienta: su resultado es un mensaje "user" sin texto.
        assert [m["role"] for m in before] == ["user", "assistant", "user", "assistant", "user", "assistant"]

        regen = await client.post(f"{url}/regenerate", headers=AUTH)
        assert regen.status_code == 202
        events = parse_sse(
            (await client.get(f"/api/runs/{regen.json()['run_id']}/events", headers=AUTH)).text
        )
        assert "".join(e["data"]["text"] for e in events if e["event"] == "text.delta") == "otra vez"

        after = (await client.get(url, headers=AUTH)).json()["messages"]
        assert [m["role"] for m in after] == ["user", "assistant", "user", "assistant"]
        assert after[2]["content"][0]["text"] == "dos"
        assert after[3]["content"][0]["text"] == "otra vez"
        assert after[1]["content"][0]["text"] == "primera"

    async def test_edit_last_message_reruns_with_new_text(self, client_for):
        provider = FakeProvider([[PTextDelta(text="primera")], [PTextDelta(text="corregida")]])
        client = await client_for(provider)
        conv = (await client.post("/api/conversations", json={}, headers=AUTH)).json()
        url = f"/api/conversations/{conv['id']}"
        assert (await client.post(f"{url}/edit", json={"text": "x"}, headers=AUTH)).status_code == 422
        run_id = (await client.post(f"{url}/messages", json={"text": "hola"}, headers=AUTH)).json()["run_id"]
        await client.get(f"/api/runs/{run_id}/events", headers=AUTH)

        edit = await client.post(f"{url}/edit", json={"text": "hola de nuevo"}, headers=AUTH)
        assert edit.status_code == 202
        await client.get(f"/api/runs/{edit.json()['run_id']}/events", headers=AUTH)
        detail = (await client.get(url, headers=AUTH)).json()
        assert [m["content"][0]["text"] for m in detail["messages"]] == ["hola de nuevo", "corregida"]
        # Cada mensaje trae su hora.
        assert len(detail["message_times"]) == 2
        # Con zona horaria UTC: sin ella la app las leia como hora local (6 h de mas en Mexico).
        assert all(t.endswith(("Z", "+00:00")) for t in detail["message_times"])
        listed = (await client.get("/api/conversations", headers=AUTH)).json()
        assert all(c["updated_at"].endswith(("Z", "+00:00")) for c in listed)

    async def test_permission_endpoint(self, client_for, workspace: Path):
        provider = FakeProvider(
            [
                [PToolCall(id="w", name="write_file", input={"path": "x.txt", "content": "1"})],
                [PTextDelta(text="ok")],
            ]
        )
        client = await client_for(provider, mode=Mode.ASK)
        conv = (await client.post("/api/conversations", json={}, headers=AUTH)).json()
        run_id = (
            await client.post(f"/api/conversations/{conv['id']}/messages", json={"text": "w"}, headers=AUTH)
        ).json()["run_id"]

        async def approve_when_asked() -> None:
            for _ in range(200):
                runtime = client._transport.app.state.runtime  # type: ignore[attr-defined]
                pending = runtime.runs.pending_permissions(run_id)
                if pending:
                    r = await client.post(
                        f"/api/runs/{run_id}/permissions/{pending[0].request_id}",
                        json={"allowed": True},
                        headers=AUTH,
                    )
                    assert r.status_code == 204
                    return
                await asyncio.sleep(0.01)

        approver = asyncio.create_task(approve_when_asked())
        events = parse_sse((await client.get(f"/api/runs/{run_id}/events", headers=AUTH)).text)
        await approver
        kinds = [e["event"] for e in events]
        assert "permission.requested" in kinds and "permission.resolved" in kinds
        assert (workspace / "x.txt").read_text() == "1"
        missing = await client.post(
            f"/api/runs/{run_id}/permissions/nada", json={"allowed": True}, headers=AUTH
        )
        assert missing.status_code == 404

    async def test_busy_cancel_patch_delete(self, client_for):
        provider = FakeProvider(lambda _r: [PTextDelta(text=".") for _ in range(500)], delay=0.01)
        client = await client_for(provider)
        conv = (await client.post("/api/conversations", json={"title": "T"}, headers=AUTH)).json()
        run_id = (
            await client.post(f"/api/conversations/{conv['id']}/messages", json={"text": "a"}, headers=AUTH)
        ).json()["run_id"]
        busy = await client.post(
            f"/api/conversations/{conv['id']}/messages", json={"text": "b"}, headers=AUTH
        )
        assert busy.status_code == 409
        assert (await client.delete(f"/api/conversations/{conv['id']}", headers=AUTH)).status_code == 409
        assert (await client.post(f"/api/runs/{run_id}/cancel", headers=AUTH)).status_code == 204

        patched = await client.patch(
            f"/api/conversations/{conv['id']}", json={"title": "Nuevo", "mode": "plan"}, headers=AUTH
        )
        assert patched.json()["title"] == "Nuevo" and patched.json()["settings"]["mode"] == "plan"
        assert (await client.delete(f"/api/conversations/{conv['id']}", headers=AUTH)).status_code == 204
        assert (await client.get(f"/api/conversations/{conv['id']}", headers=AUTH)).status_code == 404


class TestSettings:
    async def test_settings_roundtrip_and_secrets(self, client_for):
        client = await client_for()
        view = (await client.get("/api/settings", headers=AUTH)).json()
        assert {s["name"] for s in view["secrets"]} == {
            "ollama-cloud-api-key",
            "puter-worker-secret",
            "telegram-bot-token",
            "tavily-api-key",
            "brave-api-key",
        }
        assert not any(s["configured"] for s in view["secrets"])

        settings = view["settings"]
        settings["permissions"]["mode"] = "accept_edits"
        settings["permissions"]["allow"] = ["shell(git status*)"]
        saved = await client.put("/api/settings", json=settings, headers=AUTH)
        assert saved.json()["settings"]["permissions"]["mode"] == "accept_edits"

        settings["permissions"]["deny"] = ["shell("]
        assert (await client.put("/api/settings", json=settings, headers=AUTH)).status_code == 422

        ok = await client.put("/api/secrets/puter-worker-secret", json={"value": "s"}, headers=AUTH)
        assert ok.status_code == 204
        view = (await client.get("/api/settings", headers=AUTH)).json()
        assert {s["name"]: s["configured"] for s in view["secrets"]}["puter-worker-secret"] is True
        assert (await client.put("/api/secrets/otro", json={"value": "s"}, headers=AUTH)).status_code == 404

    async def test_tools_and_models(self, client_for):
        client = await client_for()
        tools = (await client.get("/api/tools", headers=AUTH)).json()
        assert {"read_file", "shell", "web_fetch"} <= {t["name"] for t in tools}
        puter = (await client.get("/api/providers/puter/models", headers=AUTH)).json()
        assert "gpt-5-nano" in [m["id"] for m in puter]
        assert (await client.get("/api/providers/nada/models", headers=AUTH)).status_code == 404

    async def test_openapi_includes_event_schema(self, client_for):
        client = await client_for()
        runtime = client._transport.app.state.runtime  # type: ignore[attr-defined]
        schema = create_app(runtime, token="x").openapi()
        assert "RunStarted" in schema["components"]["schemas"]
        assert "/api/runs/{run_id}/events" in schema["paths"]


async def test_sse_disconnect_mid_stream_closes_cleanly(make_runtime, caplog):
    import uvicorn

    from yarbis.api.server import bind_socket

    provider = FakeProvider(lambda _r: [PTextDelta(text=".") for _ in range(300)], delay=0.01)
    runtime = await make_runtime(provider)
    errors: list[BaseException] = []
    loop = asyncio.get_running_loop()
    loop.set_exception_handler(
        lambda _l, ctx: errors.append(ctx.get("exception") or RuntimeError(ctx["message"]))
    )
    sock = bind_socket(0)
    port = sock.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(create_app(runtime, token=TOKEN), log_level="error", log_config=None, lifespan="off")
    )
    serving = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", headers=AUTH) as client:
            for _ in range(100):
                if server.started:
                    break
                await asyncio.sleep(0.02)
            conv = (await client.post("/api/conversations", json={})).json()
            run_id = (
                await client.post(f"/api/conversations/{conv['id']}/messages", json={"text": "x"})
            ).json()["run_id"]
            async with client.stream("GET", f"/api/runs/{run_id}/events") as stream:
                async for _line in stream.aiter_lines():
                    break  # desconexion a mitad del flujo
            await asyncio.sleep(0.2)
            await client.post(f"/api/runs/{run_id}/cancel")
            await runtime.runs.wait(run_id)
    finally:
        server.should_exit = True
        await serving
        loop.set_exception_handler(None)
    assert not [e for e in errors if "already running" in str(e)]
    assert "already running" not in caplog.text


async def test_import_legacy_endpoint(client_for, tmp_path):
    client = await client_for()
    old = tmp_path / "Yarbis-0.2"
    old.mkdir()
    state = {"state_schema_version": 5, "messages": [{"role": "user", "content": "hola"}]}
    (old / "state.json").write_text(json.dumps(state), encoding="utf-8")
    missing = await client.post("/api/import-legacy", json={"path": str(tmp_path / "nada")}, headers=AUTH)
    assert missing.status_code == 404
    report = (await client.post("/api/import-legacy", json={"path": str(old)}, headers=AUTH)).json()
    assert report["messages"] == 1 and not report["skipped"]
    again = (await client.post("/api/import-legacy", json={"path": str(old)}, headers=AUTH)).json()
    assert again["skipped"]
