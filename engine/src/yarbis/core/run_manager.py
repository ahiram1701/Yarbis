"""Ejecuciones en segundo plano: cancelables, con historial de eventos y permisos pendientes."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Protocol

from yarbis.core.events import (
    TERMINAL_EVENT_TYPES,
    Event,
    MessageCompleted,
    PermissionRequested,
    RunCancelled,
    RunFailed,
    RunFinished,
    RunStarted,
)
from yarbis.core.loop import AgentRunner
from yarbis.core.messages import Message
from yarbis.providers.base import ProviderError
from yarbis.tools.base import ToolContext
from yarbis.tools.executor import PermissionAnswer

log = logging.getLogger(__name__)


class ConversationStore(Protocol):
    async def load_messages(self, conversation_id: str) -> list[Message]: ...

    async def append_message(self, conversation_id: str, message: Message, run_id: str | None) -> None: ...


# (conversacion, aprobador, modo forzado o None) -> runner listo para esa ejecucion.
RunnerFactory = Callable[..., Awaitable[tuple[AgentRunner, ToolContext]]]
# Escucha todos los eventos de todas las ejecuciones (notificaciones, Telegram...).
RunListener = Callable[["RunState", Event], Awaitable[None]]


class ConversationBusyError(RuntimeError):
    pass


class UnknownRunError(KeyError):
    pass


@dataclass
class RunState:
    run_id: str
    conversation_id: str
    events: list[tuple[int, Event]] = field(default_factory=list[tuple[int, Event]])
    subscribers: set[asyncio.Queue[tuple[int, Event]]] = field(
        default_factory=set[asyncio.Queue[tuple[int, Event]]]
    )
    pending: dict[str, asyncio.Future[PermissionAnswer]] = field(
        default_factory=dict[str, asyncio.Future[PermissionAnswer]]
    )
    task: asyncio.Task[None] | None = None
    status: str = "running"
    approval_timeout: float | None = None  # segundos; al vencer, el permiso se deniega
    mode: str | None = None  # modo de permisos forzado (p. ej. "proactive" en seguimientos)
    voice: bool = False  # el usuario habla por voz: respuestas para escuchar
    research: bool = False  # investigacion a fondo con subagentes y fuentes

    @property
    def finished(self) -> bool:
        return self.status != "running"


class RunManager:
    def __init__(self, store: ConversationStore, runner_factory: RunnerFactory, *, keep_finished: int = 50):
        self._store = store
        self._factory = runner_factory
        self._runs: dict[str, RunState] = {}
        self._active: dict[str, str] = {}  # conversation_id -> run_id
        self._keep_finished = keep_finished
        self.listeners: list[RunListener] = []

    # ------------------------------------------------------------------ consulta

    def get(self, run_id: str) -> RunState:
        try:
            return self._runs[run_id]
        except KeyError as exc:
            raise UnknownRunError(run_id) from exc

    def active_run(self, conversation_id: str) -> str | None:
        return self._active.get(conversation_id)

    @property
    def idle(self) -> bool:
        """Sin ejecuciones en curso (lo usa el actualizador para no cortar trabajo)."""
        return not self._active

    # --------------------------------------------------------------- operaciones

    async def start(
        self,
        conversation_id: str,
        message: Message,
        *,
        approval_timeout: float | None = None,
        mode: str | None = None,
        voice: bool = False,
        research: bool = False,
    ) -> str:
        if conversation_id in self._active:
            raise ConversationBusyError(f"La conversacion {conversation_id} ya tiene una ejecucion en curso.")
        run_id = uuid.uuid4().hex
        state = RunState(
            run_id=run_id,
            conversation_id=conversation_id,
            approval_timeout=approval_timeout,
            mode=mode,
            voice=voice,
            research=research,
        )
        self._runs[run_id] = state
        self._active[conversation_id] = run_id
        history = await self._store.load_messages(conversation_id)
        history.append(message)
        await self._store.append_message(conversation_id, message, run_id)
        state.task = asyncio.create_task(self._drive(state, history), name=f"run-{run_id}")
        self._prune()
        return run_id

    async def cancel(self, run_id: str) -> bool:
        state = self.get(run_id)
        if state.finished or state.task is None:
            return False
        state.task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await state.task
        return True

    def resolve_permission(
        self, run_id: str, request_id: str, *, allowed: bool, remember: bool = False
    ) -> bool:
        state = self.get(run_id)
        future = state.pending.get(request_id)  # lo retira el aprobador al terminar
        if future is None or future.done():
            return False
        future.set_result(PermissionAnswer(allowed=allowed, remember=remember))
        return True

    def pending_permissions(self, run_id: str) -> list[PermissionRequested]:
        state = self.get(run_id)
        open_ids = {key for key, future in state.pending.items() if not future.done()}
        return [e for _, e in state.events if isinstance(e, PermissionRequested) and e.request_id in open_ids]

    async def subscribe(self, run_id: str, after: int = 0) -> AsyncIterator[tuple[int, Event]]:
        """Reproduce los eventos con seq > after y sigue en vivo hasta el evento final."""
        state = self.get(run_id)
        queue: asyncio.Queue[tuple[int, Event]] = asyncio.Queue()
        backlog = [item for item in state.events if item[0] > after]
        state.subscribers.add(queue)
        try:
            last = after
            for seq, event in backlog:
                last = seq
                yield seq, event
                if event.type in TERMINAL_EVENT_TYPES:
                    return
            if state.finished:
                return
            while True:
                seq, event = await queue.get()
                if seq <= last:
                    continue
                last = seq
                yield seq, event
                if event.type in TERMINAL_EVENT_TYPES:
                    return
        finally:
            state.subscribers.discard(queue)

    async def wait(self, run_id: str) -> str:
        state = self.get(run_id)
        if state.task is not None:
            with contextlib.suppress(asyncio.CancelledError):
                await asyncio.shield(state.task)
        return state.status

    # ------------------------------------------------------------------- interno

    async def _emit(self, state: RunState, event: Event) -> None:
        if event.type in TERMINAL_EVENT_TYPES and self._active.get(state.conversation_id) == state.run_id:
            # Libera la conversacion antes de avisar: quien reaccione al final puede seguir.
            del self._active[state.conversation_id]
        if isinstance(event, PermissionRequested):
            # Pendiente antes de avisar: un cliente rapido ya puede resolverlo.
            state.pending.setdefault(event.request_id, asyncio.get_running_loop().create_future())
        seq = len(state.events) + 1
        state.events.append((seq, event))
        for queue in list(state.subscribers):
            queue.put_nowait((seq, event))
        if isinstance(event, MessageCompleted):
            await self._store.append_message(state.conversation_id, event.message, state.run_id)
        for listener in list(self.listeners):
            try:
                await listener(state, event)
            except Exception:
                log.exception("Fallo un oyente de eventos")

    async def _drive(self, state: RunState, history: list[Message]) -> None:
        async def emit(event: Event) -> None:
            await self._emit(state, event)

        async def approver(request: PermissionRequested) -> PermissionAnswer:
            future = state.pending.get(request.request_id)
            if future is None:
                future = asyncio.get_running_loop().create_future()
                state.pending[request.request_id] = future
            try:
                if state.approval_timeout is None:
                    return await future
                try:
                    return await asyncio.wait_for(asyncio.shield(future), state.approval_timeout)
                except TimeoutError:
                    return PermissionAnswer(allowed=False)
            finally:
                state.pending.pop(request.request_id, None)

        ctx = None
        try:
            extra = {k: True for k in ("voice", "research") if getattr(state, k)}
            runner, ctx = await self._factory(state.conversation_id, approver, state.mode, **extra)
            ctx.run_id = state.run_id
            ctx.conversation_id = state.conversation_id
            await emit(
                RunStarted(
                    run_id=state.run_id,
                    conversation_id=state.conversation_id,
                    model=runner.config.model,
                )
            )
            stop = await runner.run(history, ctx, emit)
            state.status = "finished"
            await emit(RunFinished(run_id=state.run_id, stop_reason=stop))
        except asyncio.CancelledError:
            state.status = "cancelled"
            for future in state.pending.values():
                future.cancel()
            await emit(RunCancelled(run_id=state.run_id))
            raise
        except Exception as exc:
            log.exception("La ejecucion %s fallo", state.run_id)
            state.status = "failed"
            # Los errores del proveedor ya vienen explicados para el usuario.
            message = str(exc) if isinstance(exc, ProviderError) else f"{type(exc).__name__}: {exc}"
            await emit(RunFailed(run_id=state.run_id, error=message))
        finally:
            if ctx is not None:
                for close in ctx.on_close:
                    try:
                        await close()
                    except Exception:
                        log.exception("Fallo al cerrar recursos de %s", state.run_id)
            if self._active.get(state.conversation_id) == state.run_id:
                del self._active[state.conversation_id]

    def _prune(self) -> None:
        finished = [rid for rid, s in self._runs.items() if s.finished]
        for run_id in finished[: max(0, len(finished) - self._keep_finished)]:
            del self._runs[run_id]
