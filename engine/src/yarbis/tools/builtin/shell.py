"""Ejecucion de comandos de shell en el workspace."""

from __future__ import annotations

import asyncio
import contextlib
import os
import signal
import subprocess
import sys
from typing import Annotated

from pydantic import Field

from yarbis.permissions import Risk
from yarbis.tools.base import ToolContext, tool


def _shell_argv(command: str) -> list[str]:
    if sys.platform == "win32":
        return ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command]
    return ["/bin/sh", "-c", command]


async def _kill_tree(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is not None:
        return
    if sys.platform == "win32":
        killer = await asyncio.create_subprocess_exec(
            "taskkill", "/F", "/T", "/PID", str(proc.pid),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )  # fmt: skip
        await killer.wait()
    else:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
    await proc.wait()


@tool(risk=Risk.EXECUTE, category="shell", subject="command", timeout=620)
async def shell(
    command: Annotated[str, Field(description="Comando a ejecutar (PowerShell en Windows, sh en Unix)")],
    timeout_seconds: Annotated[int, Field(ge=1, le=600, description="Tiempo maximo")] = 120,
    *,
    ctx: ToolContext,
) -> str:
    """Ejecuta un comando en el directorio del workspace y devuelve su salida y codigo."""
    kwargs: dict[str, object] = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    else:
        kwargs["start_new_session"] = True
    proc = await asyncio.create_subprocess_exec(
        *_shell_argv(command),
        cwd=str(ctx.workspace.primary),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        **kwargs,  # type: ignore[arg-type]
    )
    try:
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout_seconds)
    except TimeoutError:
        await _kill_tree(proc)
        return f"[tiempo agotado tras {timeout_seconds} s; proceso terminado]"
    except asyncio.CancelledError:
        await _kill_tree(proc)
        raise
    output = stdout.decode("utf-8", errors="replace").rstrip()
    return f"{output}\n[exit code: {proc.returncode}]" if output else f"[exit code: {proc.returncode}]"
