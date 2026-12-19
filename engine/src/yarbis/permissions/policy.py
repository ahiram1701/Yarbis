"""Politica de permisos por niveles: modos + reglas allow/ask/deny (ADR 0004)."""

from __future__ import annotations

import asyncio
import fnmatch
import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal


class Risk(StrEnum):
    READ = "read"
    WRITE = "write"
    EXECUTE = "execute"
    EXTERNAL = "external"
    CRITICAL = "critical"


class Mode(StrEnum):
    PLAN = "plan"
    ASK = "ask"
    ACCEPT_EDITS = "accept_edits"
    AUTO = "auto"
    PROACTIVE = "proactive"


Action = Literal["allow", "ask", "deny"]

_RULE = re.compile(r"^\s*([A-Za-z0-9_.*?\-\[\]]+)\s*(?:\((.*)\))?\s*$")


@dataclass(frozen=True)
class Rule:
    action: Action
    tool: str
    subject: str | None = None

    @classmethod
    def parse(cls, action: Action, text: str) -> Rule:
        """`shell(git status*)` -> Rule(action, "shell", "git status*")."""
        match = _RULE.match(text)
        if not match:
            raise ValueError(f"Regla invalida: {text!r}")
        tool, subject = match.group(1), match.group(2)
        return cls(action=action, tool=tool, subject=subject.strip() if subject is not None else None)

    def matches(self, tool: str, subject: str | None) -> bool:
        if not fnmatch.fnmatchcase(tool, self.tool):
            return False
        if self.subject is None:
            return True
        if subject is None:
            return False
        return fnmatch.fnmatchcase(subject.replace("\\", "/"), self.subject.replace("\\", "/"))

    def __str__(self) -> str:
        return self.tool if self.subject is None else f"{self.tool}({self.subject})"

    @classmethod
    def exact(cls, action: Action, tool: str, subject: str | None) -> Rule | None:
        """Regla que casa solo con este sujeto (los comodines del sujeto se escapan).

        None si no se puede guardar como texto (sujetos de varias lineas).
        """
        if subject is None:
            return cls(action=action, tool=tool)
        if "\n" in subject or "\r" in subject:
            return None
        return cls(action=action, tool=tool, subject=re.sub(r"([*?\[])", r"[\1]", subject))


@dataclass(frozen=True)
class Decision:
    action: Action
    reason: str


@dataclass
class PermissionPolicy:
    mode: Mode = Mode.ASK
    rules: list[Rule] | None = None
    # Permisos dados para esta tarea (p. ej. "computer": controlar el equipo). La politica
    # se crea en cada ejecucion y la comparten sus subagentes: al terminar, se olvidan.
    grants: set[str] = field(default_factory=set[str])
    _grant_locks: dict[str, asyncio.Lock] = field(default_factory=dict[str, asyncio.Lock], repr=False)

    def grant_lock(self, grant: str) -> asyncio.Lock:
        """Una sola peticion a la vez por permiso de tarea (subagentes en paralelo)."""
        return self._grant_locks.setdefault(grant, asyncio.Lock())

    def decide(
        self,
        tool: str,
        risk: Risk,
        subject: str | None = None,
        *,
        inside_workspace: bool = True,
    ) -> Decision:
        rules = self.rules or []
        for wanted in ("deny", "allow", "ask"):
            if wanted == "allow" and risk is Risk.CRITICAL:
                continue  # lo critico (control del equipo...) pregunta siempre
            for rule in rules:
                if rule.action == wanted and rule.matches(tool, subject):
                    return Decision(rule.action, f"regla {rule.action}: {rule}")
        return self._mode_default(risk, inside_workspace)

    def _mode_default(self, risk: Risk, inside_workspace: bool) -> Decision:
        if risk is Risk.READ:
            if inside_workspace or self.mode is Mode.AUTO:
                return Decision("allow", "lectura")
            return Decision("ask", "lectura fuera del workspace")
        match self.mode:
            case Mode.PLAN:
                return Decision("deny", "modo plan: solo lectura")
            case Mode.PROACTIVE:
                return Decision("ask", "modo proactivo: aparcada hasta que la apruebes")
            case Mode.ASK:
                return Decision("ask", f"modo ask: riesgo {risk}")
            case Mode.ACCEPT_EDITS:
                if risk is Risk.WRITE and inside_workspace:
                    return Decision("allow", "modo accept_edits: escritura en el workspace")
                return Decision("ask", f"modo accept_edits: riesgo {risk}")
            case Mode.AUTO:
                if risk in (Risk.EXTERNAL, Risk.CRITICAL):
                    return Decision("ask", f"modo auto: riesgo {risk} siempre pregunta")
                return Decision("allow", f"modo auto: riesgo {risk}")
