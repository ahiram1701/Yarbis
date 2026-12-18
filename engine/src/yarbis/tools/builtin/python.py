"""Interprete de Python: analizar datos, hacer graficas y crear ficheros."""

from __future__ import annotations

import asyncio
import mimetypes
import shutil
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field

from yarbis.permissions import Risk
from yarbis.tools.base import ToolContext, ToolError, tool


async def _copy_attachments(ctx: ToolContext, runtime: Any, workdir: Path) -> list[str]:
    """Los adjuntos de la conversacion, en la carpeta de trabajo con su nombre."""
    if ctx.store is None or not ctx.conversation_id:
        return []
    names: list[str] = []
    for message in await ctx.store.load_messages(ctx.conversation_id):
        for block in message.content:
            attachment_id = getattr(block, "attachment_id", None)
            if not attachment_id:
                continue
            info = await ctx.store.get_attachment(attachment_id)
            if info is None:
                continue
            target = workdir / Path(info.name).name
            if not target.exists():
                await asyncio.to_thread(shutil.copyfile, runtime.blobs.path(info.sha256), target)
            names.append(target.name)
    return sorted(set(names))


@tool(risk=Risk.EXECUTE, category="code", subject="code", timeout=900, concurrency_safe=False)
async def python_exec(
    code: Annotated[
        str, Field(min_length=1, description="Codigo Python 3 completo; usa print() para ver resultados")
    ],
    *,
    ctx: ToolContext,
) -> str:
    """Ejecuta Python en un entorno aislado (sin red) con pandas, numpy, matplotlib,
    scipy, openpyxl, python-docx, python-pptx y reportlab.

    La carpeta de trabajo es la actual: ahi estan los adjuntos de la conversacion con
    su nombre y ahi se guardan los ficheros que crees (Excel, Word, PDF, PNG...), que
    el usuario recibe para descargar. Las graficas de matplotlib se guardan solas.
    Los ficheros persisten entre llamadas; las variables no.
    """
    interpreter = ctx.extras.get("interpreter")
    runtime = ctx.extras.get("attachments")
    if interpreter is None or runtime is None:
        raise ToolError("El interprete no esta disponible aqui.")
    from yarbis.interpreter import InterpreterError

    workdir = interpreter.workdir(ctx.conversation_id)
    available = await _copy_attachments(ctx, runtime, workdir)
    try:
        result = await interpreter.run(code, workdir)
    except InterpreterError as exc:
        raise ToolError(str(exc)) from exc
    parts: list[str] = []
    if result.stdout:
        parts.append(result.stdout.rstrip())
    if result.stderr:
        parts.append(f"[stderr]\n{result.stderr.rstrip()}")
    if result.error:
        parts.append(f"[error]\n{result.error.rstrip()}")
    for path in result.new_files:
        media = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        copy = runtime.blobs.temp_path()
        await asyncio.to_thread(shutil.copyfile, path, copy)
        info = await runtime.ingest_file(copy, path.name, media)
        parts.append(f"[fichero] {info.id} {info.media_type} {path.relative_to(workdir).as_posix()}")
    if not parts:
        parts.append("(sin salida: usa print() para ver resultados)")
    if available and not result.error:
        parts.append(f"(adjuntos en la carpeta: {', '.join(available[:20])})")
    return "\n".join(parts)
