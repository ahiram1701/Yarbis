"""Emparejar un movil con un codigo corto (6 digitos), ademas del QR.

En iPhone la app instalada en la pantalla de inicio no comparte almacenamiento con
Safari: el QR empareja Safari pero no la app. Con el codigo se empareja dentro de ella.
El codigo dura 5 minutos, sirve una sola vez y se anula tras 5 intentos fallidos.
"""

from __future__ import annotations

import hmac
import secrets
import time
from collections.abc import Callable

CODE_SECONDS = 300
MAX_ATTEMPTS = 5


class DevicePairing:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._code: str | None = None
        self._expires = 0.0
        self._attempts = 0

    def new_code(self) -> str:
        self._code = f"{secrets.randbelow(1_000_000):06d}"
        self._expires = self._clock() + CODE_SECONDS
        self._attempts = 0
        return self._code

    def redeem(self, code: str) -> bool:
        """True si el codigo es el vigente (y lo gasta). Cada fallo cuenta como intento."""
        if self._code is None or self._clock() > self._expires:
            self._code = None
            return False
        if hmac.compare_digest(code.strip().replace(" ", ""), self._code):
            self._code = None
            return True
        self._attempts += 1
        if self._attempts >= MAX_ATTEMPTS:
            self._code = None
        return False
