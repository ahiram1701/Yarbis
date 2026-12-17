"""Seguimientos por conversacion: Yarbis vuelve a un chat cuando toca, por su cuenta.

Un seguimiento vive en una conversacion que ya existe y usa todo su contexto. Al vencer,
el planificador escribe en ella un mensaje disparador y Yarbis responde en modo proactivo
(lee libre; lo demas espera tu permiso). Hay tres tipos:

- remind: recordar o preguntar, breve.
- check: revisar algo y avisar solo si hay novedades (si no, responde SILENT y no queda nada).
- continue: seguir trabajando en lo pendiente hasta lograrlo.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

from yarbis.storage import FollowupInfo

MAX_ACTIVE_PER_CHAT = 5
MIN_REPEAT_MINUTES = 30
MAX_DAYS_AHEAD = 90
BUSY_RETRY = timedelta(minutes=5)
SILENT = "[[SIN NOVEDADES]]"
TRIGGER_PREFIX = "[Seguimiento #"

KIND_LABEL = {"remind": "recordar", "check": "revisar", "continue": "seguir trabajando"}

_RELATIVE = re.compile(r"^\+?\s*(\d+)\s*(m|min|h|d)$", re.IGNORECASE)


class FollowupError(ValueError):
    """Datos de un seguimiento no validos (el mensaje se le muestra al usuario o al modelo)."""


def now_utc() -> datetime:
    return datetime.now(UTC)


def parse_when(value: str | datetime, now: datetime | None = None) -> datetime:
    """Fecha ISO 8601 (sin zona = hora local) o relativa: '+30m', '+2h', '+1d'."""
    now = now or now_utc()
    if isinstance(value, datetime):
        moment = value
    else:
        text = value.strip()
        match = _RELATIVE.match(text)
        if match:
            amount, unit = int(match.group(1)), match.group(2).lower()
            step = {"m": "minutes", "min": "minutes", "h": "hours", "d": "days"}[unit]
            return now + timedelta(**{step: amount})
        try:
            moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError as exc:
            raise FollowupError(f"Fecha no valida: {value!r}. Usa ISO 8601 o '+2h'.") from exc
    if moment.tzinfo is None:
        moment = moment.astimezone()  # hora local del equipo
    return moment.astimezone(UTC)


def validate(
    due_at: datetime,
    *,
    repeat_minutes: int | None,
    until_at: datetime | None,
    now: datetime | None = None,
) -> None:
    now = now or now_utc()
    if due_at > now + timedelta(days=MAX_DAYS_AHEAD):
        raise FollowupError(f"Como mucho a {MAX_DAYS_AHEAD} dias vista.")
    if repeat_minutes is not None and repeat_minutes < MIN_REPEAT_MINUTES:
        raise FollowupError(f"Repetir como minimo cada {MIN_REPEAT_MINUTES} minutos.")
    if until_at is not None and until_at < due_at:
        raise FollowupError("La fecha limite es anterior a la primera vez.")


def effective_repeat(repeat_minutes: int | None, until_done: bool) -> int | None:
    """«Hasta lograrlo» sin frecuencia: una vez al dia."""
    return repeat_minutes if repeat_minutes or not until_done else 24 * 60


def next_due(followup: FollowupInfo, now: datetime) -> datetime | None:
    """Siguiente vez tras una ejecucion; None si ya termino."""
    if followup.repeat_minutes is None:
        return None
    step = timedelta(minutes=followup.repeat_minutes)
    due = followup.due_at + step
    while due <= now:  # el equipo estuvo apagado: no recupera las vueltas perdidas
        due += step
    if followup.until_at is not None and due > followup.until_at:
        return None
    return due


def trigger_text(followup: FollowupInfo) -> str:
    """Mensaje que dispara el seguimiento en su conversacion (la app lo pinta como marca)."""
    head = f"{TRIGGER_PREFIX}{followup.id} · {KIND_LABEL[followup.kind]}] {followup.instruction}"
    if followup.kind == "remind":
        rule = (
            "Recuerdale o preguntale esto al usuario en una o dos frases, con el contexto de la "
            "conversacion. No uses herramientas."
        )
    elif followup.kind == "check":
        rule = (
            "Revisa esto con tus herramientas de lectura. Si no hay nada nuevo o relevante frente a "
            f"lo ya dicho en la conversacion, responde exactamente {SILENT} y nada mas. Si hay "
            "novedades, explicalas en pocas lineas."
        )
    else:
        rule = (
            "Continua con este trabajo: da el siguiente paso util y verificable. Si ya se logro, "
            f"llama followup_complete con id={followup.id} y resume el resultado. Si algo te "
            "bloquea, explicalo y di que necesitas."
        )
    if followup.until_done and followup.kind != "continue":
        rule += f" Si ya no hace falta seguir, llama followup_complete con id={followup.id}."
    return f"{head}\n\n(Seguimiento automatico: el usuario no esta escribiendo ahora. {rule})"


def is_silent(answer: str) -> bool:
    return answer.strip().strip(".").strip() == SILENT


def prompt_section(now: datetime | None = None, *, can_create: bool = True) -> str:
    local = (now or now_utc()).astimezone()
    offset = f"{local:%z}"  # -0600
    stamp = f"{local:%Y-%m-%d %H:%M} (UTC{offset[:3]}:{offset[3:]})"
    if not can_create:
        return (
            f"\n# Seguimientos\nAhora: {stamp}. El usuario desactivo que crees seguimientos por tu "
            "cuenta: solo con followup_create si te lo pide explicitamente.\n"
        )
    return f"""
# Seguimientos
Ahora: {stamp}. Puedes volver a esta conversacion mas tarde con followup_create, sin pedir permiso:
- Crealo cuando el usuario mencione algo futuro o pendiente (una cita, una entrega, una respuesta
  que espera) o cuando un trabajo quede bloqueado esperando algo externo. Tambien si te lo pide
  ("recuerdame", "revisa cada manana").
- Tipos: remind (preguntar o recordar), check (revisar y avisar solo si hay novedades),
  continue (seguir trabajando hasta lograrlo).
- No abuses: uno por tema, nunca por cortesia. Revisa followup_list antes para no duplicar.
- Dilo siempre en una linea al final de tu respuesta (p. ej. "Te pregunto el jueves como te fue").
"""
