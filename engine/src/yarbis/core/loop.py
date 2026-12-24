"""Bucle del agente: modelo -> herramientas -> modelo, hasta terminar."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Protocol

from yarbis.core.compaction import Compactor
from yarbis.core.events import (
    ContextCompacted,
    Event,
    MessageCompleted,
    MessageDelivered,
    TextDelta,
    ThinkingDelta,
    ToolCallFinished,
    Usage,
)
from yarbis.core.messages import (
    INTERRUPTED,
    ContentBlock,
    Message,
    TextBlock,
    ThinkingBlock,
    ToolResultBlock,
    ToolUseBlock,
    repair_history,
)
from yarbis.providers.base import (
    ContextOverflowError,
    ModelProvider,
    ModelRequest,
    PStop,
    PTextDelta,
    PThinkingDelta,
    PToolCall,
    PUsage,
)
from yarbis.tools.base import ToolContext
from yarbis.tools.executor import Emit, ToolExecutor


@dataclass
class AgentConfig:
    model: str
    system_prompt: str = ""
    max_turns: int = 25
    max_tokens: int | None = None
    temperature: float | None = None


class Inbox(Protocol):
    """Mensajes que el usuario escribe con la ejecucion en marcha."""

    def take(self, *, final: bool) -> tuple[str, Message] | None:
        """Saca el siguiente (id, mensaje). Con `final`, si no hay ninguno deja de aceptar
        mas: mirar y cerrar es un solo paso, asi no se pierde uno de ultima hora."""
        ...


class AgentRunner:
    def __init__(
        self,
        provider: ModelProvider,
        executor: ToolExecutor,
        config: AgentConfig,
        compactor: Compactor | None = None,
    ) -> None:
        self.provider = provider
        self.executor = executor
        self.config = config
        self.compactor = compactor

    async def run(
        self,
        history: list[Message],
        ctx: ToolContext,
        emit: Emit,
        *,
        inbox: Inbox | None = None,
        keep_partial: bool = False,
    ) -> str:
        """Ejecuta turnos sobre `history` (que se va ampliando) y devuelve el motivo de parada.

        `inbox`: mensajes del usuario que se incorporan entre paso y paso.
        `keep_partial`: si se cancela, guarda lo hecho hasta ese momento."""

        async def deliver(*, final: bool = False) -> bool:
            # De uno en uno: si se cancela a mitad, los demas siguen en la cola y no se pierden.
            delivered = False
            while inbox is not None and (item := inbox.take(final=final and not delivered)) is not None:
                delivered = True
                queued_id, message = item
                history.append(message)
                await emit(MessageDelivered(run_id=ctx.run_id, queued_id=queued_id, message=message))
            return delivered

        turn = 0
        while True:
            if turn >= self.config.max_turns:
                if not await deliver(final=True):
                    return "max_turns"
                turn = 0
            turn += 1
            assistant, stop = await self._ask_model(history, ctx, emit, keep_partial=keep_partial)
            history.append(assistant)
            await emit(MessageCompleted(run_id=ctx.run_id, message=assistant))

            calls = assistant.tool_uses
            if not calls:
                if not await deliver(final=True):
                    return stop
                turn = 0
                continue
            results = await self._use_tools(calls, ctx, emit, keep_partial=keep_partial)
            tool_message = Message(role="user", content=list(results))
            history.append(tool_message)
            await emit(MessageCompleted(run_id=ctx.run_id, message=tool_message))
            if await deliver():
                turn = 0  # el usuario ha cambiado el rumbo: vuelve a tener todos los turnos

    async def _context(self, history: list[Message], ctx: ToolContext, emit: Emit) -> list[Message]:
        """Lo que se envia: el historial, o un resumen y lo reciente si no cabe."""
        compactor = self.compactor
        if compactor is None:
            return repair_history(history)
        system, tools = self.config.system_prompt, self.executor.registry.specs()
        count = await compactor.plan(history, system, tools)
        if count > 0:
            await emit(ContextCompacted(run_id=ctx.run_id, status="started"))
            done = await compactor.compact(history, count, system, tools)
            await emit(ContextCompacted(run_id=ctx.run_id, status="done" if done else "failed"))
        return repair_history(await compactor.fit(history, system, tools))

    async def _ask_model(
        self, history: list[Message], ctx: ToolContext, emit: Emit, *, keep_partial: bool
    ) -> tuple[Message, str]:
        try:
            return await self._stream(history, ctx, emit, keep_partial=keep_partial)
        except ContextOverflowError:
            if self.compactor is None:
                raise
            # La ventana real es menor de lo que decia el modelo: se resume mas y se reintenta.
            self.compactor.overflowed()
            return await self._stream(history, ctx, emit, keep_partial=keep_partial)

    async def _stream(
        self, history: list[Message], ctx: ToolContext, emit: Emit, *, keep_partial: bool
    ) -> tuple[Message, str]:
        request = ModelRequest(
            model=self.config.model,
            system=self.config.system_prompt,
            messages=await self._context(history, ctx, emit),
            tools=self.executor.registry.specs(),
            max_tokens=self.config.max_tokens,
            temperature=self.config.temperature,
        )
        text: list[str] = []
        thinking: list[str] = []
        calls: list[ToolUseBlock] = []
        stop = "end_turn"
        try:
            async for event in self.provider.stream(request):
                match event:
                    case PTextDelta():
                        text.append(event.text)
                        await emit(TextDelta(run_id=ctx.run_id, text=event.text))
                    case PThinkingDelta():
                        thinking.append(event.text)
                        await emit(ThinkingDelta(run_id=ctx.run_id, text=event.text))
                    case PToolCall():
                        calls.append(ToolUseBlock(id=event.id, name=event.name, input=event.input))
                    case PUsage():
                        if self.compactor is not None:
                            self.compactor.observe(event.input_tokens)
                        await emit(
                            Usage(
                                run_id=ctx.run_id,
                                input_tokens=event.input_tokens,
                                output_tokens=event.output_tokens,
                            )
                        )
                    case PStop():
                        stop = event.reason
        except asyncio.CancelledError:
            # Lo que ya se leia en pantalla no desaparece al recargar.
            if keep_partial and "".join(text).strip():
                partial = Message.assistant("".join(text))
                await emit(MessageCompleted(run_id=ctx.run_id, message=partial))
            raise

        blocks: list[ContentBlock] = []
        if thinking:
            blocks.append(ThinkingBlock(text="".join(thinking)))
        if text:
            blocks.append(TextBlock(text="".join(text)))
        blocks.extend(calls)
        return Message(role="assistant", content=blocks), stop

    async def _use_tools(
        self, calls: list[ToolUseBlock], ctx: ToolContext, emit: Emit, *, keep_partial: bool
    ) -> list[ToolResultBlock]:
        finished: dict[str, ToolResultBlock] = {}

        async def watch(event: Event) -> None:
            if isinstance(event, ToolCallFinished):
                finished[event.call_id] = ToolResultBlock(
                    tool_use_id=event.call_id, content=event.output, is_error=event.is_error
                )
            await emit(event)

        try:
            return await self.executor.execute(calls, ctx, watch)
        except asyncio.CancelledError:
            # Las que ya terminaron conservan su resultado: si no, el modelo podria repetirlas.
            if keep_partial:
                results: list[ContentBlock] = [
                    finished.get(c.id)
                    or ToolResultBlock(tool_use_id=c.id, content=INTERRUPTED, is_error=True)
                    for c in calls
                ]
                await emit(MessageCompleted(run_id=ctx.run_id, message=Message(role="user", content=results)))
            raise
