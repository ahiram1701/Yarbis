"""Subagentes (F6): delegar subtareas en agentes con contexto propio.

Reglas:
- Un subagente usa el mismo proveedor, politica de permisos y aprobador que su
  padre: nunca escala permisos. Sus herramientas son la interseccion de las de
  su tipo con las del padre.
- Profundidad maxima MAX_DEPTH; a esa profundidad ya no puede crear mas.
- Concurrencia limitada por arbol (semaforo) y presupuesto de turnos compartido.
- Sus eventos llegan al padre envueltos en SubagentEvent, salvo los de permisos,
  que pasan tal cual para que la UI pida la aprobacion.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

from yarbis.core.events import Event, MessageCompleted, PermissionRequested, PermissionResolved, SubagentEvent
from yarbis.core.messages import Message

MAX_DEPTH = 2
DEFAULT_CONCURRENCY = 4
DEFAULT_TREE_TURNS = 80
SPAWN_TOOLS = frozenset({"spawn_agent", "wait_agents"})


@dataclass(frozen=True)
class AgentType:
    name: str
    description: str
    prompt: str
    tools: tuple[str, ...] | None = None  # None = todas las del padre
    max_turns: int = 20


def parse_agent_file(text: str, fallback_name: str) -> AgentType:
    meta: dict[str, str] = {}
    body = text
    if text.startswith("---"):
        _, header, body = text.split("---", 2)
        for line in header.strip().splitlines():
            key, _, value = line.partition(":")
            meta[key.strip()] = value.strip()
    tools = tuple(t.strip() for t in meta["tools"].split(",") if t.strip()) if meta.get("tools") else None
    return AgentType(
        name=meta.get("name", fallback_name),
        description=meta.get("description", ""),
        prompt=body.strip(),
        tools=tools,
        max_turns=int(meta.get("max_turns", 20)),
    )


def load_agent_types(
    user_dir: Path | None = None, extra_dirs: list[Path] | None = None
) -> dict[str, AgentType]:
    """Tipos integrados + plugins + los del usuario (`<home>/agents/*.md`, mismo formato)."""
    types: dict[str, AgentType] = {}
    for entry in resources.files("yarbis.agents").joinpath("builtin").iterdir():
        if entry.name.endswith(".md"):
            agent = parse_agent_file(entry.read_text(encoding="utf-8"), entry.name[:-3])
            types[agent.name] = agent
    for folder in [*(extra_dirs or []), *([user_dir] if user_dir is not None else [])]:
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.md")):
            agent = parse_agent_file(path.read_text(encoding="utf-8"), path.stem)
            types[agent.name] = agent
    return types


@dataclass
class TreeBudget:
    """Recursos compartidos por todo el arbol de agentes de una ejecucion."""

    turns_left: int = DEFAULT_TREE_TURNS
    semaphore: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(DEFAULT_CONCURRENCY))


class SubagentError(Exception):
    pass


@dataclass
class _Running:
    agent_type: str
    task: str
    future: asyncio.Task[str]


class SubagentHub:
    """Vive en ctx.extras["subagents"]; lo crea el runtime para cada ejecucion."""

    def __init__(
        self,
        *,
        build_runner: Any,  # (AgentType, depth) -> AgentRunner
        make_context: Any,  # (parent ctx, child hub) -> ToolContext
        types: dict[str, AgentType],
        depth: int = 0,
        budget: TreeBudget | None = None,
    ) -> None:
        self._build_runner = build_runner
        self._make_context = make_context
        self.types = types
        self.depth = depth
        self.budget = budget or TreeBudget()
        self._running: dict[str, _Running] = {}

    def child(self) -> SubagentHub:
        return SubagentHub(
            build_runner=self._build_runner,
            make_context=self._make_context,
            types=self.types,
            depth=self.depth + 1,
            budget=self.budget,
        )

    async def spawn(self, task: str, agent_type: str, parent_ctx: Any, emit: Any, *, background: bool) -> str:
        if self.depth >= MAX_DEPTH:
            raise SubagentError(f"Profundidad maxima de subagentes ({MAX_DEPTH}) alcanzada.")
        if agent_type not in self.types:
            raise SubagentError(
                f"Tipo de agente desconocido: {agent_type}. Disponibles: {', '.join(self.types)}"
            )
        if self.budget.turns_left <= 0:
            raise SubagentError("Presupuesto de turnos de subagentes agotado.")
        agent_id = f"{agent_type}-{uuid.uuid4().hex[:6]}"
        coro = self._run(agent_id, task, self.types[agent_type], parent_ctx, emit)
        if not background:
            return await coro
        self._running[agent_id] = _Running(agent_type, task, asyncio.create_task(coro))
        return agent_id

    async def _run(self, agent_id: str, task: str, agent: AgentType, parent_ctx: Any, emit: Any) -> str:
        async def child_emit(event: Event) -> None:
            if isinstance(event, PermissionRequested | PermissionResolved):
                await emit(event)
                return
            if isinstance(event, MessageCompleted) and event.message.role == "assistant":
                self.budget.turns_left -= 1
            await emit(
                SubagentEvent(
                    run_id=parent_ctx.run_id, agent_id=agent_id, event=event.model_dump(mode="json")
                )
            )

        async with self.budget.semaphore:
            runner = self._build_runner(agent, self.depth + 1)
            runner.config.max_turns = max(1, min(agent.max_turns, self.budget.turns_left))
            ctx = self._make_context(parent_ctx, self.child())
            await emit(
                SubagentEvent(
                    run_id=parent_ctx.run_id,
                    agent_id=agent_id,
                    event={"type": "subagent.started", "agent_type": agent.name, "task": task},
                )
            )
            history = [Message.user(task)]
            stop = await runner.run(history, ctx, child_emit)
            final = next((m.text for m in reversed(history) if m.role == "assistant" and m.text), "")
            await emit(
                SubagentEvent(
                    run_id=parent_ctx.run_id,
                    agent_id=agent_id,
                    event={"type": "subagent.finished", "stop_reason": stop, "result": final},
                )
            )
        if stop == "max_turns":
            final = f"(se quedo sin turnos) {final}".strip()
        return final or "(el subagente termino sin respuesta)"

    async def wait(self, agent_ids: list[str], wait_seconds: float) -> dict[str, str]:
        missing = [a for a in agent_ids if a not in self._running]
        if missing:
            raise SubagentError(f"Agentes desconocidos: {', '.join(missing)}")
        futures = [self._running[a].future for a in agent_ids]
        await asyncio.wait(futures, timeout=wait_seconds)
        out: dict[str, str] = {}
        for agent_id, future in zip(agent_ids, futures, strict=True):
            if not future.done():
                out[agent_id] = "(sigue trabajando)"
            elif future.cancelled():
                out[agent_id] = "(cancelado)"
            elif (exc := future.exception()) is not None:
                out[agent_id] = f"(fallo: {exc})"
            else:
                out[agent_id] = future.result()
        return out

    def describe(self) -> list[dict[str, str]]:
        return [
            {
                "id": agent_id,
                "type": r.agent_type,
                "task": r.task,
                "status": "running" if not r.future.done() else "done",
            }
            for agent_id, r in self._running.items()
        ]

    async def close(self) -> None:
        """Cancela los subagentes en segundo plano que sigan vivos."""
        pending = [r.future for r in self._running.values() if not r.future.done()]
        for future in pending:
            future.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
