"""Interprete de Python para analizar datos y crear ficheros (`python_exec`).

- Las librerias (pandas, numpy, matplotlib, openpyxl, python-docx, python-pptx,
  reportlab, scipy, pillow) se instalan la primera vez con `uv` en
  `<home>/interpreter/site`, para la misma version de Python que el motor.
- Cada conversacion tiene su carpeta de trabajo (`<home>/interpreter/work/<id>`):
  los ficheros persisten entre llamadas (las variables no).
- Corre con el aislamiento de la forja (`yarbis-sandbox` o Job Object), sin red ni
  subprocesos y escribiendo solo en su carpeta.
"""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from yarbis.forge.sandbox import SandboxError, SandboxPolicy, run_sandboxed

PACKAGES = (
    "numpy",
    "pandas",
    "matplotlib",
    "openpyxl",
    "python-docx",
    "python-pptx",
    "reportlab",
    "scipy",
    "pillow",
    "tabulate",
)
RUNNER = Path(__file__).with_name("exec_runner.py")
MAX_NEW_FILES = 20
MAX_FILE_BYTES = 200 * 1024 * 1024


class InterpreterError(Exception):
    pass


def find_uv() -> str | None:
    """El binario de uv: junto al Python empaquetado, en el PATH o el del paquete `uv`."""
    name = "uv.exe" if sys.platform == "win32" else "uv"
    for base in (Path(sys.prefix), Path(sys.base_prefix)):
        for candidate in (base / name, base / "Scripts" / name, base / "bin" / name):
            if candidate.is_file():
                return str(candidate)
    found = shutil.which("uv")
    if found:
        return found
    try:
        from uv import find_uv_bin  # pyright: ignore[reportMissingImports]

        return str(find_uv_bin())
    except (ImportError, FileNotFoundError):
        return None


def base_python() -> str:
    return str(getattr(sys, "_base_executable", None) or sys.executable)


@dataclass
class ExecResult:
    stdout: str
    stderr: str
    error: str
    new_files: list[Path]


class Interpreter:
    def __init__(self, home: Path) -> None:
        self.root = home / "interpreter"
        self.site = self.root / "site"
        self._lock = asyncio.Lock()

    @property
    def ready(self) -> bool:
        return (self.site / ".ready").exists()

    def forget(self, conversation_id: str) -> None:
        """Borra la carpeta de trabajo de una conversacion."""
        if re.fullmatch(r"[0-9a-f]{32}", conversation_id):
            shutil.rmtree(self.root / "work" / conversation_id, ignore_errors=True)

    def workdir(self, conversation_id: str | None) -> Path:
        path = self.root / "work" / (conversation_id or "sin-conversacion")
        path.mkdir(parents=True, exist_ok=True)
        return path

    async def install(self) -> None:
        """Instala las librerias de datos (una vez; tarda un par de minutos)."""
        async with self._lock:
            if self.ready:
                return
            uv = find_uv()
            if uv is None:
                raise InterpreterError("No encuentro uv para instalar las librerias del interprete.")
            self.site.mkdir(parents=True, exist_ok=True)
            process = await asyncio.create_subprocess_exec(
                uv, "pip", "install", "--quiet", "--python", base_python(), "--target", str(self.site),
                *PACKAGES,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env={**os.environ, "UV_NO_PROGRESS": "1"},
            )  # fmt: skip
            _, err = await process.communicate()
            if process.returncode != 0:
                raise InterpreterError(
                    f"No pude instalar las librerias: {err.decode(errors='replace')[-1500:]}"
                )
            (self.site / ".ready").write_text("ok", encoding="utf-8")

    async def run(self, code: str, workdir: Path, seconds: float = 120) -> ExecResult:
        if not self.ready:
            await self.install()
        before = {p: p.stat().st_mtime_ns for p in _files(workdir)}
        policy = SandboxPolicy(read=[str(self.site)], write=[str(workdir)], timeout=seconds, memory_mb=2048)
        try:
            reply = await run_sandboxed(self.site, {"code": code}, policy, runner=RUNNER, cwd=workdir)
        except SandboxError as exc:
            raise InterpreterError(str(exc)) from exc
        changed = [
            p
            for p in _files(workdir)
            if before.get(p) != p.stat().st_mtime_ns and p.stat().st_size <= MAX_FILE_BYTES
        ]
        return ExecResult(
            stdout=str(reply.get("stdout", "")),
            stderr=str(reply.get("stderr", "")),
            error=str(reply.get("error", "")),
            new_files=sorted(changed)[:MAX_NEW_FILES],
        )


def _files(root: Path) -> list[Path]:
    return [
        p
        for p in root.rglob("*")
        if p.is_file() and not any(part.startswith(".") for part in p.relative_to(root).parts)
    ]
