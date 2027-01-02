"""Ejecutor central de llamadas a herramientas."""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from pydantic import BaseModel, ValidationError

from yarbis.core.events import (
    Event,
    PermissionRequested,
    PermissionResolved,
    ToolCallFinished,
    ToolCallStarted,
)
from yarbis.core.messages import ToolResultBlock, ToolUseBlock
from yarbis.permissions import PathOutsideWorkspaceError, PermissionPolicy, Risk, Rule
from yarbis.tools.base import ToolContext, ToolDefinition, ToolError, ToolOutput, ToolRegistry

MAX_OUTPUT_CHARS = 30_000
# Categorias criticas que se pueden permitir para toda una tarea.
TASK_GRANTS = frozenset({"computer"})


@dataclass(frozen=True)
class PermissionAnswer:
    allowed: bool
    remember: bool = False


Approver = Callable[[PermissionRequested], Awaitable[PermissionAnswer]]
Emit = Callable[[Event], Awaitable[None]]
AuditHook = Callable[[dict[str, object]], Awaitable[None]]
# Se llama al elegir "Permitir siempre": guarda la regla para las proximas ejecuciones.
RememberHook = Callable[[Rule], Awaitable[None]]


async def deny_all(_request: PermissionRequested) -> PermissionAnswer:
    return PermissionAnswer(allowed=False)


