"""Secretos (API keys, tokens) en el almacen del sistema via keyring.

No hay fallback en texto plano: si no hay backend de keyring disponible, se
avisa al usuario en vez de guardar el secreto ofuscado en disco.
"""

from __future__ import annotations

from typing import Protocol

import keyring
import keyring.errors

SERVICE = "yarbis"


class SecretStoreError(RuntimeError):
    pass


class SecretStore(Protocol):
    def get(self, name: str) -> str | None: ...

    def set(self, name: str, value: str) -> None: ...

    def delete(self, name: str) -> None: ...


class KeyringSecretStore:
    def __init__(self, service: str = SERVICE) -> None:
        self.service = service

    def get(self, name: str) -> str | None:
        try:
            return keyring.get_password(self.service, name)
        except keyring.errors.KeyringError as exc:
            raise SecretStoreError(f"No pude leer el secreto {name!r}: {exc}") from exc

    def set(self, name: str, value: str) -> None:
        try:
            keyring.set_password(self.service, name, value)
        except keyring.errors.KeyringError as exc:
            raise SecretStoreError(
                f"No pude guardar el secreto {name!r} en el almacen del sistema: {exc}"
            ) from exc

    def delete(self, name: str) -> None:
        try:
            keyring.delete_password(self.service, name)
        except keyring.errors.PasswordDeleteError:
            pass
        except keyring.errors.KeyringError as exc:
            raise SecretStoreError(f"No pude borrar el secreto {name!r}: {exc}") from exc


class MemorySecretStore:
    """Para tests."""

    def __init__(self, values: dict[str, str] | None = None) -> None:
        self.values = dict(values or {})

    def get(self, name: str) -> str | None:
        return self.values.get(name)

    def set(self, name: str, value: str) -> None:
        self.values[name] = value

    def delete(self, name: str) -> None:
        self.values.pop(name, None)
