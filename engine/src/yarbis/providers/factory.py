"""Construye el proveedor configurado."""

from __future__ import annotations

import openai

from yarbis.config import ProviderSettings
from yarbis.providers.base import ModelProvider, ProviderError
from yarbis.providers.fake import FakeProvider
from yarbis.providers.openai_compat import OpenAICompatProvider
from yarbis.providers.puter import PuterProvider
from yarbis.secrets import SecretStore

# Puter no expone un listado por la pasarela: modelos habituales con tool calling.
PUTER_MODELS = (
    "gpt-5-nano",
    "gpt-5-mini",
    "gpt-5",
    "claude-sonnet-4-5",
    "gemini-2.5-flash",
    "deepseek-chat",
)


async def list_models(settings: ProviderSettings, secrets: SecretStore) -> list[str]:
    match settings.kind:
        case "openai_compat":
            secret = secrets.get(settings.secret_name) if settings.secret_name else None
            client = openai.AsyncOpenAI(base_url=settings.base_url, api_key=secret or "ollama", timeout=15)
            try:
                page = await client.models.list()
                return sorted(model.id for model in page.data)
            finally:
                await client.close()
        case "puter":
            return list(PUTER_MODELS)
        case "fake":
            return ["fake"]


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
