"""Cambiar el modo vale ya para la respuesta en marcha, no solo para la siguiente."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from yarbis.api.app import create_app
from yarbis.core.events import PermissionRequested
from yarbis.core.messages import Message
from yarbis.permissions import Mode
from yarbis.providers.base import ModelRequest, PTextDelta, PToolCall
from yarbis.providers.fake import FakeProvider

TOKEN = "t0k3n"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


async def _live_runtime(make_runtime):  # type: ignore[no-untyped-def]
    runtime = await make_runtime()
    runtime.overrides.mode = None  # como en la app: el modo sale de la conversacion o de Ajustes
    return runtime


async def test_changing_the_conversation_mode_applies_to_the_running_answer(make_runtime):
    runtime = await _live_runtime(make_runtime)
    conv = await runtime.store.create_conversation()
    runner, _ = await runtime._runner_factory(conv.id, None)  # type: ignore[arg-type]
    other_conv = await runtime.store.create_conversation()
    other, _ = await runtime._runner_factory(other_conv.id, None)  # type: ignore[arg-type]
    assert runner.executor.policy.mode is Mode.ASK

    app = create_app(runtime, token=TOKEN)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
    ) as client:
        response = await client.patch(f"/api/conversations/{conv.id}", json={"mode": "auto"}, headers=AUTH)
        assert response.status_code == 200
        assert runner.executor.policy.mode is Mode.AUTO
        assert other.executor.policy.mode is Mode.ASK  # otra conversacion: no cambia

        # Volver al modo por defecto (sin modo propio) usa el de Ajustes.
        await client.patch(f"/api/conversations/{conv.id}", json={"mode": None}, headers=AUTH)
        assert runner.executor.policy.mode is Mode.ASK


async def test_changing_the_default_mode_applies_to_running_answers_without_their_own(make_runtime):
    runtime = await _live_runtime(make_runtime)
    plain = await runtime.store.create_conversation()
    own = await runtime.store.create_conversation(mode="plan")
    plain_runner, _ = await runtime._runner_factory(plain.id, None)  # type: ignore[arg-type]
    own_runner, _ = await runtime._runner_factory(own.id, None)  # type: ignore[arg-type]
    unattended, _ = await runtime._runner_factory(plain.id, None, forced_mode="proactive")  # type: ignore[arg-type]

    settings = runtime.settings.model_copy(deep=True)
    settings.permissions.mode = Mode.FULL
    settings.permissions.allow = ["shell(npm test)"]
    await runtime.save_settings(settings)

    assert plain_runner.executor.policy.mode is Mode.FULL
    assert any("npm test" in str(r) for r in plain_runner.executor.policy.rules or [])  # reglas nuevas
    assert own_runner.executor.policy.mode is Mode.PLAN  # el modo de la conversacion manda
    assert unattended.executor.policy.mode is Mode.FULL  # tambien lo desatendido deja de preguntar

    settings = runtime.settings.model_copy(deep=True)
    settings.permissions.mode = Mode.AUTO
    await runtime.save_settings(settings)
    assert unattended.executor.policy.mode is Mode.PROACTIVE  # en cualquier otro modo, aparca


async def test_full_mode_does_not_widen_automations(make_runtime):
    runtime = await _live_runtime(make_runtime)
    conv = await runtime.store.create_conversation(mode="full")
    runner, _ = await runtime._runner_factory(  # type: ignore[arg-type]
        conv.id, None, forced_mode="proactive", tools=frozenset({"read_file"})
    )
    await runtime.refresh_live_policies()
    assert runner.executor.policy.mode is Mode.PROACTIVE
    assert runner.executor.registry.names() == ["read_file"]


async def test_a_mode_change_while_the_answer_starts_is_not_lost(make_runtime):
    runtime = await _live_runtime(make_runtime)
    conv = await runtime.store.create_conversation()
    original = runtime.conversation_context

    async def slow_context(settings):  # type: ignore[no-untyped-def]
        # El usuario cambia el modo justo mientras se carga la conversacion.
        await runtime.store.update_conversation(conv.id, settings={"mode": "auto"})
        await runtime.refresh_live_policies(conv.id)
        return await original(settings)

    runtime.conversation_context = slow_context  # type: ignore[method-assign]
    runner, _ = await runtime._runner_factory(conv.id, None)  # type: ignore[arg-type]
    assert runner.executor.policy.mode is Mode.AUTO


@pytest.mark.parametrize("rule", [None, "ask", "deny"])
async def test_switching_to_full_mode_answers_what_was_waiting(make_runtime, workspace, rule):
    def writer(request: ModelRequest):
        if request.messages[-1].tool_results:
            return [PTextDelta(text="Listo.")]
        return [PToolCall(id="w", name="write_file", input={"path": "a.txt", "content": "x"})]

    runtime = await make_runtime(FakeProvider(writer))
    runtime.overrides.mode = None
    conv = await runtime.store.create_conversation()
    run_id = await runtime.runs.start(conv.id, Message.user("escribe"))
    async for _, event in runtime.runs.subscribe(run_id):
        if isinstance(event, PermissionRequested):
            break
    if rule:
        setattr(runtime.settings.permissions, rule, ["write_file"])
    await runtime.store.update_conversation(conv.id, settings={"mode": "full"})
    await runtime.refresh_live_policies(conv.id)
    if rule:  # tus reglas mandan: sigue esperando tu respuesta
        [request] = runtime.runs.pending_permissions(run_id)
        runtime.runs.resolve_permission(run_id, request.request_id, allowed=False)
    assert await asyncio.wait_for(runtime.runs.wait(run_id), 10) == "finished"
    assert (workspace / "a.txt").exists() is (rule is None)
