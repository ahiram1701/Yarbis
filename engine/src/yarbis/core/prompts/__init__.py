"""Prompts del agente (fuera del codigo, en archivos .md)."""

from __future__ import annotations

import platform
from datetime import date
from importlib import resources


def load_prompt(name: str) -> str:
    return resources.files(__package__).joinpath(f"{name}.md").read_text(encoding="utf-8")


def system_prompt(
    *, workspace: str, custom_instructions: str = "", extra: str = "", name: str = "Yarbis"
) -> str:
    user = (
        f"\n# Instrucciones del usuario\n{custom_instructions.strip()}\n"
        if custom_instructions.strip()
        else ""
    )
    return load_prompt("system").format(
        name=name.strip() or "Yarbis",
        date=date.today().isoformat(),
        os=f"{platform.system()} {platform.release()}",
        workspace=workspace,
        custom_instructions=extra + user,
    )
