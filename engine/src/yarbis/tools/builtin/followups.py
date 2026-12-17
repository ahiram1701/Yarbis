"""Seguimientos: Yarbis vuelve a esta conversacion mas tarde, por su cuenta."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field

from yarbis.followups import (
    KIND_LABEL,
    MAX_ACTIVE_PER_CHAT,
    MIN_REPEAT_MINUTES,
    FollowupError,
    effective_repeat,
    parse_when,
    validate,
)
from yarbis.permissions import Risk
from yarbis.tools.base import ToolContext, ToolError, tool


def _store(ctx: ToolContext):  # type: ignore[no-untyped-def]
    if ctx.store is None or not ctx.conversation_id:
        raise ToolError("Seguimientos no disponibles en este contexto.")
    return ctx.store


def _options(ctx: ToolContext) -> Any:
    """Ajustes proactivos vigentes (los da el runtime; None en pruebas sin runtime)."""
    getter = ctx.extras.get("followup_settings")
    return getter() if callable(getter) else None


async def _own(ctx: ToolContext, followup_id: int):  # type: ignore[no-untyped-def]
    info = await _store(ctx).get_followup(followup_id)
    if info is None or info.conversation_id != ctx.conversation_id:
        raise ToolError(f"No hay un seguimiento #{followup_id} en esta conversacion.")
    return info


def _describe(info: Any) -> str:
    when = info.due_at.astimezone().strftime("%Y-%m-%d %H:%M")
    repeat = f", cada {info.repeat_minutes} min" if info.repeat_minutes else ""
    until = f", hasta {info.until_at.astimezone():%Y-%m-%d %H:%M}" if info.until_at else ""
    done = ", hasta lograrlo" if info.until_done else ""
    return f"#{info.id} [{KIND_LABEL[info.kind]}] {when}{repeat}{until}{done}: {info.instruction}"


@tool(risk=Risk.READ, category="followups", concurrency_safe=False)
async def followup_create(
    instruction: Annotated[
        str, Field(min_length=3, max_length=1000, description="Que hacer al volver, autocontenido")
    ],
    when: Annotated[
        str, Field(description="Primera vez: ISO 8601 en hora local ('2026-12-18T09:00') o '+2h', '+1d'")
    ],
    kind: Annotated[
        Literal["remind", "check", "continue"],
        Field(
            description="remind: preguntar/recordar; check: revisar y avisar solo si hay novedades; "
            "continue: seguir trabajando"
        ),
    ] = "remind",
    repeat_minutes: Annotated[
        int | None, Field(ge=MIN_REPEAT_MINUTES, description="Repetir cada N minutos (vacio = una vez)")
    ] = None,
    until: Annotated[str | None, Field(description="Dejar de repetir en esta fecha (ISO 8601)")] = None,
    until_done: Annotated[bool, Field(description="Repetir hasta que se logre (followup_complete)")] = False,
    *,
    ctx: ToolContext,
) -> str:
    """Programa que vuelvas a esta conversacion mas tarde (recordar, revisar o seguir trabajando)."""
    store = _store(ctx)
    options = _options(ctx)
    if options is not None and (not options.followups_enabled or not options.followups_by_yarbis):
        raise ToolError("El usuario desactivo los seguimientos creados por Yarbis.")
    if len(await store.list_followups(ctx.conversation_id)) >= MAX_ACTIVE_PER_CHAT:
        raise ToolError(f"Ya hay {MAX_ACTIVE_PER_CHAT} seguimientos activos aqui: cancela o edita uno.")
    try:
        due_at = parse_when(when)
        until_at = parse_when(until) if until else None
        repeat_minutes = effective_repeat(repeat_minutes, until_done)
        validate(due_at, repeat_minutes=repeat_minutes, until_at=until_at)
    except FollowupError as exc:
        raise ToolError(str(exc)) from exc
    info = await store.add_followup(
        ctx.conversation_id,
        instruction,
        kind,
        due_at,
        repeat_minutes=repeat_minutes,
        until_at=until_at,
        until_done=until_done,
        created_by="yarbis",
    )
    return f"Seguimiento creado: {_describe(info)}. Diselo al usuario en una linea."


@tool(risk=Risk.READ, category="followups")
async def followup_list(*, ctx: ToolContext) -> str:
    """Lista los seguimientos activos de esta conversacion."""
    items = await _store(ctx).list_followups(ctx.conversation_id)
    return "\n".join(_describe(i) for i in items) or "Sin seguimientos activos."


@tool(risk=Risk.READ, category="followups", concurrency_safe=False)
async def followup_update(
    followup_id: Annotated[int, Field(description="Id del seguimiento (#N)")],
    instruction: Annotated[str | None, Field(min_length=3, max_length=1000)] = None,
    when: Annotated[str | None, Field(description="Nueva proxima vez (ISO 8601 o '+2h')")] = None,
    repeat_minutes: Annotated[int | None, Field(ge=0, description="0 = no repetir")] = None,
    *,
    ctx: ToolContext,
) -> str:
    """Cambia un seguimiento de esta conversacion (que hacer, cuando o cada cuanto)."""
    info = await _own(ctx, followup_id)
    fields: dict[str, Any] = {}
    if instruction is not None:
        fields["instruction"] = instruction
    try:
        due_at = parse_when(when) if when else info.due_at
        repeat = info.repeat_minutes if repeat_minutes is None else (repeat_minutes or None)
        validate(due_at, repeat_minutes=repeat, until_at=info.until_at)
    except FollowupError as exc:
        raise ToolError(str(exc)) from exc
    fields |= {"due_at": due_at, "repeat_minutes": repeat}
    updated = await _store(ctx).update_followup(followup_id, **fields)
    return f"Actualizado: {_describe(updated)}"


@tool(risk=Risk.READ, category="followups", concurrency_safe=False)
async def followup_cancel(
    followup_id: Annotated[int, Field(description="Id del seguimiento (#N)")], *, ctx: ToolContext
) -> str:
    """Cancela un seguimiento de esta conversacion."""
    await _own(ctx, followup_id)
    await _store(ctx).update_followup(followup_id, status="cancelled")
    return f"Seguimiento #{followup_id} cancelado."


@tool(risk=Risk.READ, category="followups", concurrency_safe=False)
async def followup_complete(
    followup_id: Annotated[int, Field(description="Id del seguimiento (#N)")], *, ctx: ToolContext
) -> str:
    """Da por logrado un seguimiento: ya no vuelve a ejecutarse."""
    await _own(ctx, followup_id)
    await _store(ctx).update_followup(followup_id, status="done")
    return f"Seguimiento #{followup_id} completado."
