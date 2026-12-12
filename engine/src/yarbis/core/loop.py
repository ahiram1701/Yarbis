"""Bucle del agente: modelo -> herramientas -> modelo, hasta terminar."""

from __future__ import annotations

from dataclasses import dataclass

from yarbis.core.events import MessageCompleted, TextDelta, ThinkingDelta, Usage
from yarbis.core.messages import ContentBlock, Message, TextBlock, ThinkingBlock, ToolUseBlock
from yarbis.providers.base import (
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


class AgentRunner:
    def __init__(self, provider: ModelProvider, executor: ToolExecutor, config: AgentConfig) -> None:
        self.provider = provider
        self.executor = executor
        self.config = config

    async def run(self, history: list[Message], ctx: ToolContext, emit: Emit) -> str:
        """Ejecuta turnos sobre `history` (que se va ampliando) y devuelve el motivo de parada."""
        tools = self.executor.registry.specs()
        for _ in range(self.config.max_turns):
            request = ModelRequest(
                model=self.config.model,
                system=self.config.system_prompt,
                messages=history,
                tools=tools,
                max_tokens=self.config.max_tokens,
                temperature=self.config.temperature,
            )
            text: list[str] = []
            thinking: list[str] = []
            calls: list[ToolUseBlock] = []
            stop = "end_turn"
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
                        await emit(
                            Usage(
                                run_id=ctx.run_id,
                                input_tokens=event.input_tokens,
                                output_tokens=event.output_tokens,
                            )
                        )
                    case PStop():
                        stop = event.reason

            blocks: list[ContentBlock] = []
            if thinking:
                blocks.append(ThinkingBlock(text="".join(thinking)))
            if text:
                blocks.append(TextBlock(text="".join(text)))
            blocks.extend(calls)
            assistant = Message(role="assistant", content=blocks)
            history.append(assistant)
            await emit(MessageCompleted(run_id=ctx.run_id, message=assistant))

            if not calls:
                return stop
            results = await self.executor.execute(calls, ctx, emit)
            tool_message = Message(role="user", content=list(results))
            history.append(tool_message)
            await emit(MessageCompleted(run_id=ctx.run_id, message=tool_message))
        return "max_turns"
