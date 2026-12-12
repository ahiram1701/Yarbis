"""Modo proactivo: tareas programadas (cron) y notificaciones.

Cada tarea corre en su propia conversacion con el modo `proactive`: puede leer y
avisar; cualquier otra accion queda aparcada (permiso pendiente) hasta que el
usuario la apruebe desde la app o Telegram, o vence y se deniega.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, time
from typing import TYPE_CHECKING, Any

from croniter import croniter

from yarbis.config import ScheduledTask
from yarbis.core.events import Event, PermissionRequested, RunFailed, RunFinished
from yarbis.core.messages import Message
from yarbis.core.run_manager import ConversationBusyError, RunState
from yarbis.storage import NotificationInfo

if TYPE_CHECKING:
    from yarbis.runtime import Runtime

log = logging.getLogger(__name__)

STATE_KEY = "scheduler_state"
TICK_SECONDS = 20
# Destino de las notificaciones (Telegram...): recibe la notificacion y si es hora de silencio.
Sink = Callable[[NotificationInfo, bool], Awaitable[None]]


def now_local() -> datetime:
    return datetime.now().astimezone()


def valid_schedule(expression: str) -> bool:
    return croniter.is_valid(expression)


def next_run(expression: str, after: datetime) -> datetime:
    return croniter(expression, after).get_next(datetime)


def in_quiet_hours(moment: datetime, start: str, end: str) -> bool:
    if not start or not end:
        return False
    begin, finish = time.fromisoformat(start), time.fromisoformat(end)
    current = moment.time().replace(tzinfo=None)
    if begin <= finish:
        return begin <= current < finish
    return current >= begin or current < finish  # cruza la medianoche


def summarize(value: Any, limit: int = 300) -> str:
    text = value if isinstance(value, str) else repr(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


class Scheduler:
    def __init__(self, runtime: Runtime) -> None:
        self.runtime = runtime
        self._next: dict[str, tuple[str, datetime]] = {}
        self._task: asyncio.Task[None] | None = None

    # ------------------------------------------------------------- calendario

    def tasks(self) -> list[ScheduledTask]:
        return [t for t in self.runtime.settings.proactive.tasks if t.enabled and valid_schedule(t.schedule)]

    def reschedule(self, now: datetime | None = None, *, keep: bool = True) -> None:
        """Recalcula el calendario al arrancar o al cambiar los ajustes.

        Una tarea que conserva su horario mantiene su siguiente ejecucion."""
        now = now or now_local()
        fresh: dict[str, tuple[str, datetime]] = {}
        for task in self.tasks():
            current = self._next.get(task.id) if keep else None
            same = current is not None and current[0] == task.schedule
            fresh[task.id] = current if same and current else (task.schedule, next_run(task.schedule, now))
        self._next = fresh

    def upcoming(self) -> dict[str, datetime]:
        return {task_id: when for task_id, (_, when) in self._next.items()}

    async def tick(self, now: datetime | None = None) -> list[str]:
        """Lanza las tareas vencidas; devuelve los run_id iniciados."""
        now = now or now_local()
        self.reschedule(now)
        started: list[str] = []
        for task in self.tasks():
            _, due = self._next[task.id]
            if due > now:
                continue
            self._next[task.id] = (task.schedule, next_run(task.schedule, now))
            run_id = await self.run_task(task, now=now)
            if run_id:
                started.append(run_id)
        return started

    # -------------------------------------------------------------- ejecucion

    async def _state(self) -> dict[str, dict[str, Any]]:
        return dict(await self.runtime.store.get_setting(STATE_KEY, {}) or {})

    async def _budget_left(self, now: datetime) -> bool:
        key = f"proactive_runs:{now.date().isoformat()}"
        used = int(await self.runtime.store.get_setting(key, 0) or 0)
        if used >= self.runtime.settings.proactive.max_runs_per_day:
            return False
        await self.runtime.store.set_setting(key, used + 1)
        return True

    async def run_task(self, task: ScheduledTask, *, now: datetime | None = None) -> str | None:
        now = now or now_local()
        store = self.runtime.store
        if not await self._budget_left(now):
            await self.runtime.notifier.notify(
                "budget", "Presupuesto diario agotado", f"No se ejecuto la tarea «{task.name}» hoy."
            )
            return None
        state = await self._state()
        entry = state.get(task.id, {})
        conversation_id = entry.get("conversation_id")
        if not conversation_id or await store.get_conversation(conversation_id) is None:
            conv = await store.create_conversation(f"Tarea: {task.name}", mode="proactive", origin="schedule")
            conversation_id = conv.id
        hours = self.runtime.settings.proactive.approval_hours
        message = Message.user(f"[Tarea programada «{task.name}», {now:%Y-%m-%d %H:%M}]\n{task.prompt}")
        try:
            run_id = await self.runtime.runs.start(conversation_id, message, approval_timeout=hours * 3600)
        except ConversationBusyError:
            log.info("La tarea %s sigue en curso; se salta esta vez", task.id)
            return None
        state[task.id] = {"conversation_id": conversation_id, "last_run": now.isoformat(), "run_id": run_id}
        await store.set_setting(STATE_KEY, state)
        return run_id

    async def last_runs(self) -> dict[str, dict[str, Any]]:
        return await self._state()

    # ---------------------------------------------------------------- bucle

    def start(self) -> None:
        if self._task is None:
            self.reschedule()
            self._task = asyncio.create_task(self._loop(), name="scheduler")

    async def _loop(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception:
                log.exception("Fallo el planificador")
            await asyncio.sleep(TICK_SECONDS)

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None


class Notifier:
    """Convierte eventos de ejecuciones desatendidas en notificaciones y las reparte."""

    def __init__(self, runtime: Runtime) -> None:
        self.runtime = runtime
        self.sinks: list[Sink] = []

    async def notify(self, kind: str, title: str, body: str, **ids: str | None) -> NotificationInfo:
        info = await self.runtime.store.add_notification(kind, title, body, **ids)
        proactive = self.runtime.settings.proactive
        quiet = in_quiet_hours(now_local(), proactive.quiet_start, proactive.quiet_end)
        for sink in list(self.sinks):
            try:
                await sink(info, quiet)
            except Exception:
                log.exception("No se pudo entregar la notificacion %s", info.id)
        return info

    async def on_event(self, state: RunState, event: Event) -> None:
        if not isinstance(event, PermissionRequested | RunFinished | RunFailed):
            return
        conv = await self.runtime.store.get_conversation(state.conversation_id)
        origin = (conv.settings if conv else {}).get("origin")
        if origin not in ("schedule", "telegram"):
            return  # la app ya lo muestra en vivo
        ids = {"conversation_id": state.conversation_id, "run_id": state.run_id}
        title = conv.title if conv else "Yarbis"
        if isinstance(event, PermissionRequested):
            body = f"{event.tool}: {summarize(event.input)}"
            await self.notify("approval", f"Aprobar en «{title}»", body, request_id=event.request_id, **ids)
        elif origin == "schedule":
            if isinstance(event, RunFailed):
                await self.notify("task", f"Fallo «{title}»", event.error, **ids)
                return
            messages = await self.runtime.store.load_messages(state.conversation_id)
            answer = next((m.text for m in reversed(messages) if m.role == "assistant" and m.text), "")
            await self.notify("task", title, summarize(answer or "(sin respuesta)", 3500), **ids)
