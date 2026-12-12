"""Cargar skills (instrucciones empaquetadas) bajo demanda."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from yarbis.permissions import Risk
from yarbis.skills import Skill, read_text
from yarbis.tools.base import ToolContext, ToolError, tool


@tool(risk=Risk.READ, category="skills")
def use_skill(
    name: Annotated[str, Field(description="Nombre de la skill (ver 'Skills disponibles')")],
    file: Annotated[str | None, Field(description="Fichero de apoyo dentro de la skill")] = None,
    *,
    ctx: ToolContext,
) -> str:
    """Carga las instrucciones de una skill, o uno de sus ficheros de apoyo."""
    skills: dict[str, Skill] = ctx.extras.get("skills", {})
    skill = skills.get(name)
    if skill is None:
        raise ToolError(f"No existe la skill {name}. Disponibles: {', '.join(sorted(skills)) or 'ninguna'}")
    if file is None:
        extra = skill.files()
        listing = "\n\nFicheros de apoyo (use_skill con file=...):\n" + "\n".join(extra) if extra else ""
        return skill.body() + listing
    root = skill.path.resolve()
    target = (root / file).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise ToolError(f"{file} no es un fichero de la skill {name}")
    try:
        return read_text(target)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ToolError(str(exc)) from exc
