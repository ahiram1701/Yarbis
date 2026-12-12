"""Forja: herramientas que crea el propio agente, probadas y en cuarentena (F7).

Ciclo de vida de cada VERSION (inmutable):

    draft (no pasa los checks o los tests) -> quarantined (tests OK)
    quarantined -> approved (el usuario la revisa y aprueba) -> revoked

Solo las versiones aprobadas se registran como herramientas. Un cambio de
codigo crea una version nueva, que vuelve a cuarentena.

En disco:  <home>/forge/<nombre>/v<N>/{tool.py, test_tool.py, manifest.json}
"""

from __future__ import annotations

import ast
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from yarbis.forge.sandbox import SandboxError, SandboxPolicy, describe_backend, run_sandboxed

Status = Literal["draft", "quarantined", "approved", "revoked"]
NAME_RE = re.compile(r"^[a-z][a-z0-9_]{2,40}$")
FORGED_PREFIX = "forged_"
ALWAYS_BANNED = {"ctypes", "_ctypes", "cffi", "winreg", "_winapi", "msvcrt", "importlib", "builtins"}
NETWORK_MODULES = {"socket", "ssl", "urllib", "http", "httpx", "requests", "aiohttp", "ftplib", "smtplib"}
SUBPROCESS_MODULES = {"subprocess", "multiprocessing", "pty", "signal"}
BANNED_CALLS = {"eval", "exec", "compile", "__import__", "breakpoint"}
MAX_CODE = 60_000


class Capabilities(BaseModel):
    network: list[str] = Field(default_factory=list, description="Hosts permitidos ('*' = cualquiera)")
    fs_read: list[str] = Field(default_factory=list, description="Rutas del workspace que puede leer")
    fs_write: list[str] = Field(default_factory=list, description="Rutas del workspace que puede escribir")
    subprocess: bool = False

    def risk(self) -> str:
        if self.subprocess:
            return "execute"
        if self.network:
            return "external"
        if self.fs_write:
            return "write"
        return "read"


class ForgedVersion(BaseModel):
    name: str
    version: int
    description: str
    parameters: dict[str, Any]
    capabilities: Capabilities
    status: Status
    created_at: datetime
    checks: list[str] = []
    tests: list[dict[str, Any]] = []
    approved_at: datetime | None = None
    code: str = ""
    test_code: str = ""


class ForgeError(Exception):
    pass


def static_check(code: str, capabilities: Capabilities) -> list[str]:
    """Problemas del codigo antes de ejecutarlo (lista vacia = OK)."""
    problems: list[str] = []
    if len(code) > MAX_CODE:
        return [f"Codigo demasiado largo ({len(code)} > {MAX_CODE})"]
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return [f"Error de sintaxis en linea {exc.lineno}: {exc.msg}"]
    banned = set(ALWAYS_BANNED)
    if not capabilities.network:
        banned |= NETWORK_MODULES
    if not capabilities.subprocess:
        banned |= SUBPROCESS_MODULES
    for node in ast.walk(tree):
        line = getattr(node, "lineno", 0)
        modules: list[str] = []
        if isinstance(node, ast.Import):
            modules = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules = [node.module]
        for module in modules:
            if module.split(".")[0] in banned:
                problems.append(f"Linea {line}: no puede importar {module} con estas capacidades")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in BANNED_CALLS:
            problems.append(f"Linea {node.lineno}: {node.func.id}() no esta permitido")
        if (
            isinstance(node, ast.Attribute)
            and node.attr in {"system", "popen", "startfile"}
            and not capabilities.subprocess
        ):
            problems.append(f"Linea {line}: .{node.attr} no esta permitido")
        if (
            isinstance(node, ast.Attribute)
            and node.attr.startswith("__")
            and node.attr not in {"__name__", "__init__"}
        ):
            problems.append(f"Linea {node.lineno}: acceso a {node.attr} no permitido")
    has_run = any(isinstance(n, ast.FunctionDef) and n.name == "run" for n in tree.body)
    if not has_run:
        problems.append("tool.py debe definir una funcion run(**argumentos) que devuelva str o JSON")
    return problems


class ForgeStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _dir(self, name: str, version: int) -> Path:
        if not NAME_RE.match(name):
            raise ForgeError("Nombre invalido: minusculas, digitos y _, de 3 a 41 caracteres")
        return self.root / name / f"v{version}"

    def _versions(self, name: str) -> list[int]:
        base = self.root / name
        if not base.is_dir():
            return []
        return sorted(int(p.name[1:]) for p in base.iterdir() if p.name[1:].isdigit())

    def _save(self, entry: ForgedVersion) -> None:
        folder = self._dir(entry.name, entry.version)
        meta = entry.model_dump(mode="json", exclude={"code", "test_code"})
        (folder / "manifest.json").write_text(
            json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8"
        )

    def get(self, name: str, version: int | None = None) -> ForgedVersion:
        versions = self._versions(name)
        if not versions:
            raise ForgeError(f"No existe la herramienta {name}")
        version = version or versions[-1]
        folder = self._dir(name, version)
        if not folder.is_dir():
            raise ForgeError(f"No existe {name} v{version}")
        data = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        data["code"] = (folder / "tool.py").read_text(encoding="utf-8")
        data["test_code"] = (folder / "test_tool.py").read_text(encoding="utf-8")
        return ForgedVersion.model_validate(data)

    def list(self) -> list[ForgedVersion]:
        if not self.root.is_dir():
            return []
        out: list[ForgedVersion] = []
        for folder in sorted(p for p in self.root.iterdir() if p.is_dir()):
            for version in self._versions(folder.name):
                out.append(self.get(folder.name, version))
        return out

    def approved(self) -> list[ForgedVersion]:
        """La version aprobada mas reciente de cada herramienta."""
        latest: dict[str, ForgedVersion] = {}
        for entry in self.list():
            if entry.status == "approved":
                latest[entry.name] = entry
        return list(latest.values())

    async def propose(
        self,
        *,
        name: str,
        description: str,
        parameters: dict[str, Any],
        code: str,
        test_code: str,
        capabilities: Capabilities,
        policy: SandboxPolicy,
    ) -> ForgedVersion:
        version = (self._versions(name) or [0])[-1] + 1
        folder = self._dir(name, version)
        folder.mkdir(parents=True)
        (folder / "tool.py").write_text(code, encoding="utf-8")
        (folder / "test_tool.py").write_text(test_code, encoding="utf-8")
        entry = ForgedVersion(
            name=name,
            version=version,
            description=description,
            parameters=parameters,
            capabilities=capabilities,
            status="draft",
            created_at=datetime.now(UTC),
            code=code,
            test_code=test_code,
        )
        entry.checks = static_check(code, capabilities) + [
            f"test_tool.py: {p}" for p in static_check(test_code + "\ndef run():\n    pass\n", capabilities)
        ]
        if not entry.checks:
            try:
                response = await run_sandboxed(folder, {"mode": "test"}, policy)
            except SandboxError as exc:
                response = {"ok": False, "error": str(exc), "tests": []}
            entry.tests = response.get("tests", [])
            if not response.get("ok"):
                entry.checks.append(response.get("error") or "Algun test fallo")
            else:
                entry.status = "quarantined"
        self._save(entry)
        return entry

    def set_status(self, name: str, version: int, status: Status) -> ForgedVersion:
        entry = self.get(name, version)
        allowed = {"approved": {"quarantined"}, "revoked": {"approved", "quarantined"}}
        if entry.status not in allowed.get(status, set()):
            raise ForgeError(f"No se puede pasar de {entry.status} a {status}")
        entry.status = status
        entry.approved_at = datetime.now(UTC) if status == "approved" else entry.approved_at
        self._save(entry)
        return entry


__all__ = [
    "FORGED_PREFIX",
    "Capabilities",
    "ForgeError",
    "ForgeStore",
    "ForgedVersion",
    "SandboxPolicy",
    "describe_backend",
    "run_sandboxed",
    "static_check",
]
