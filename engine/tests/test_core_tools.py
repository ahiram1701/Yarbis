from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import httpx
import pytest

from yarbis.api.app import create_app
from yarbis.checkpoints import CheckpointError, CheckpointStore
from yarbis.core.messages import Message
from yarbis.legacy_import import import_legacy
from yarbis.permissions import Mode
from yarbis.providers.base import PTextDelta, PToolCall
from yarbis.providers.fake import FakeProvider
from yarbis.tools.base import ToolError
from yarbis.tools.builtin import builtin_registry

RUN = "a" * 32


async def call(name: str, ctx, **kwargs):
    definition = builtin_registry().get(name)
    assert definition is not None
    return await definition.call(definition.args_model(**kwargs), ctx)


# ------------------------------------------------------------------ checkpoints


def test_checkpoint_diff_and_revert(tmp_path: Path, workspace: Path):
    store = CheckpointStore(tmp_path / "cp")
    existing = workspace / "a.txt"
    existing.write_text("uno\ndos\n")
    new = workspace / "sub" / "b.txt"

    store.record(RUN, existing)
    existing.write_text("uno\nDOS\n")
    store.record(RUN, existing)  # la segunda vez no pisa el original
    existing.write_text("uno\nTRES\n")
    store.record(RUN, new)
    new.parent.mkdir()
    new.write_text("nuevo")

    changes = {c.path: c for c in store.changes(RUN, relative_to=workspace)}
    assert changes["a.txt"].status == "modified"
    assert "-dos" in changes["a.txt"].diff and "+TRES" in changes["a.txt"].diff
    assert changes["sub/b.txt"].status == "created"

    reverted = store.revert(RUN)
    assert len(reverted) == 2
    assert existing.read_text() == "uno\ndos\n"
    assert not new.exists()
    assert store.changes(RUN) == []


def test_checkpoint_rejects_bad_run_ids(tmp_path: Path):
    store = CheckpointStore(tmp_path / "cp")
    for bad in ("../../etc", "ABC", "a" * 31):
        with pytest.raises(CheckpointError):
            store.changes(bad)


async def test_write_tools_record_checkpoints(tmp_path: Path, ctx, workspace: Path):
    ctx.run_id = RUN
    ctx.checkpoints = CheckpointStore(tmp_path / "cp")
    (workspace / "f.txt").write_text("hola mundo")
    await call("edit_file", ctx, path="f.txt", old_text="mundo", new_text="Yarbis")
    await call("write_file", ctx, path="g.txt", content="x")
    statuses = {c.path: c.status for c in ctx.checkpoints.changes(RUN, relative_to=workspace)}
    assert statuses == {"f.txt": "modified", "g.txt": "created"}


# -------------------------------------------------------------------------- git


@pytest.fixture
def repo(workspace: Path) -> Path:
    if shutil.which("git") is None:
        pytest.skip("git no disponible")
    run = lambda *a: subprocess.run(["git", *a], cwd=workspace, check=True, capture_output=True)  # noqa: E731, S603, S607
    run("init", "-q")
    run("config", "user.email", "t@example.com")
    run("config", "user.name", "Test")
    (workspace / "a.txt").write_text("1\n")
    run("add", "a.txt")
    run("commit", "-qm", "inicial")
    return workspace


async def test_git_read_and_commit(repo: Path, ctx):
    (repo / "a.txt").write_text("2\n")
    status = await call("git", ctx, command="status", args=["--short"])
    assert "a.txt" in status
    assert "+2" in await call("git", ctx, command="diff")
    await call("git_commit", ctx, message="cambio", paths=["a.txt"])
    assert "cambio" in await call("git", ctx, command="log", args=["--oneline", "-n", "1"])


@pytest.mark.parametrize("bad", ["-c", "-ccore.pager=evil", "--output=x", "--exec=sh", "--git-dir=/tmp"])
async def test_git_rejects_dangerous_options(repo: Path, ctx, bad: str):
    with pytest.raises(ToolError, match="no permitida"):
        await call("git", ctx, command="log", args=[bad])


def test_git_risks():
    registry = builtin_registry()
    assert str(registry.get("git").risk) == "read"  # type: ignore[union-attr]
    assert str(registry.get("git_commit").risk) == "write"  # type: ignore[union-attr]


# ------------------------------------------------------------ memoria y tareas


async def test_memory_fts_search(make_runtime):
    runtime = await make_runtime()
    await runtime.store.add_memory("El usuario prefiere respuestas cortas", ["preferencia"])
    await runtime.store.add_memory("Su proyecto principal se llama Yarbis", ["proyecto"])
    await runtime.store.add_memory("Le gusta el cafe sin azucar")

    hits = await runtime.store.search_memories("cafe")
    assert [h.content for h in hits] == ["Le gusta el cafe sin azucar"]
    # Prefijos, mayusculas y acentos.
    assert (await runtime.store.search_memories("CAFÉ"))[0].content.startswith("Le gusta")
    assert (await runtime.store.search_memories("proyect"))[0].tags == ["proyecto"]
    # Comillas y operadores del usuario no rompen la consulta.
    assert await runtime.store.search_memories('"OR NEAR(') == []
    assert len(await runtime.store.search_memories("")) == 3

    first = hits[0].id
    assert await runtime.store.delete_memory(first)
    assert await runtime.store.search_memories("cafe") == []


