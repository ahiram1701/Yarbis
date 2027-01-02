"""Politica de permisos por niveles: modos + reglas allow/ask/deny (ADR 0004)."""

from __future__ import annotations

import asyncio
import fnmatch
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal
from urllib.parse import urlsplit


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
    # Todo permitido: no pregunta nada (ni web ni control del equipo). Solo las reglas
    # "deny" y "ask" del usuario lo frenan. Vale tambien para seguimientos y tareas.
    FULL = "full"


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

    @classmethod
    def for_url(cls, action: Action, tool: str, url: str) -> Rule | None:
        """Regla para todo el sitio de la URL: `web_fetch(https://dominio.com/*)`.

        Recae en `exact` si la URL no tiene esquema y dominio claros.
        """
        try:
            parts = urlsplit(url.strip())
        except ValueError:
            parts = None
        # Los dominios no distinguen mayusculas: la regla se guarda en minusculas.
        host = parts.netloc.lower() if parts else ""
        if (
            parts is None
            or parts.scheme not in ("http", "https")
            or not host
            or re.search(r"[*?\[\s()]", host)
        ):
            return cls.exact(action, tool, url)
        return cls(action=action, tool=tool, subject=f"{parts.scheme}://{host}/*")


@dataclass(frozen=True)
class Decision:
    action: Action
    reason: str


# Lo que dura un permiso de tarea ("controlar el equipo") desde su ultimo uso.
GRANT_TTL = 30 * 60


class Grants:
    """Permisos dados un rato (p. ej. "computer"). Caducan si no se usan en `ttl` s.

    Cada uso los renueva. Nunca se guardan en disco: viven en memoria del motor.
    """

    def __init__(self, ttl: float = GRANT_TTL, clock: Callable[[], float] = time.monotonic) -> None:
        self.ttl = ttl
        self._clock = clock
        self._until: dict[str, float] = {}

    def __contains__(self, grant: object) -> bool:
        until = self._until.get(str(grant))
        now = self._clock()
        if until is None or until <= now:
            self._until.pop(str(grant), None)
            return False
        self._until[str(grant)] = now + self.ttl  # cada uso lo renueva
        return True

    def add(self, grant: str) -> None:
        self._until[grant] = self._clock() + self.ttl

    def clear(self) -> None:
        self._until.clear()


class GrantStore:
    """Los permisos de cada conversacion: en el modo voz cada frase es una ejecucion nueva,
    y el permiso dado en la primera tiene que valer para las siguientes."""

    def __init__(self, ttl: float = GRANT_TTL, clock: Callable[[], float] = time.monotonic) -> None:
        self.ttl = ttl
        self._clock = clock
        self._by_conversation: dict[str, Grants] = {}

    def for_conversation(self, conversation_id: str) -> Grants:
        grants = self._by_conversation.get(conversation_id)
        if grants is None:
            grants = self._by_conversation[conversation_id] = Grants(self.ttl, self._clock)
        return grants


@dataclass
class PermissionPolicy:
    mode: Mode = Mode.ASK
    rules: list[Rule] | None = None
    # Permisos dados un rato (p. ej. "computer": controlar el equipo). Los de la
    # conversacion (GrantStore) o, si no se pasan, solo los de esta ejecucion.
    grants: Grants = field(default_factory=Grants)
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
            if wanted == "allow" and risk is Risk.CRITICAL and self.mode is not Mode.FULL:
                continue  # lo critico (control del equipo...) pregunta siempre
            for rule in rules:
                if rule.action == wanted and rule.matches(tool, subject):
                    return Decision(rule.action, f"regla {rule.action}: {rule}")
        return self._mode_default(risk, inside_workspace)

    def _mode_default(self, risk: Risk, inside_workspace: bool) -> Decision:
        if self.mode is Mode.FULL:
            # No pregunta nada. Las herramientas de archivos siguen limitadas al workspace
            # (WorkspaceGuard): eso no es un permiso, es la frontera de seguridad del motor.
            return Decision("allow", "modo todo permitido")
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
