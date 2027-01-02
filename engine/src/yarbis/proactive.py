"""Modo proactivo: tareas programadas (cron) y notificaciones.

Cada tarea corre en su propia conversacion con el modo `proactive`: puede leer y
avisar; cualquier otra accion queda aparcada (permiso pendiente) hasta que el
usuario la apruebe desde la app o Telegram, o vence y se deniega.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time as clock
from collections.abc import Awaitable, Callable
from datetime import datetime, time, timedelta
from typing import TYPE_CHECKING, Any

from croniter import croniter

from yarbis.config import ScheduledTask
from yarbis.core.events import (
    Event,
    MessageCompleted,
    PermissionRequested,
    PermissionResolved,
    RunFailed,
    RunFinished,
)
from yarbis.core.messages import Message
from yarbis.core.run_manager import ConversationBusyError, RunState
from yarbis.followups import BUSY_RETRY, is_silent, next_due, trigger_text
from yarbis.storage import FollowupInfo, NotificationInfo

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


def _last_answer(state: RunState) -> str:
    for _, event in reversed(state.events):
        if isinstance(event, MessageCompleted) and event.message.role == "assistant" and event.message.text:
            return event.message.text
    return ""


class Scheduler:
    def __init__(self, runtime: Runtime) -> None:
        self.runtime = runtime
        self._next: dict[str, tuple[str, datetime]] = {}
        self._task: asyncio.Task[None] | None = None
        self._watching: set[asyncio.Task[None]] = set()
        self._budget_lock = asyncio.Lock()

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
        if self.runtime.settings.proactive.followups_enabled:
            for followup in await self.runtime.store.due_followups(now):
                run_id = await self.run_followup(followup, now=now)
                if run_id:
                    started.append(run_id)
        return started

    # ----------------------------------------------------------- seguimientos

    async def run_followup(self, followup: FollowupInfo, *, now: datetime | None = None) -> str | None:
        """Lanza un seguimiento en su conversacion y deja programada la siguiente vez."""
        now = now or now_local()
        store = self.runtime.store
        if await store.get_conversation(followup.conversation_id) is None:
            await store.update_followup(followup.id, status="cancelled")
            return None
        if followup.status != "active":
            return None
        if self.runtime.runs.active_run(followup.conversation_id) is not None:
            # Estas hablando en ese chat (o ya corre algo): se reintenta en un rato, sin gastar
            # presupuesto.
            await store.update_followup(followup.id, due_at=now + BUSY_RETRY)
            return None
        if not await self.reserve_run(now):
            await store.update_followup(followup.id, due_at=now + timedelta(hours=1))
            return None
        hours = self.runtime.settings.proactive.approval_hours
        try:
            run_id = await self.runtime.runs.start(
                followup.conversation_id,
                Message.user(trigger_text(followup)),
                approval_timeout=hours * 3600,
                mode="proactive",
                on_done=self.forget_if_silent,
            )
        except ConversationBusyError:
            # Estas hablando en ese chat (o ya corre algo): se reintenta en un rato.
            await self.refund_run(now)
            await store.update_followup(followup.id, due_at=now + BUSY_RETRY)
            return None
        following = next_due(followup, now)
        await store.update_followup(
            followup.id,
            runs=followup.runs + 1,
            last_run_at=now,
            due_at=following or followup.due_at,
            status="active" if following else "done",
        )
        task = asyncio.create_task(self._settle_followup(followup.id, run_id), name=f"followup-{run_id}")
        self._watching.add(task)
        task.add_done_callback(self._watching.discard)
        return run_id

    async def forget_if_silent(self, state: RunState) -> None:
        """Sin novedades: no deja rastro en el chat. Antes de soltar la conversacion, para que lo
        que escribas mientras tanto no arranque con esos mensajes a medio borrar."""
        if not is_silent(_last_answer(state)):
            return
        try:
            await self.runtime.store.delete_run_messages(state.conversation_id, state.run_id)
        except Exception:  # quedan a la vista, pero el seguimiento no ha fallado
            log.exception("No se pudo limpiar el seguimiento de %s", state.conversation_id)

    async def _settle_followup(self, followup_id: int, run_id: str) -> None:
        """Al terminar: anota el resultado."""
        try:
            status = await self.runtime.runs.wait(run_id)
            result = "failed" if status == "failed" else "reported"
            if status == "finished" and is_silent(_last_answer(self.runtime.runs.get(run_id))):
                result = "silent"
            await self.runtime.store.update_followup(followup_id, last_result=result)
        except Exception:
            log.exception("No se pudo cerrar el seguimiento %s", followup_id)

    async def settle(self) -> None:
        """Espera a que se cierren los seguimientos en curso (pruebas)."""
        while self._watching:
            await asyncio.gather(*list(self._watching), return_exceptions=True)

    # -------------------------------------------------------------- ejecucion

    async def _state(self) -> dict[str, dict[str, Any]]:
        return dict(await self.runtime.store.get_setting(STATE_KEY, {}) or {})

    async def reserve_run(self, now: datetime) -> bool:
        """Aparta una ejecucion del presupuesto de hoy (tareas, seguimientos y automatizaciones)."""
        key = f"proactive_runs:{now.astimezone().date().isoformat()}"
        async with self._budget_lock:
            used = int(await self.runtime.store.get_setting(key, 0) or 0)
            if used >= self.runtime.settings.proactive.max_runs_per_day:
                return False
            await self.runtime.store.set_setting(key, used + 1)
            return True

    async def refund_run(self, now: datetime) -> None:
        """Al final no arranco nada: se devuelve."""
        key = f"proactive_runs:{now.astimezone().date().isoformat()}"
        async with self._budget_lock:
            used = int(await self.runtime.store.get_setting(key, 0) or 0)
            await self.runtime.store.set_setting(key, max(0, used - 1))

    last_answer = staticmethod(_last_answer)

    async def run_task(self, task: ScheduledTask, *, now: datetime | None = None) -> str | None:
        now = now or now_local()
        store = self.runtime.store
        if not await self.reserve_run(now):
            await self.runtime.notifier.notify(
                "budget", "Presupuesto diario agotado", f"No se ejecuto la tarea «{task.name}» hoy."
            )
            return None
        state = await self._state()
        entry = state.get(task.id, {})
        conversation_id = entry.get("conversation_id")
        if not conversation_id or await store.get_conversation(conversation_id) is None:
            conv = await store.create_conversation(f"Tarea: {task.name}", origin="schedule")
            conversation_id = conv.id
        hours = self.runtime.settings.proactive.approval_hours
        message = Message.user(f"[Tarea programada «{task.name}», {now:%Y-%m-%d %H:%M}]\n{task.prompt}")
        try:
            # Desatendida: modo proactivo, salvo «Todo permitido» o «Plan» (Runtime._run_mode).
            run_id = await self.runtime.runs.start(
                conversation_id, message, approval_timeout=hours * 3600, mode="proactive"
            )
        except ConversationBusyError:
            await self.refund_run(now)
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
        for task in list(self._watching):
            task.cancel()
        await asyncio.gather(*list(self._watching), return_exceptions=True)
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None


PRESENCE_TTL = 75.0  # segundos sin latido para dar por cerrada una ventana
AWAY_POLL = 3.0  # cada cuanto se revisa si ya te fuiste, con un aviso en espera


class Presence:
    """Que conversacion esta mirando cada ventana de la app (escritorio, movil...).

    Sirve para avisar solo cuando nadie la esta viendo: si estas delante, la respuesta
    ya aparece en pantalla y un aviso sobraria.
    """

    def __init__(self, ttl: float = PRESENCE_TTL) -> None:
        self.ttl = ttl
        # cliente -> (conversacion, caduca, ultimo latido)
        self._clients: dict[str, tuple[str | None, float, float]] = {}

    def update(self, client_id: str, conversation_id: str | None, visible: bool) -> None:
        if visible:
            now = clock.monotonic()
            self._clients[client_id] = (conversation_id, now + self.ttl, now)
        else:
            self._clients.pop(client_id, None)

    def watching(self, conversation_id: str, *, since: float | None = None) -> bool:
        """Alguien la tiene delante. Con `since`, solo cuenta quien dio senales despues.

        Un latido viejo no prueba que sigas ahi: al salir de la app en el iPhone, iOS la
        congela antes de que avise «me fui», y el motor te cree presente hasta que caduca.
        """
        now = clock.monotonic()
        self._clients = {k: v for k, v in self._clients.items() if v[1] > now}
        return any(
            conv == conversation_id and (since is None or seen > since)
            for conv, _, seen in self._clients.values()
        )


class Notifier:
    """Convierte eventos de ejecuciones desatendidas en notificaciones y las reparte."""

    def __init__(self, runtime: Runtime) -> None:
        self.runtime = runtime
        self.sinks: list[Sink] = []
        self.presence = Presence()
        self.poll = AWAY_POLL
        self._waiting: set[asyncio.Task[None]] = set()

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
        if isinstance(event, PermissionResolved):
            # Ya respondido (o vencido): el aviso de aprobacion deja de estar pendiente.
            await self.runtime.store.mark_notifications_read(request_id=event.request_id)
            return
        if not isinstance(event, PermissionRequested | RunFinished | RunFailed):
            return
        if state.voice and isinstance(event, RunFinished):
            # Modo voz y «Oye Yarbis»: la respuesta ya se oyo en voz alta. Un fallo si avisa
            # (a media respuesta no siempre se dice) y un permiso tambien.
            return
        conv = await self.runtime.store.get_conversation(state.conversation_id)
        settings = conv.settings if conv else {}
        if settings.get("temporary"):
            return  # un chat temporal no deja avisos (llevarian su texto)
        origin = settings.get("origin")
        if origin not in ("schedule", "telegram"):
            # Conversacion de la app: avisar solo si nadie la tiene delante.
            if not self.runtime.settings.proactive.notify_app_runs:
                return
            if self.presence.watching(state.conversation_id):
                # Puede ser un latido viejo (saliste hace poco): se decide cuando se sepa.
                self._wait_until_away(state, event, conv, origin)
                return
        await self._deliver(state, event, conv, origin)

    def _wait_until_away(self, state: RunState, event: Event, conv: Any, origin: str | None) -> None:
        task = asyncio.create_task(self._when_away(state, event, conv, origin, clock.monotonic()))
        self._waiting.add(task)
        task.add_done_callback(self._waiting.discard)

    async def _when_away(
        self, state: RunState, event: Event, conv: Any, origin: str | None, since: float
    ) -> None:
        """Aviso en espera mientras la conversacion parece estar a la vista.

        - Si dejas de mirarla (ventana oculta, otra conversacion o el latido caduca), avisa.
        - Un permiso espera mientras siga pendiente: si lo respondes, ya no hace falta.
        - Una respuesta se descarta en cuanto llega un latido nuevo: la viste en pantalla.
        """
        approval = event if isinstance(event, PermissionRequested) else None
        conversation_id = state.conversation_id
        try:
            while True:
                await asyncio.sleep(self.poll)
                if approval is not None:
                    # Respondido (aunque el que espera aun no lo haya retirado): ya no avisa.
                    future = state.pending.get(approval.request_id)
                    if future is None or future.done():
                        return
                if not self.presence.watching(conversation_id):
                    await self._deliver(state, event, conv, origin)
                    return
                if approval is None and self.presence.watching(conversation_id, since=since):
                    return
        except Exception:
            log.exception("No se pudo entregar un aviso en espera")

    async def settle(self) -> None:
        """Espera a que se decidan los avisos en espera (pruebas)."""
        while self._waiting:
            await asyncio.gather(*list(self._waiting), return_exceptions=True)

    async def close(self) -> None:
        for task in list(self._waiting):
            task.cancel()
        await asyncio.gather(*list(self._waiting), return_exceptions=True)

    async def _deliver(self, state: RunState, event: Event, conv: Any, origin: str | None) -> None:
        ids = {"conversation_id": state.conversation_id, "run_id": state.run_id}
        title = conv.title if conv else "Yarbis"
        if isinstance(event, PermissionRequested):
            body = f"{event.tool}: {summarize(event.input)}"
            await self.notify("approval", f"Aprobar en «{title}»", body, request_id=event.request_id, **ids)
            return
        if origin == "telegram":
            return  # la respuesta ya llega por Telegram
        if isinstance(event, RunFailed):
            await self.notify("task", f"Fallo «{title}»", event.error, **ids)
            return
        if isinstance(event, RunFinished) and event.stop_reason == "cancelled":
            return
        # La de esta ejecucion: un seguimiento sin novedades ya no esta en la base.
        answer = _last_answer(state)
        if is_silent(answer):
            return  # seguimiento sin novedades: no hay nada que contar
        kind = "task" if origin == "schedule" else "reply"
        limit = 3500 if origin == "schedule" else 400
        await self.notify(kind, title, summarize(answer or "(sin respuesta)", limit), **ids)
