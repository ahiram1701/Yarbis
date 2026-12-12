"""Plugins (F5): paquetes que aportan skills, tipos de subagente y servidores MCP.

    <home>/plugins/<nombre>/
        yarbis-plugin.json   {"name", "version", "description", "mcp_servers": [...]}
        skills/<skill>/SKILL.md
        agents/<tipo>.md

Instalar es SIEMPRE una accion del usuario (CLI o API), nunca del agente: un
plugin puede declarar servidores MCP stdio, es decir, ejecutar programas.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError

from yarbis.config import McpServerConfig

MANIFEST = "yarbis-plugin.json"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,40}$")


class PluginManifest(BaseModel):
    name: str
    version: str = "0.0.0"
    description: str = ""
    mcp_servers: list[McpServerConfig] = Field(default_factory=list[McpServerConfig])


class PluginInfo(BaseModel):
    name: str
    version: str
    description: str
    enabled: bool
    skills: list[str] = []
    agents: list[str] = []
    mcp_servers: list[str] = []


class PluginError(Exception):
    pass


def read_manifest(folder: Path) -> PluginManifest:
    file = folder / MANIFEST
    if not file.is_file():
        raise PluginError(f"Falta {MANIFEST} en {folder}")
    try:
        manifest = PluginManifest.model_validate(json.loads(file.read_text(encoding="utf-8")))
    except (ValueError, ValidationError) as exc:
        raise PluginError(f"{MANIFEST} invalido: {exc}") from exc
    if not NAME_RE.match(manifest.name):
        raise PluginError("Nombre de plugin invalido: minusculas, digitos, - y _")
    return manifest


class PluginStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def folders(self) -> list[tuple[PluginManifest, Path]]:
        if not self.root.is_dir():
            return []
        out: list[tuple[PluginManifest, Path]] = []
        for folder in sorted(p for p in self.root.iterdir() if p.is_dir()):
            try:
                out.append((read_manifest(folder), folder))
            except PluginError:
                continue
        return out

    def enabled(self, disabled: list[str]) -> list[tuple[PluginManifest, Path]]:
        return [(m, f) for m, f in self.folders() if m.name not in disabled]

    def skill_dirs(self, disabled: list[str]) -> list[tuple[str, Path]]:
        return [(m.name, f / "skills") for m, f in self.enabled(disabled)]

    def agent_dirs(self, disabled: list[str]) -> list[Path]:
        return [f / "agents" for _, f in self.enabled(disabled)]

    def mcp_servers(self, disabled: list[str]) -> list[McpServerConfig]:
        servers: list[McpServerConfig] = []
        for manifest, folder in self.enabled(disabled):
            for server in manifest.mcp_servers:
                cwd = server.cwd or str(folder)
                servers.append(server.model_copy(update={"plugin": manifest.name, "cwd": cwd}))
        return servers

    def info(self, disabled: list[str]) -> list[PluginInfo]:
        out: list[PluginInfo] = []
        for manifest, folder in self.folders():
            skills = sorted(p.name for p in (folder / "skills").glob("*") if (p / "SKILL.md").is_file())
            agents = sorted(p.stem for p in (folder / "agents").glob("*.md"))
            out.append(
                PluginInfo(
                    name=manifest.name,
                    version=manifest.version,
                    description=manifest.description,
                    enabled=manifest.name not in disabled,
                    skills=skills,
                    agents=agents,
                    mcp_servers=[s.name for s in manifest.mcp_servers],
                )
            )
        return out

    def install(self, source: str, *, replace: bool = False) -> PluginManifest:
        """Instala desde una carpeta local o una URL git (https)."""
        with tempfile.TemporaryDirectory(prefix="yarbis-plugin-") as tmp:
            staging = Path(tmp) / "src"
            local = Path(source).expanduser()
            if local.is_dir():
                shutil.copytree(local, staging, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            elif source.startswith("https://"):
                git = shutil.which("git")
                if git is None:
                    raise PluginError("Hace falta git para instalar desde una URL")
                result = subprocess.run(  # noqa: S603
                    [git, "clone", "--depth", "1", "--", source, str(staging)],
                    capture_output=True,
                    text=True,
                    timeout=300,
                    check=False,
                )
                if result.returncode != 0:
                    raise PluginError(f"git clone fallo: {result.stderr.strip()[-500:]}")
                shutil.rmtree(staging / ".git", ignore_errors=True)
            else:
                raise PluginError("Origen no valido: una carpeta local o una URL https de git")
            manifest = read_manifest(staging)
            target = self.root / manifest.name
            if target.exists():
                if not replace:
                    raise PluginError(f"El plugin {manifest.name} ya esta instalado")
                shutil.rmtree(target)
            self.root.mkdir(parents=True, exist_ok=True)
            shutil.copytree(staging, target)
            return manifest

    def remove(self, name: str) -> None:
        if not NAME_RE.match(name):
            raise PluginError("Nombre de plugin invalido")
        target = self.root / name
        if not (target / MANIFEST).is_file():
            raise PluginError(f"No existe el plugin {name}")
        shutil.rmtree(target)
