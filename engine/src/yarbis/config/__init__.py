"""Ajustes del usuario (se guardan en la tabla `settings`, clave `settings`)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import platformdirs
from pydantic import BaseModel, Field

from yarbis.permissions import Mode, Rule
from yarbis.providers.openai_compat import OLLAMA_CLOUD_URL, OLLAMA_LOCAL_URL

ProviderKind = Literal["openai_compat", "puter", "fake"]


class ProviderSettings(BaseModel):
    id: str
    kind: ProviderKind
    label: str = ""
    base_url: str = ""
    secret_name: str | None = Field(default=None, description="Nombre del secreto en keyring")
    default_model: str = ""


def default_providers() -> list[ProviderSettings]:
    return [
        ProviderSettings(
            id="ollama",
            kind="openai_compat",
            label="Ollama (local)",
            base_url=OLLAMA_LOCAL_URL,
            default_model="qwen3:8b",
        ),
        ProviderSettings(
            id="ollama-cloud",
            kind="openai_compat",
            label="Ollama Cloud",
            base_url=OLLAMA_CLOUD_URL,
            secret_name="ollama-cloud-api-key",  # noqa: S106 - nombre de la entrada en keyring
            default_model="gpt-oss:120b",
        ),
        ProviderSettings(
            id="puter",
            kind="puter",
            label="Puter",
            base_url="",
            secret_name="puter-worker-secret",  # noqa: S106 - nombre de la entrada en keyring
            default_model="gpt-5-nano",
        ),
    ]


class PermissionSettings(BaseModel):
    mode: Mode = Mode.ASK
    allow: list[str] = Field(default_factory=list[str])
    ask: list[str] = Field(default_factory=list[str])
    deny: list[str] = Field(default_factory=list[str])

    def rules(self) -> list[Rule]:
        return (
            [Rule.parse("deny", r) for r in self.deny]
            + [Rule.parse("allow", r) for r in self.allow]
            + [Rule.parse("ask", r) for r in self.ask]
        )


class Settings(BaseModel):
    providers: list[ProviderSettings] = Field(default_factory=default_providers)
    default_provider: str = "ollama"
    default_model: str = ""
    permissions: PermissionSettings = Field(default_factory=PermissionSettings)
    workspace: str | None = None
    max_turns: int = 25
    custom_instructions: str = ""

    def provider(self, provider_id: str | None = None) -> ProviderSettings:
        wanted = provider_id or self.default_provider
        for provider in self.providers:
            if provider.id == wanted:
                return provider
        raise KeyError(f"Proveedor no configurado: {wanted}")

    def model_for(self, provider_id: str | None = None) -> str:
        provider = self.provider(provider_id)
        if provider_id in (None, self.default_provider) and self.default_model:
            return self.default_model
        return provider.default_model


def yarbis_home() -> Path:
    """Carpeta de datos: $YARBIS_HOME o la carpeta de datos de usuario del sistema."""
    override = os.environ.get("YARBIS_HOME")
    if override:
        return Path(override).expanduser()
    return Path(platformdirs.user_data_dir("Yarbis", appauthor=False, roaming=False))
