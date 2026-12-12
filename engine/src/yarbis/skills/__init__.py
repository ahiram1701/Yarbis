"""Skills (F5): instrucciones empaquetadas que el agente carga cuando las necesita.

Formato compatible con SKILL.md: una carpeta con `SKILL.md` (frontmatter `name`
y `description`) y ficheros de apoyo opcionales. El prompt del sistema solo lista
nombre y descripcion; el cuerpo se carga con `use_skill` (divulgacion progresiva).

Origenes, de menor a mayor prioridad (el ultimo gana si coinciden nombres):
integradas -> plugins -> `<home>/skills` -> `<workspace>/.yarbis/skills`.
"""

from __future__ import annotations

from dataclasses import dataclass
from importlib import resources
from pathlib import Path

MAX_SKILL_BYTES = 200_000


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    path: Path  # carpeta de la skill
    source: str  # builtin | plugin:<nombre> | user | workspace

    def body(self) -> str:
        return _split(read_text(self.path / "SKILL.md"))[1]

    def files(self) -> list[str]:
        return sorted(
            p.relative_to(self.path).as_posix()
            for p in self.path.rglob("*")
            if p.is_file() and p.name != "SKILL.md"
        )


def read_text(path: Path) -> str:
    if path.stat().st_size > MAX_SKILL_BYTES:
        raise ValueError(f"{path.name} es demasiado grande")
    return path.read_text(encoding="utf-8")


def _split(text: str) -> tuple[dict[str, str], str]:
    meta: dict[str, str] = {}
    body = text
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            _, header, body = parts
            for line in header.strip().splitlines():
                key, sep, value = line.partition(":")
                if sep:
                    meta[key.strip()] = value.strip().strip("\"'")
    return meta, body.strip()


def parse_skill(folder: Path, source: str) -> Skill | None:
    file = folder / "SKILL.md"
    if not file.is_file():
        return None
    meta, _ = _split(read_text(file))
    return Skill(
        name=meta.get("name") or folder.name,
        description=meta.get("description", "")[:500],
        path=folder,
        source=source,
    )


def scan(root: Path, source: str) -> list[Skill]:
    if not root.is_dir():
        return []
    found = [parse_skill(child, source) for child in sorted(root.iterdir()) if child.is_dir()]
    return [s for s in found if s is not None]


def builtin_root() -> Path:
    return Path(str(resources.files(__package__).joinpath("builtin")))


def load_skills(
    *,
    user_dir: Path,
    workspace: Path | None = None,
    plugin_dirs: list[tuple[str, Path]] | None = None,
    disabled: list[str] | None = None,
) -> dict[str, Skill]:
    skills: dict[str, Skill] = {}
    sources: list[tuple[Path, str]] = [(builtin_root(), "builtin")]
    sources += [(path, f"plugin:{name}") for name, path in plugin_dirs or []]
    sources.append((user_dir, "user"))
    if workspace is not None:
        sources.append((workspace / ".yarbis" / "skills", "workspace"))
    for root, source in sources:
        for skill in scan(root, source):
            skills[skill.name] = skill
    for name in disabled or []:
        skills.pop(name, None)
    return skills


def prompt_section(skills: dict[str, Skill]) -> str:
    if not skills:
        return ""
    lines = [f"- **{s.name}**: {s.description}" for s in sorted(skills.values(), key=lambda s: s.name)]
    return (
        "\n# Skills disponibles\n"
        "Antes de una tarea que encaje con una de estas skills, cargala con `use_skill` y sigue "
        "sus instrucciones.\n" + "\n".join(lines) + "\n"
    )
