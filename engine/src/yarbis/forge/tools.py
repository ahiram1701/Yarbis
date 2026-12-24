"""Convierte versiones aprobadas de la forja en ToolDefinition ejecutables."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, create_model

from yarbis.forge import FORGED_PREFIX, ForgedVersion
from yarbis.forge.sandbox import DEFAULT_TIMEOUT, SandboxError, SandboxPolicy, run_sandboxed
from yarbis.permissions import Risk
from yarbis.tools.base import ToolContext, ToolDefinition, ToolError

_JSON_TYPES: dict[str, Any] = {
    "string": str,
    "integer": int,
    "number": float,
    "boolean": bool,
    "array": list[Any],
    "object": dict[str, Any],
}


def args_model_from_schema(name: str, schema: dict[str, Any]) -> type[BaseModel]:
    """Modelo pydantic a partir de un JSON Schema plano (propiedades de primer nivel)."""
    props: dict[str, Any] = schema.get("properties", {}) or {}
    required = set(schema.get("required", []) or [])
    fields: dict[str, Any] = {}
    for prop, spec in props.items():
        py_type = _JSON_TYPES.get(str(spec.get("type", "string")), Any)
        description = spec.get("description")
        if prop in required:
            fields[prop] = (py_type, Field(description=description))
        else:
            fields[prop] = (py_type | None, Field(default=spec.get("default"), description=description))
    return create_model(f"{name}_args", __config__=ConfigDict(extra="forbid"), **fields)


def policy_for(entry: ForgedVersion, ctx: ToolContext) -> SandboxPolicy:
    caps = entry.capabilities
    # Las rutas del manifiesto son relativas al workspace y pasan por el guard.
    read = [str(ctx.workspace.resolve(p)) for p in caps.fs_read]
    write = [str(ctx.workspace.resolve(p)) for p in caps.fs_write]
    return SandboxPolicy(network=caps.network, read=read, write=write, subprocess=caps.subprocess)


def forged_definition(entry: ForgedVersion, folder: Path) -> ToolDefinition:
    model = args_model_from_schema(entry.name, entry.parameters)

    async def call(ctx: ToolContext, **kwargs: Any) -> str:
        args = {k: v for k, v in kwargs.items() if v is not None}
        try:
            response = await run_sandboxed(folder, {"mode": "call", "args": args}, policy_for(entry, ctx))
        except SandboxError as exc:
            raise ToolError(str(exc)) from exc
        if not response.get("ok"):
            raise ToolError(response.get("error", "La herramienta fallo"))
        logs = response.get("logs") or ""
        return str(response.get("result", "")) + (f"\n[salida]\n{logs}" if logs.strip() else "")

    async def func(**kwargs: Any) -> str:
        ctx = kwargs.pop("ctx")
        return await call(ctx, **kwargs)

    return ToolDefinition(
        name=f"{FORGED_PREFIX}{entry.name}",
        description=f"[forjada v{entry.version}] {entry.description}",
        risk=Risk(entry.capabilities.risk()),
        func=func,
        args_model=model,
        category="forged",
        concurrency_safe=False,
        # El limite real es el del sandbox, que mata el proceso; este margen evita cortar antes.
        timeout=DEFAULT_TIMEOUT + 30,
        wants_context=True,
    )
