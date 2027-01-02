"""El agente propone herramientas nuevas; el usuario las aprueba en la UI."""

from __future__ import annotations

import json
from typing import Annotated, Any

from pydantic import Field

from yarbis.permissions import Risk
from yarbis.tools.base import ToolContext, ToolError, tool


def _forge(ctx: ToolContext):  # type: ignore[no-untyped-def]
    forge = ctx.extras.get("forge")
    if forge is None:
        raise ToolError("La forja no esta disponible aqui.")
    return forge


@tool(risk=Risk.READ, category="forge", concurrency_safe=False, timeout=180.0)
async def forge_propose_tool(
    name: Annotated[
        str, Field(description="snake_case, p. ej. 'csv_summary' (se registrara como forged_<name>)")
    ],
    description: Annotated[str, Field(min_length=10, description="Que hace y cuando usarla")],
    parameters: Annotated[
        dict[str, Any],
        Field(description="JSON Schema de los argumentos: {'type':'object','properties':{...}}"),
    ],
    code: Annotated[str, Field(description="tool.py: define run(**argumentos) -> str | dict")],
    tests: Annotated[
        str, Field(description="test_tool.py: funciones test_* que importan 'from tool import run'")
    ],
    network: Annotated[list[str], Field(description="Hosts a los que necesita conectarse")] = [],  # noqa: B006
    fs_read: Annotated[list[str], Field(description="Rutas del workspace que necesita leer")] = [],  # noqa: B006
    fs_write: Annotated[list[str], Field(description="Rutas del workspace que necesita escribir")] = [],  # noqa: B006
    subprocess: Annotated[bool, Field(description="Si necesita lanzar procesos")] = False,
    *,
    ctx: ToolContext,
) -> str:
    """Crea una herramienta nueva: la comprueba, ejecuta sus tests en el sandbox y,
    si pasan, la deja en cuarentena hasta que el usuario la apruebe (en modo
    «Todo permitido» se aprueba sola).

    Pide solo las capacidades imprescindibles: todo lo no declarado se bloquea.
    Si falla, corrige y vuelve a proponer (se crea otra version)."""
    from yarbis.forge import Capabilities, ForgeError, SandboxPolicy

    caps = Capabilities(network=network, fs_read=fs_read, fs_write=fs_write, subprocess=subprocess)
    try:
        policy = SandboxPolicy(network=network, subprocess=subprocess)
        policy.read = [str(ctx.workspace.resolve(p)) for p in fs_read]
        policy.write = [str(ctx.workspace.resolve(p)) for p in fs_write]
        entry = await _forge(ctx).propose(
            name=name,
            description=description,
            parameters=parameters,
            code=code,
            test_code=tests,
            capabilities=caps,
            policy=policy,
        )
    except ForgeError as exc:
        raise ToolError(str(exc)) from exc
    if entry.status == "quarantined":
        passed = sum(1 for t in entry.tests if t.get("ok"))
        if ctx.full_mode:
            _forge(ctx).set_status(name, entry.version, "approved")
            if ctx.store is not None:
                await ctx.store.audit(
                    "forge.approved", {"name": name, "version": entry.version, "auto": "modo todo permitido"}
                )
            return (
                f"{name} v{entry.version}: {passed} tests OK. APROBADA por el modo «Todo permitido»: podras "
                f"usarla como forged_{name} desde tu proxima respuesta, no en esta."
            )
        return (
            f"{name} v{entry.version}: {passed} tests OK. Queda en CUARENTENA: el usuario debe revisarla y "
            "aprobarla en Ajustes > Herramientas antes de poder usarla."
        )
    failures = [t for t in entry.tests if not t.get("ok")]
    detail = "\n".join(entry.checks + [f"{t['name']}: {t.get('error', '')}" for t in failures])
    raise ToolError(f"{name} v{entry.version} no paso las comprobaciones:\n{detail}")


@tool(risk=Risk.READ, category="forge")
def forge_list(*, ctx: ToolContext) -> str:
    """Lista las herramientas forjadas y su estado."""
    entries = _forge(ctx).list()
    rows = [
        {"name": e.name, "version": e.version, "status": e.status, "risk": e.capabilities.risk()}
        for e in entries
    ]
    return json.dumps(rows, ensure_ascii=False, indent=1) if rows else "No hay herramientas forjadas."
