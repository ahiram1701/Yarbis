"""`yarbis chat`: conversacion en el terminal."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from rich.console import Console
from rich.markdown import Markdown
from rich.prompt import Prompt

from yarbis.core.events import (
    MessageCompleted,
    PermissionRequested,
    RunCancelled,
    RunFailed,
    TextDelta,
    ToolCallFinished,
    ToolCallStarted,
)
from yarbis.core.messages import Message
from yarbis.permissions import Mode
from yarbis.providers.fake import FakeProvider
from yarbis.runtime import Overrides, Runtime

console = Console()


def _short(value: object, limit: int = 120) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= limit else text[: limit - 1] + "…"


async def _ask_permission(runtime: Runtime, event: PermissionRequested) -> None:
    console.print(
        f"\n[bold yellow]Permiso[/] {event.tool} ({event.risk}): {_short(event.input, 300)}\n"
        f"[dim]{event.reason}[/]"
    )
    answer = await asyncio.to_thread(
        Prompt.ask, "¿Permitir?", choices=["s", "n", "siempre"], default="n", console=console
    )
    runtime.runs.resolve_permission(
        event.run_id, event.request_id, allowed=answer in ("s", "siempre"), remember=answer == "siempre"
    )


async def run_turn(runtime: Runtime, conversation_id: str, text: str) -> None:
    run_id = await runtime.runs.start(conversation_id, Message.user(text))
    streamed = False
    async for _seq, event in runtime.runs.subscribe(run_id):
        match event:
            case TextDelta():
                streamed = True
                console.print(event.text, end="", markup=False, highlight=False)
            case ToolCallStarted():
                console.print(f"\n[dim]→ {event.name} {_short(event.input)}[/]")
            case ToolCallFinished():
                style = "red" if event.is_error else "dim"
                first = event.output.splitlines()[0] if event.output else ""
                console.print(f"[{style}]  ← {_short(first)}[/]")
            case PermissionRequested():
                await _ask_permission(runtime, event)
            case MessageCompleted() if (
                event.message.role == "assistant" and not streamed and event.message.text
            ):
                console.print(Markdown(event.message.text))
            case RunFailed():
                console.print(f"\n[bold red]Error:[/] {event.error}")
            case RunCancelled():
                console.print("\n[yellow]Cancelado.[/]")
            case _:
                pass
    console.print()


async def chat_loop(
    *,
    provider: str | None,
    model: str | None,
    mode: Mode | None,
    workspace: Path | None,
    fake: bool,
    home: Path | None,
) -> None:
    overrides = Overrides(model=model, mode=mode, workspace=workspace)
    if fake:
        overrides.provider = FakeProvider()
        overrides.model = model or "fake"
    runtime = await Runtime.create(home, overrides=overrides)
    try:
        settings = {"provider": provider} if provider else {}
        conversation = await runtime.store.create_conversation("Chat de terminal", **settings)
        console.print(
            f"[bold]Yarbis[/] — workspace: {runtime.workspace_path()}  (escribe /salir para terminar)"
        )
        while True:
            try:
                text = await asyncio.to_thread(Prompt.ask, "\n[bold cyan]tu[/]", console=console)
            except (EOFError, KeyboardInterrupt):
                break
            if text.strip() in ("/salir", "/exit", "/quit"):
                break
            if not text.strip():
                continue
            await run_turn(runtime, conversation.id, text)
    finally:
        await runtime.close()