async def test_memory_and_todo_through_the_agent(make_runtime):
    provider = FakeProvider(
        [
            [
                PToolCall(
                    id="m", name="memory_save", input={"content": "Vive en Monterrey", "tags": ["perfil"]}
                ),
                PToolCall(
                    id="t",
                    name="todo_write",
                    input={"items": [{"content": "Paso 1", "status": "in_progress"}, {"content": "Paso 2"}]},
                ),
            ],
            [PToolCall(id="s", name="memory_search", input={"query": "monterrey"})],
            [PTextDelta(text="ok")],
        ]
    )
    runtime = await make_runtime(provider, mode=Mode.ASK)  # herramientas READ: sin permisos
    conv = await runtime.store.create_conversation()
    run_id = await runtime.runs.start(conv.id, Message.user("recuerda"))
    await runtime.runs.wait(run_id)
    results = {
        r.tool_use_id: r.content for m in await runtime.store.load_messages(conv.id) for r in m.tool_results
    }
    assert results["m"].startswith("Recordado")
    assert results["t"] == "[~] Paso 1\n[ ] Paso 2"
    assert "Vive en Monterrey" in results["s"]
    assert await runtime.store.get_setting(f"todos:{conv.id}") == [
        {"content": "Paso 1", "status": "in_progress"},
        {"content": "Paso 2", "status": "pending"},
    ]


# ------------------------------------------------------------- API de cambios


async def test_changes_and_revert_api(make_runtime, workspace: Path):
    (workspace / "doc.md").write_text("v1")
    provider = FakeProvider(
        [
            [PToolCall(id="w", name="write_file", input={"path": "doc.md", "content": "v2"})],
            [PTextDelta(text="ok")],
        ]
    )
    runtime = await make_runtime(provider, mode=Mode.ACCEPT_EDITS)
    conv = await runtime.store.create_conversation()
    run_id = await runtime.runs.start(conv.id, Message.user("edita"))
    await runtime.runs.wait(run_id)

    auth = {"Authorization": "Bearer t"}
    app = create_app(runtime, token="t")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
    ) as client:
        changes = (await client.get(f"/api/runs/{run_id}/changes", headers=auth)).json()
        assert [(c["path"], c["status"]) for c in changes] == [("doc.md", "modified")]
        assert "+v2" in changes[0]["diff"]
        reverted = await client.post(f"/api/runs/{run_id}/revert", headers=auth)
        assert reverted.status_code == 200 and len(reverted.json()) == 1
        assert (workspace / "doc.md").read_text() == "v1"
        assert (await client.get("/api/runs/..%2F..%2Fx/changes", headers=auth)).status_code in {400, 404}

        created = await client.post("/api/memories", json={"content": "dato", "tags": ["x"]}, headers=auth)
        assert created.status_code == 201
        listed = (await client.get("/api/memories?q=dato", headers=auth)).json()
        assert listed[0]["source"] == "user"
        mid = created.json()["id"]
        assert (await client.delete(f"/api/memories/{mid}", headers=auth)).status_code == 204
    entries = await runtime.store.audit_entries()
    assert any(e.kind == "run.reverted" for e in entries)


# -------------------------------------------------------------- importador


async def test_import_legacy_state(make_runtime, tmp_path: Path):
    state = {
        "state_schema_version": 5,
        "profile": {
            "name": "Hiram",
            "preferences": ["respuestas en espanol"],
            "timezone": "America/Monterrey",
        },
        "notes": [
            {
                "id": "n1",
                "title": "Servidor",
                "content": "El NAS esta en 192.168.1.10",
                "category": "red",
                "tags": ["nas"],
            },
            {"id": "n2", "content": ""},
        ],
        "tasks": [{"title": "Renovar dominio", "status": "pending"}, {"title": "Hecha", "status": "done"}],
        "messages": [
            {"role": "user", "content": "hola"},
            {"role": "assistant", "content": "hola, ¿que tal?"},
            {"role": "tool", "content": "ignorar"},
        ],
        "model_provider": {
            "default": "puter",
            "puter": {"model": "gpt-4o-mini", "host": "https://llm.puter.work/", "api_key": "s3cret"},
            "ollama": {"model": "qwen3:8b", "host": "http://localhost:11434", "api_key": "cred-ollama-abc"},
        },
    }
    path = tmp_path / "state.json"
    path.write_text(json.dumps(state), encoding="utf-8")
    runtime = await make_runtime()

    report = await import_legacy(runtime, path)
    assert report.memories == 5  # 3 de perfil + 1 nota + 1 tarea pendiente
    assert report.messages == 2
    assert (await runtime.store.search_memories("NAS"))[0].tags == ["legacy", "nas", "red"]
    assert runtime.settings.default_provider == "puter"
    assert runtime.settings.provider("puter").base_url == "https://llm.puter.work"
    assert runtime.settings.provider("ollama").base_url == "http://localhost:11434/v1"
    assert runtime.secrets.get("puter-worker-secret") == "s3cret"
    assert report.warnings == []  # Ollama local no usa clave: nada que avisar
    history = await runtime.store.load_messages(report.conversation_id)
    assert [m.text for m in history] == ["hola", "hola, ¿que tal?"]

    again = await import_legacy(runtime, path)
    assert again.skipped


async def test_import_warns_about_unreadable_legacy_credentials(make_runtime, tmp_path: Path):
    path = tmp_path / "state.json"
    path.write_text(
        json.dumps({"model_provider": {"puter": {"api_key": "cred-puter-123"}}}), encoding="utf-8"
    )
    runtime = await make_runtime()
    report = await import_legacy(runtime, path)
    assert report.secrets == [] and "puter" in report.warnings[0]
    assert runtime.secrets.get("puter-worker-secret") is None
