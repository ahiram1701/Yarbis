"""Git en el workspace: lectura sin permiso, commit con permiso de escritura."""

from __future__ import annotations

import asyncio
import shutil
from typing import Annotated, Literal

from pydantic import Field

from yarbis.permissions import Risk
from yarbis.tools.base import ToolContext, ToolError, tool

GIT_TIMEOUT = 60
# Opciones que permiten ejecutar programas, escribir archivos o salirse del repo.
_FORBIDDEN_PREFIXES = (
    "-c",
    "--config",
    "--exec",
    "--output",
    "-o",
    "--upload-pack",
    "--receive-pack",
    "--git-dir",
    "--work-tree",
    "--ext-diff",
    "--textconv",
)

ReadCommand = Literal["status", "diff", "log", "show", "branch", "blame", "ls-files", "rev-parse"]


def _check_args(args: list[str]) -> None:
    for arg in args:
        if any(
            arg == p or arg.startswith(p + "=") or (p == "-c" and arg.startswith("-c"))
            for p in _FORBIDDEN_PREFIXES
        ):
            raise ToolError(f"Opcion no permitida: {arg}")


async def run_git(ctx: ToolContext, args: list[str]) -> str:
    git = shutil.which("git")
    if git is None:
        raise ToolError("git no esta instalado.")
    process = await asyncio.create_subprocess_exec(
        git,
        "-C",
        str(ctx.workspace.primary),
        "--no-pager",
        "-c",
        "core.pager=cat",
        "-c",
        "color.ui=never",
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        stdin=asyncio.subprocess.DEVNULL,
    )
    try:
        out, err = await asyncio.wait_for(process.communicate(), GIT_TIMEOUT)
    except TimeoutError as exc:
        process.kill()
        raise ToolError(f"git tardo mas de {GIT_TIMEOUT}s") from exc
    text = out.decode("utf-8", errors="replace")
    if process.returncode != 0:
        raise ToolError(
            err.decode("utf-8", errors="replace").strip() or f"git salio con {process.returncode}"
        )
    return text.strip() or "(sin salida)"


@tool(risk=Risk.READ, category="git")
async def git(
    command: Annotated[ReadCommand, Field(description="Subcomando de solo lectura")],
    args: Annotated[list[str], Field(description="Argumentos extra, p. ej. ['--stat'] o ['-n', '5']")] = [],  # noqa: B006
    *,
    ctx: ToolContext,
) -> str:
    """Consulta el repositorio git del workspace (status, diff, log, show...)."""
    _check_args(args)
    return await run_git(ctx, [command, *args])


@tool(risk=Risk.WRITE, category="git", subject="message", concurrency_safe=False)
async def git_commit(
    message: Annotated[str, Field(min_length=1, description="Mensaje del commit")],
    paths: Annotated[
        list[str], Field(description="Archivos a incluir; vacio = todos los cambios rastreados y nuevos")
    ] = [],  # noqa: B006
    *,
    ctx: ToolContext,
) -> str:
    """Hace commit de cambios del workspace (nunca hace push)."""
    if paths:
        resolved = [str(ctx.workspace.resolve(p)) for p in paths]
        await run_git(ctx, ["add", "--", *resolved])
    else:
        await run_git(ctx, ["add", "-A"])
    return await run_git(ctx, ["commit", "-m", message])
