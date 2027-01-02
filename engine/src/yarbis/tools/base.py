"""Registro de herramientas por decorador, con argumentos Pydantic."""

from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, get_type_hints

from pydantic import BaseModel, ConfigDict, create_model

from yarbis.core.messages import ImageBlock
from yarbis.permissions import Risk, WorkspaceGuard
from yarbis.providers.base import ToolSpec


@dataclass
class ToolContext:
    """Lo que una herramienta puede usar del entorno de la ejecucion."""

    workspace: WorkspaceGuard
    run_id: str = ""
    conversation_id: str = ""
    store: Any = None  # yarbis.storage.Store (Any para no acoplar tools a storage)
    checkpoints: Any = None  # yarbis.checkpoints.CheckpointStore
    emit: Any = None  # emisor de eventos de la ejecucion (lo fija el ejecutor)
    extras: dict[str, Any] = field(default_factory=dict[str, Any])
    on_close: list[Callable[[], Awaitable[None]]] = field(default_factory=list[Callable[[], Awaitable[None]]])

    @property
    def full_mode(self) -> bool:
        """Modo «Todo permitido» ahora mismo (puede cambiar durante la ejecucion)."""
        check = self.extras.get("full_mode")
        return check is not None and bool(check())

    def before_write(self, path: Path) -> None:
        """Llamar antes de modificar un archivo: guarda su checkpoint."""
        if self.checkpoints is not None:
            self.checkpoints.record(self.run_id, path)


@dataclass
class ToolOutput:
    """Resultado con imagenes (capturas de pantalla); el texto es lo que se ve en la tarjeta."""

    text: str
    images: list[ImageBlock] = field(default_factory=list[ImageBlock])


class ToolError(Exception):
    """Error esperado de una herramienta: su mensaje se devuelve al modelo."""


ToolFunc = Callable[..., Awaitable[str] | Awaitable[ToolOutput] | str | ToolOutput]


@dataclass
class ToolDefinition:
    name: str
    description: str
    risk: Risk
    func: ToolFunc
    args_model: type[BaseModel]
    category: str = "general"
    concurrency_safe: bool = False
    subject_arg: str | None = None
    timeout: float = 120.0
    wants_context: bool = False
    # Esquema JSON tal cual (herramientas MCP): se envia al modelo en lugar del derivado del
    # modelo pydantic; ese modelo es entonces permisivo (extra="allow") y valida el servidor.
    input_schema: dict[str, Any] | None = None

    def spec(self) -> ToolSpec:
        schema = (
            dict(self.input_schema) if self.input_schema is not None else self.args_model.model_json_schema()
        )
        schema.pop("title", None)
        return ToolSpec(name=self.name, description=self.description, input_schema=schema)

    def subject(self, args: BaseModel) -> str | None:
        if self.subject_arg is None:
            return None
        value = getattr(args, self.subject_arg, None)
        return None if value is None else str(value)

    async def call(self, args: BaseModel, ctx: ToolContext) -> str | ToolOutput:
        kwargs = {name: getattr(args, name) for name in type(args).model_fields}
        kwargs.update(args.model_extra or {})
        if self.wants_context:
            kwargs["ctx"] = ctx
        result = self.func(**kwargs)
        if inspect.isawaitable(result):
            result = await result
        return result if isinstance(result, ToolOutput) else str(result)


def tool(
    name: str | None = None,
    *,
    risk: Risk,
    category: str = "general",
    concurrency_safe: bool | None = None,
    subject: str | None = None,
    timeout: float = 120.0,
) -> Callable[[ToolFunc], ToolDefinition]:
    """Convierte una funcion en ToolDefinition.

    Los parametros (salvo `ctx`) forman el modelo de argumentos; usa
    `Annotated[tipo, Field(description=...)]` para que la descripcion llegue al
    JSON Schema. La primera linea del docstring es la descripcion de la tool.
    """

    def decorate(func: ToolFunc) -> ToolDefinition:
        hints = get_type_hints(func, include_extras=True)
        signature = inspect.signature(func)
        fields: dict[str, Any] = {}
        wants_context = False
        for param in signature.parameters.values():
            if param.name == "ctx":
                wants_context = True
                continue
            annotation = hints.get(param.name, str)
            default = ... if param.default is inspect.Parameter.empty else param.default
            fields[param.name] = (annotation, default)
        tool_name = name or func.__name__
        model_name = "".join(part.capitalize() for part in tool_name.split("_")) + "Args"
        args_model: type[BaseModel] = create_model(
            model_name, __config__=ConfigDict(extra="forbid"), **fields
        )
        description = inspect.cleandoc(func.__doc__ or tool_name)
        return ToolDefinition(
            name=tool_name,
            description=description,
            risk=risk,
            func=func,
            args_model=args_model,
            category=category,
            concurrency_safe=(risk is Risk.READ) if concurrency_safe is None else concurrency_safe,
            subject_arg=subject,
            timeout=timeout,
            wants_context=wants_context,
        )

    return decorate


class ToolRegistry:
    def __init__(self, tools: Iterable[ToolDefinition] = ()) -> None:
        self._tools: dict[str, ToolDefinition] = {}
        for definition in tools:
            self.register(definition)

    def register(self, definition: ToolDefinition) -> None:
        if definition.name in self._tools:
            raise ValueError(f"Herramienta duplicada: {definition.name}")
        self._tools[definition.name] = definition

    def unregister(self, name: str) -> None:
        self._tools.pop(name, None)

    def get(self, name: str) -> ToolDefinition | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return sorted(self._tools)

    def __contains__(self, name: str) -> bool:
        return name in self._tools

    def __len__(self) -> int:
        return len(self._tools)

    def subset(self, names: Iterable[str]) -> ToolRegistry:
        wanted = set(names)
        return ToolRegistry(t for n, t in self._tools.items() if n in wanted)

    def specs(self) -> list[ToolSpec]:
        return [self._tools[name].spec() for name in self.names()]
