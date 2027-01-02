"""F8: tareas programadas, acciones aparcadas, notificaciones y Telegram."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta
from typing import Any

import httpx

from yarbis.channels.telegram import TelegramChannel, split_message
from yarbis.config import ScheduledTask
from yarbis.core.events import PermissionRequested
from yarbis.core.messages import Message
from yarbis.followups import SILENT
from yarbis.permissions import Mode
from yarbis.proactive import in_quiet_hours, next_run
from yarbis.providers.base import ModelRequest, PTextDelta, PToolCall
from yarbis.providers.fake import FakeProvider

LOCAL = datetime(2026, 12, 14, 7, 59).astimezone()  # lunes


def writer(request: ModelRequest):
    """Lee y luego intenta escribir (queda aparcado en modo proactivo)."""
    last = request.messages[-1]
    if last.tool_results:
        return [PTextDelta(text=f"Resumen listo. {last.tool_results[0].content}")]
    return [PToolCall(id="w", name="write_file", input={"path": "informe.txt", "content": "x"})]


def test_cron_and_quiet_hours():
    assert next_run("0 8 * * 1-5", LOCAL).hour == 8
    assert in_quiet_hours(LOCAL.replace(hour=23), "22:00", "08:00")
    assert in_quiet_hours(LOCAL.replace(hour=7), "22:00", "08:00")
    assert not in_quiet_hours(LOCAL.replace(hour=12), "22:00", "08:00")
    assert not in_quiet_hours(LOCAL, "", "")
    assert split_message("a" * 9000, 4000) == ["a" * 4000, "a" * 4000, "a" * 1000]


async def test_scheduled_task_runs_parks_and_notifies(make_runtime, workspace):
    runtime = await make_runtime(FakeProvider(writer))
    # Aunque el modo general sea «auto», una tarea desatendida corre siempre en proactivo.
    runtime.overrides.mode = Mode.AUTO
    task = ScheduledTask(id="informe", name="Informe diario", prompt="Haz el informe", schedule="0 8 * * *")
    settings = runtime.settings.model_copy(deep=True)
    settings.proactive.tasks = [task]
    settings.proactive.approval_hours = 0.0005  # ~2 s
    await runtime.save_settings(settings)
    runtime.scheduler.reschedule(LOCAL, keep=False)

    assert await runtime.scheduler.tick(LOCAL) == []  # aun no toca
    [run_id] = await runtime.scheduler.tick(LOCAL + timedelta(minutes=2))
    events = [e async for _, e in runtime.runs.subscribe(run_id, 0)]
    await runtime.runs.wait(run_id)  # incluye a los oyentes (notificaciones)
    asked = [e for e in events if isinstance(e, PermissionRequested)]
    assert asked and "aparcada" in asked[0].reason
    assert not (workspace / "informe.txt").exists()  # nadie aprobo: vencio y se denego

    kinds = [n.kind for n in await runtime.store.list_notifications()]
    assert kinds == ["task", "approval"]  # mas reciente primero
    [result, approval] = await runtime.store.list_notifications()
    assert result.title == "Tarea: Informe diario" and "Resumen listo" in result.body
    assert approval.request_id == asked[0].request_id

    # La siguiente ejecucion reutiliza la conversacion; no se repite en el mismo minuto.
    assert await runtime.scheduler.tick(LOCAL + timedelta(minutes=3)) == []
    state = await runtime.scheduler.last_runs()
    assert state["informe"]["conversation_id"] == events[0].conversation_id


async def test_daily_budget(make_runtime):
    runtime = await make_runtime(FakeProvider(lambda r: [PTextDelta(text="ok")]))
    settings = runtime.settings.model_copy(deep=True)
    settings.proactive.max_runs_per_day = 1
    task = ScheduledTask(id="t", name="T", prompt="p", schedule="* * * * *")
    settings.proactive.tasks = [task]
    await runtime.save_settings(settings)
    first = await runtime.scheduler.run_task(task, now=LOCAL)
    assert first is not None
    await runtime.runs.wait(first)
    assert await runtime.scheduler.run_task(task, now=LOCAL) is None
    assert (await runtime.store.list_notifications())[0].kind == "budget"


class FakeBot:
    """API de Telegram simulada: guarda lo enviado y sirve las actualizaciones encoladas."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, dict[str, Any]]] = []
        self.updates: list[dict[str, Any]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[-1]
        payload = json.loads(request.content or b"{}")
        if method == "getUpdates":
            result: Any = [u for u in self.updates if u["update_id"] >= payload.get("offset", 0)]
        else:
            self.sent.append((method, payload))
            result = {"message_id": len(self.sent)}
        return httpx.Response(200, json={"ok": True, "result": result})

    def texts(self) -> list[str]:
        return [p["text"] for m, p in self.sent if m == "sendMessage"]


async def test_telegram_pairing_chat_and_inline_approval(make_runtime, workspace):
    runtime = await make_runtime(FakeProvider(writer), mode=Mode.ASK)
    bot = FakeBot()
    channel = TelegramChannel(
        runtime, "123:abc", client=httpx.AsyncClient(transport=httpx.MockTransport(bot.handler))
    )
    runtime.telegram = channel
    runtime.notifier.sinks.append(channel.deliver)
    runtime.runs.listeners.append(channel.on_event)

    def message(update_id: int, chat: int, text: str) -> dict[str, Any]:
        return {"update_id": update_id, "message": {"chat": {"id": chat}, "text": text}}

    code = channel.new_pairing_code()
    bot.updates = [
        message(1, 99, "/start 000000" if code != "000000" else "/start 111111"),
        message(2, 42, f"/start {code}"),
    ]
    await channel.poll_once(0)
    assert runtime.settings.telegram.chat_id == 42
    assert "invalido" in bot.texts()[0] and "Emparejado" in bot.texts()[1]

    bot.updates = [message(3, 99, "hola intruso"), message(4, 42, "haz el informe")]
    await channel.poll_once(0)
    for _ in range(100):  # espera al permiso con botones
        buttons = [p for m, p in bot.sent if "reply_markup" in p]
        if buttons:
            break
        await asyncio.sleep(0.02)
    keyboard = buttons[0]["reply_markup"]["inline_keyboard"][0]
    assert [b["text"] for b in keyboard] == ["Aprobar", "Denegar"]
    approve = keyboard[0]["callback_data"]

    bot.updates = [
        {
            "update_id": 5,
            "callback_query": {
                "id": "q",
                "data": approve,
                "message": {"chat": {"id": 42}, "message_id": 7, "text": "Aprobar"},
            },
        }
    ]
    await channel.poll_once(0)
    for _ in range(100):
        if any("Resumen listo" in t for t in bot.texts()):
            break
        await asyncio.sleep(0.02)
    assert (workspace / "informe.txt").read_text() == "x"
    assert any("Resumen listo" in t for t in bot.texts())
    assert ("answerCallbackQuery", {"callback_query_id": "q", "text": "Aprobado"}) in bot.sent
    assert not any("intruso" in t for t in bot.texts())  # el chat ajeno se ignora
    await channel.stop()


async def test_proactive_api(make_runtime):
    from yarbis.api.app import create_app

    runtime = await make_runtime(FakeProvider(lambda r: [PTextDelta(text="hecho")]))
    settings = runtime.settings.model_copy(deep=True)
    settings.proactive.tasks = [ScheduledTask(id="t", name="T", prompt="p", schedule="0 9 * * *")]
    await runtime.save_settings(settings)
    app = create_app(runtime, token="t")
    headers = {"Authorization": "Bearer t"}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
    ) as http:
        [status] = (await http.get("/api/proactive", headers=headers)).json()
        assert status["valid"] and status["next_run"]
        run = (await http.post("/api/proactive/t/run", headers=headers)).json()
        await runtime.runs.wait(run["run_id"])
        notes = (await http.get("/api/notifications", headers=headers)).json()
        assert notes[0]["body"] == "hecho" and not notes[0]["read"]
        await http.post("/api/notifications/read", json={}, headers=headers)
        assert all(n["read"] for n in (await http.get("/api/notifications", headers=headers)).json())
        telegram = (await http.get("/api/telegram", headers=headers)).json()
        assert telegram == {"enabled": False, "token_set": False, "running": False, "paired": False}
        assert (await http.post("/api/telegram/pairing", headers=headers)).status_code == 409


