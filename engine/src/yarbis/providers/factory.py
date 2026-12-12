"""Construye el proveedor configurado."""

from __future__ import annotations

from yarbis.config import ProviderSettings
from yarbis.providers.base import ModelProvider, ProviderError
from yarbis.providers.fake import FakeProvider
from yarbis.providers.openai_compat import OpenAICompatProvider
from yarbis.providers.puter import PuterProvider
from yarbis.secrets import SecretStore


def build_provider(settings: ProviderSettings, secrets: SecretStore) -> ModelProvider:
    secret = secrets.get(settings.secret_name) if settings.secret_name else None
    match settings.kind:
        case "openai_compat":
            return OpenAICompatProvider(name=settings.id, base_url=settings.base_url, api_key=secret)
        case "puter":
            if not secret:
                raise ProviderError(
                    "Falta el secreto del Worker de Puter. Configuralo con "
                    f"`yarbis secret set {settings.secret_name}`."
                )
            return PuterProvider(worker_url=settings.base_url, secret=secret)
        case "fake":
            return FakeProvider()
