"""Automatizaciones desde el chat: Yarbis las propone y el usuario las activa (en modo «Todo
permitido» se activan solas)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field, ValidationError

from yarbis.permissions import Risk
from yarbis.tools.base import ToolContext, ToolError, tool


def _engine(ctx: ToolContext) -> Any:
    engine = ctx.extras.get("automations")
    if engine is None:
        raise ToolError("Las automatizaciones no estan disponibles aqui.")
    return engine


@tool(risk=Risk.READ, category="automations", concurrency_safe=False)
async def automation_propose(
    name: Annotated[str, Field(min_length=1, max_length=80, description="Nombre corto")],
    trigger: Annotated[
        Literal["hook", "folder", "startup", "watch_web", "watch_tool"],
        Field(
            description="hook: otra app o script llama a Yarbis, al instante; folder: archivo nuevo o "
            "cambiado, en segundos; startup: al arrancar Yarbis; watch_web: una pagina cambia; "
            "watch_tool: cambia lo que devuelve una herramienta MCP de solo lectura (correo, agenda...)"
        ),
    ],
    instructions: Annotated[
        str, Field(max_length=4000, description="Que contarle al usuario cuando pase, autocontenido")
    ] = "",
    only_notify: Annotated[bool, Field(description="Avisar sin leerlo ni usar el modelo")] = False,
    folder: Annotated[str, Field(description="folder: ruta completa")] = "",
    pattern: Annotated[str, Field(description="folder: que archivos, p. ej. *.pdf")] = "*",
    recursive: Annotated[bool, Field(description="folder: incluir subcarpetas")] = False,
    url: Annotated[str, Field(description="watch_web: pagina http(s)")] = "",
    tool_name: Annotated[str, Field(description="watch_tool: nombre exacto (mcp__...)")] = "",
    tool_args: Annotated[dict[str, Any] | None, Field(description="watch_tool: sus argumentos")] = None,
    every_minutes: Annotated[int, Field(ge=1, le=10080, description="watch_*: cada cuanto mirar")] = 15,
    match_line: Annotated[
        str, Field(description="watch_*: comparar solo las lineas con este texto (evita falsos avisos)")
    ] = "",
    condition: Annotated[
        Literal["any", "contains", "above", "below"],
        Field(description="any: siempre; contains: aparece un texto; above/below: el primer numero"),
    ] = "any",
    condition_value: Annotated[str, Field(description="Texto o numero de la condicion")] = "",
    read_tools: Annotated[
        list[str] | None, Field(description="Herramientas MCP de solo lectura que necesita para contarlo")
    ] = None,
    *,
    ctx: ToolContext,
) -> str:
    """Prepara una automatizacion («si pasa esto, avisame»). Queda propuesta: la activa el usuario,
    salvo en modo «Todo permitido», que se activa sola.

    Usala cuando pida reaccionar a algo que ocurre. Para una hora concreta usa followup_create.
    Al dispararse solo puede leer y avisar, no escribir ni enviar nada.
    """
    from yarbis.automation_specs import AutomationSpec
    from yarbis.automations import AutomationError

    source: dict[str, Any] = {"kind": trigger}
    if trigger == "folder":
        source |= {"path": folder, "pattern": pattern, "recursive": recursive}
    elif trigger.startswith("watch"):
        source = {"kind": "watch", "every_minutes": every_minutes, "match_line": match_line}
        if trigger == "watch_web":
            source |= {"source": "web", "url": url}
        else:
            source |= {"source": "mcp", "tool": tool_name, "args": tool_args or {}}
    try:
        spec = AutomationSpec.model_validate(
            {
                "name": name,
                "trigger": source,
                "condition": {"op": condition, "value": condition_value},
                "action": {
                    "kind": "notify" if only_notify else "agent",
                    "prompt": instructions,
                    "tools": read_tools or [],
                },
            }
        )
        engine = _engine(ctx)
        info = await engine.create(spec, created_by="yarbis")
        active = ctx.full_mode and await engine.activate(info.id, info.version) is not None
    except ValidationError as exc:
        raise ToolError("; ".join(e["msg"] for e in exc.errors(include_url=False))) from exc
    except AutomationError as exc:
        raise ToolError(str(exc)) from exc
    if active:
        extra = (
            " Falta el secreto del webhook: dile que pulse «Crear secreto» en la tarjeta."
            if trigger == "hook"
            else ""
        )
        return f"Automatizacion activada (id={info.id}): «{info.name}». Ya esta en marcha.{extra}"
    return (
        f"Automatizacion propuesta (id={info.id}): «{info.name}». Aun NO esta activa: dile al usuario que "
        "la revise y la active con el boton de la tarjeta o en Ajustes → Automatizaciones."
    )


@tool(risk=Risk.READ, category="automations")
async def automation_list(*, ctx: ToolContext) -> str:
    """Lista las automatizaciones con su estado y las herramientas que se pueden vigilar."""
    engine = _engine(ctx)
    states = {"proposed": "propuesta", "active": "activa", "paused": "en pausa"}
    lines = [
        f"- {r.name} (id={r.id}) [{states[r.status]}] {r.trigger.model_dump_json(exclude_defaults=True)}"
        + (f" ultimo error: {r.last_error}" if r.last_error else "")
        for r in await engine.runtime.store.list_automations()
    ]
    tools = ", ".join(sorted(engine.read_tools())) or "ninguna"
    return "\n".join(lines or ["Sin automatizaciones."]) + f"\n\nHerramientas que puede vigilar: {tools}"


@tool(risk=Risk.READ, category="automations", concurrency_safe=False)
async def automation_pause(
    automation_id: Annotated[str, Field(description="Id de automation_list")], *, ctx: ToolContext
) -> str:
    """Pausa una automatizacion. Solo el usuario puede volver a activarla."""
    engine = _engine(ctx)
    rule = await engine.runtime.store.get_automation(automation_id)
    if rule is None:
        raise ToolError("No existe esa automatizacion: mira automation_list.")
    if rule.status == "active":
        await engine.pause(rule)
    return f"«{rule.name}» esta en pausa."