async def _paired_channel(runtime):
    bot = FakeBot()
    client = httpx.AsyncClient(transport=httpx.MockTransport(bot.handler))
    channel = TelegramChannel(runtime, "123:abc", client=client)
    runtime.settings.telegram.chat_id = 42
    runtime.runs.listeners.append(channel.on_event)
    return bot, channel


async def test_telegram_says_so_when_a_noted_message_was_not_read(make_runtime):
    runtime = await make_runtime(FakeProvider(lambda _r: [PTextDelta(text="x")] * 200, delay=0.02))
    bot, channel = await _paired_channel(runtime)
    await channel._chat("primero")
    await channel._chat("segundo")
    assert "Anotado" in bot.texts()[-1]
    await runtime.runs.cancel(runtime.runs.active_run(await channel._conversation()))
    assert "segundo" in bot.texts()[-1] and "antes de leer" in bot.texts()[-1]
    assert channel._queued == {}
    await channel.stop()


async def test_telegram_does_not_repeat_a_silent_followup(make_runtime):
    def script(request: ModelRequest):
        return [PTextDelta(text="eco" if request.messages[-1].text == "hola" else SILENT)]

    runtime = await make_runtime(FakeProvider(script, delay=0.05))
    bot, channel = await _paired_channel(runtime)
    conv = await channel._conversation()
    await runtime.runs.start(conv, Message.user("seguimiento"), mode="proactive")
    await channel._chat("hola")
    for _ in range(200):
        if "eco" in bot.texts():
            break
        await asyncio.sleep(0.02)
    assert "eco" in bot.texts()
    assert not any(SILENT in t for t in bot.texts())
    await channel.stop()


async def test_full_mode_task_never_asks(make_runtime, workspace):
    def writer(request: ModelRequest):
        if request.messages[-1].tool_results:
            return [PTextDelta(text="Listo.")]
        return [PToolCall(id="w", name="write_file", input={"path": "t.txt", "content": "x"})]

    runtime = await make_runtime(FakeProvider(writer))
    runtime.overrides.mode = None
    settings = runtime.settings.model_copy(deep=True)
    settings.permissions.mode = Mode.FULL  # la tarea no tiene modo propio: usa el de Ajustes
    await runtime.save_settings(settings)
    task = ScheduledTask(id="t", name="T", prompt="p", schedule="0 9 * * *")
    run_id = await runtime.scheduler.run_task(task)
    assert run_id and await asyncio.wait_for(runtime.runs.wait(run_id), 10) == "finished"
    assert not any(isinstance(e, PermissionRequested) for _, e in runtime.runs.get(run_id).events)
    assert (workspace / "t.txt").exists()