def truncate_output(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    head = limit * 2 // 3
    tail = limit - head
    omitted = len(text) - limit
    return f"{text[:head]}\n\n[... {omitted} caracteres omitidos ...]\n\n{text[-tail:]}"


class ToolExecutor:
    def __init__(
        self,
        registry: ToolRegistry,
        policy: PermissionPolicy,
        *,
        approver: Approver = deny_all,
        audit: AuditHook | None = None,
        on_remember: RememberHook | None = None,
    ) -> None:
        self.registry = registry
        self.policy = policy
        self.approver = approver
        self.audit = audit
        self.on_remember = on_remember

    async def execute(self, calls: list[ToolUseBlock], ctx: ToolContext, emit: Emit) -> list[ToolResultBlock]:
        """Ejecuta las llamadas en orden; las consecutivas `concurrency_safe` van en paralelo."""
        ctx.emit = emit
        results: dict[str, ToolResultBlock] = {}
        batch: list[ToolUseBlock] = []

        async def flush() -> None:
            if not batch:
                return
            async with asyncio.TaskGroup() as group:
                tasks = [group.create_task(self._execute_one(call, ctx, emit)) for call in batch]
            for call, task in zip(batch, tasks, strict=True):
                results[call.id] = task.result()
            batch.clear()

        for call in calls:
            definition = self.registry.get(call.name)
            if definition is not None and definition.concurrency_safe:
                batch.append(call)
                continue
            await flush()
            results[call.id] = await self._execute_one(call, ctx, emit)
        await flush()
        return [results[call.id] for call in calls]

    async def _execute_one(self, call: ToolUseBlock, ctx: ToolContext, emit: Emit) -> ToolResultBlock:
        await emit(ToolCallStarted(run_id=ctx.run_id, call_id=call.id, name=call.name, input=call.input))
        started = time.monotonic()
        raw, is_error = await self._run(call, ctx, emit)
        images = raw.images if isinstance(raw, ToolOutput) else []
        output = truncate_output(raw.text if isinstance(raw, ToolOutput) else raw)
        duration = int((time.monotonic() - started) * 1000)
        await emit(
            ToolCallFinished(
                run_id=ctx.run_id,
                call_id=call.id,
                name=call.name,
                output=output,
                is_error=is_error,
                duration_ms=duration,
            )
        )
        if self.audit is not None:
            await self.audit(
                {
                    "kind": "tool_call",
                    "run_id": ctx.run_id,
                    "tool": call.name,
                    "input": call.input,
                    "is_error": is_error,
                    "duration_ms": duration,
                }
            )
        return ToolResultBlock(tool_use_id=call.id, content=output, is_error=is_error, images=images)

    async def _run(self, call: ToolUseBlock, ctx: ToolContext, emit: Emit) -> tuple[str | ToolOutput, bool]:
        definition = self.registry.get(call.name)
        if definition is None:
            known = ", ".join(self.registry.names())
            return f"Herramienta desconocida: {call.name}. Disponibles: {known}", True
        if "__invalid_json__" in call.input:
            return "Los argumentos no son JSON valido. Reintenta con un objeto JSON.", True
        try:
            args = definition.args_model.model_validate(call.input)
        except ValidationError as exc:
            return f"Argumentos invalidos para {call.name}: {exc.errors(include_url=False)}", True

        allowed, reason = await self._check_permission(definition, args, call, ctx, emit)
        if not allowed:
            return f"Permiso denegado para {call.name}: {reason}", True

        try:
            output = await asyncio.wait_for(definition.call(args, ctx), timeout=definition.timeout)
        except TimeoutError:
            return f"{call.name} supero el tiempo limite de {definition.timeout:.0f} s.", True
        except (ToolError, PathOutsideWorkspaceError) as exc:
            return str(exc), True
        except Exception as exc:
            return f"{call.name} fallo: {type(exc).__name__}: {exc}", True
        return output, False

    async def _check_permission(
        self,
        definition: ToolDefinition,
        args: BaseModel,
        call: ToolUseBlock,
        ctx: ToolContext,
        emit: Emit,
    ) -> tuple[bool, str]:
        subject = definition.subject(args)
        inside = True
        if subject is not None and definition.subject_arg == "path":
            inside = ctx.workspace.contains(subject)
        decision = self.policy.decide(definition.name, definition.risk, subject, inside_workspace=inside)
        if decision.action == "allow":
            return True, decision.reason
        if decision.action == "deny":
            return False, decision.reason

        # Lo critico no se guarda nunca como regla. El control del equipo se puede permitir
        # para toda la tarea: se pregunta en la primera accion y no en cada clic.
        critical = definition.risk is Risk.CRITICAL
        grant = definition.category if critical and definition.category in TASK_GRANTS else None
        if grant is None:
            rule = None if critical else self._remember_rule(definition, subject)
            return await self._ask(definition, call, ctx, emit, decision.reason, rule, None)
        # Subagentes en paralelo pidiendo el mismo permiso de tarea: uno pregunta y los
        # demas esperan su respuesta (si lo concede, ya no vuelven a preguntar).
        async with self.policy.grant_lock(grant):
            # Mientras esperaba el turno pudo cambiar el modo (p. ej. a «Todo permitido»).
            decision = self.policy.decide(definition.name, definition.risk, subject, inside_workspace=inside)
            if decision.action != "ask":
                return decision.action == "allow", decision.reason
            if grant in self.policy.grants:
                return True, "permitido para esta tarea"
            return await self._ask(definition, call, ctx, emit, decision.reason, None, grant)

    @staticmethod
    def _remember_rule(definition: ToolDefinition, subject: str | None) -> Rule | None:
        """Regla de "Permitir siempre": las URLs valen para todo el sitio; lo demas, exacto
        (generalizar comandos de shell o codigo seria peligroso)."""
        if subject is not None and definition.subject_arg == "url":
            return Rule.for_url("allow", definition.name, subject)
        return Rule.exact("allow", definition.name, subject)

    async def _ask(
        self,
        definition: ToolDefinition,
        call: ToolUseBlock,
        ctx: ToolContext,
        emit: Emit,
        reason: str,
        rule: Rule | None,
        grant: str | None,
    ) -> tuple[bool, str]:
        request = PermissionRequested(
            run_id=ctx.run_id,
            request_id=uuid.uuid4().hex,
            call_id=call.id,
            tool=definition.name,
            input=call.input,
            risk=str(definition.risk),
            reason=reason,
            remember_rule=str(rule) if rule else None,
            task_grant=grant,
        )
        await emit(request)
        answer = await self.approver(request)
        await emit(
            PermissionResolved(
                run_id=ctx.run_id,
                request_id=request.request_id,
                allowed=answer.allowed,
                remember=answer.remember,
            )
        )
        if answer.allowed and answer.remember and grant is not None:
            self.policy.grants.add(grant)
        elif answer.allowed and answer.remember and rule is not None:
            self.policy.rules = [*(self.policy.rules or []), rule]
            if self.on_remember is not None:
                await self.on_remember(rule)
        return answer.allowed, "aprobado por el usuario" if answer.allowed else "rechazado por el usuario"
