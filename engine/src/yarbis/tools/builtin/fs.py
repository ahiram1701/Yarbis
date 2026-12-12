"""Herramientas de ficheros confinadas al workspace."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated

from pydantic import Field

from yarbis.permissions import Risk
from yarbis.tools.base import ToolContext, ToolError, tool

MAX_READ_BYTES = 2_000_000
_SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__", ".mypy_cache", ".ruff_cache", "target", "dist"}


def _read_text(path: Path) -> str:
    if not path.is_file():
        raise ToolError(f"No existe el archivo: {path}")
    if path.stat().st_size > MAX_READ_BYTES:
        raise ToolError(f"Archivo demasiado grande ({path.stat().st_size} bytes); usa offset/limit o grep.")
    data = path.read_bytes()
    if b"\x00" in data[:8192]:
        raise ToolError(f"{path.name} parece binario.")
    return data.decode("utf-8", errors="replace")


@tool(risk=Risk.READ, category="fs", subject="path")
def read_file(
    path: Annotated[
        str, Field(description="Ruta del archivo (relativa al workspace o absoluta dentro de el)")
    ],
    offset: Annotated[int, Field(ge=1, description="Primera linea a leer (desde 1)")] = 1,
    limit: Annotated[int, Field(ge=1, le=5000, description="Numero maximo de lineas")] = 2000,
    *,
    ctx: ToolContext,
) -> str:
    """Lee un archivo de texto y lo devuelve con numeros de linea."""
    target = ctx.workspace.resolve(path)
    lines = _read_text(target).splitlines()
    chunk = lines[offset - 1 : offset - 1 + limit]
    if not chunk:
        return f"(sin lineas desde la {offset}; el archivo tiene {len(lines)})"
    width = len(str(offset + len(chunk)))
    body = "\n".join(f"{n:>{width}}\t{line}" for n, line in enumerate(chunk, start=offset))
    rest = len(lines) - (offset - 1 + len(chunk))
    return body + (f"\n[... {rest} lineas mas ...]" if rest > 0 else "")


@tool(risk=Risk.READ, category="fs", subject="path")
def list_dir(
    path: Annotated[str, Field(description="Directorio a listar")] = ".",
    *,
    ctx: ToolContext,
) -> str:
    """Lista el contenido de un directorio (carpetas con / al final)."""
    target = ctx.workspace.resolve(path)
    if not target.is_dir():
        raise ToolError(f"No es un directorio: {path}")
    entries = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    lines = [f"{p.name}/" if p.is_dir() else f"{p.name}  ({p.stat().st_size} B)" for p in entries[:500]]
    if len(entries) > 500:
        lines.append(f"[... {len(entries) - 500} entradas mas ...]")
    return "\n".join(lines) or "(vacio)"


def _walk(root: Path, pattern: str) -> list[Path]:
    found: list[Path] = []
    for candidate in root.glob(pattern):
        if any(part in _SKIP_DIRS for part in candidate.relative_to(root).parts):
            continue
        found.append(candidate)
        if len(found) >= 1000:
            break
    return found


@tool(risk=Risk.READ, category="fs")
def glob_files(
    pattern: Annotated[str, Field(description="Patron glob, p. ej. **/*.py")],
    *,
    ctx: ToolContext,
) -> str:
    """Busca archivos por patron glob dentro del workspace."""
    root = ctx.workspace.primary
    matches = [p for p in _walk(root, pattern) if p.is_file()]
    if not matches:
        return "Sin coincidencias."
    return "\n".join(ctx.workspace.relative(p) for p in sorted(matches))


@tool(risk=Risk.READ, category="fs")
def grep(
    pattern: Annotated[str, Field(description="Expresion regular (sintaxis de Python)")],
    glob: Annotated[str, Field(description="Archivos donde buscar")] = "**/*",
    ignore_case: bool = False,
    max_matches: Annotated[int, Field(ge=1, le=2000)] = 200,
    *,
    ctx: ToolContext,
) -> str:
    """Busca una expresion regular en los archivos de texto del workspace."""
    try:
        regex = re.compile(pattern, re.IGNORECASE if ignore_case else 0)
    except re.error as exc:
        raise ToolError(f"Regex invalida: {exc}") from exc
    out: list[str] = []
    for path in _walk(ctx.workspace.primary, glob):
        if not path.is_file() or path.stat().st_size > MAX_READ_BYTES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            if regex.search(line):
                out.append(f"{ctx.workspace.relative(path)}:{number}: {line.strip()[:300]}")
                if len(out) >= max_matches:
                    return "\n".join(out) + f"\n[limite de {max_matches} coincidencias]"
    return "\n".join(out) or "Sin coincidencias."


@tool(risk=Risk.WRITE, category="fs", subject="path")
def write_file(
    path: Annotated[str, Field(description="Ruta del archivo a crear o sobrescribir")],
    content: Annotated[str, Field(description="Contenido completo del archivo")],
    *,
    ctx: ToolContext,
) -> str:
    """Crea o sobrescribe un archivo de texto (crea las carpetas que falten)."""
    target = ctx.workspace.resolve(path)
    existed = target.exists()
    ctx.before_write(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8", newline="")
    verb = "Sobrescrito" if existed else "Creado"
    return f"{verb} {ctx.workspace.relative(target)} ({len(content)} caracteres)."


@tool(risk=Risk.WRITE, category="fs", subject="path")
def edit_file(
    path: Annotated[str, Field(description="Archivo a editar")],
    old_text: Annotated[str, Field(description="Texto exacto a reemplazar (debe aparecer una sola vez)")],
    new_text: Annotated[str, Field(description="Texto nuevo")],
    replace_all: Annotated[bool, Field(description="Reemplazar todas las apariciones")] = False,
    *,
    ctx: ToolContext,
) -> str:
    """Reemplaza un fragmento exacto de un archivo."""
    target = ctx.workspace.resolve(path)
    text = _read_text(target)
    if not old_text:
        raise ToolError("old_text no puede estar vacio.")
    count = text.count(old_text)
    if count == 0:
        raise ToolError("old_text no aparece en el archivo; lee el archivo y copia el texto exacto.")
    if count > 1 and not replace_all:
        raise ToolError(f"old_text aparece {count} veces; amplia el contexto o usa replace_all.")
    updated = text.replace(old_text, new_text) if replace_all else text.replace(old_text, new_text, 1)
    ctx.before_write(target)
    target.write_text(updated, encoding="utf-8", newline="")
    return f"Editado {ctx.workspace.relative(target)} ({count if replace_all else 1} reemplazo(s))."
