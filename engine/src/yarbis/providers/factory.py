"""Construye el proveedor configurado."""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any

import httpx
import openai
from pydantic import BaseModel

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


class ModelInfo(BaseModel):
    id: str
    size: int | None = None  # bytes en disco (Ollama local)
    parameters: str | None = None  # p. ej. "8.2B"
    quantization: str | None = None
    tools: bool | None = None  # admite herramientas (None = no se sabe)
    vision: bool | None = None


SHOW_CONCURRENCY = 6


def ollama_root(base_url: str) -> str | None:
    """https://host:11434/v1 -> https://host:11434 si parece Ollama (API nativa /api/*)."""
    url = base_url.rstrip("/")
    looks_ollama = ":11434" in url or "ollama" in url.lower()
    if not looks_ollama:
        return None
    return url[: -len("/v1")] if url.endswith("/v1") else url


async def _ollama_details(root: str, secret: str | None, ids: list[str]) -> dict[str, ModelInfo]:
    """Tamano, parametros y capacidades de cada modelo (si el servidor es Ollama)."""
    headers = {"Authorization": f"Bearer {secret}"} if secret else {}
    found: dict[str, ModelInfo] = {}
    async with httpx.AsyncClient(base_url=root, headers=headers, timeout=10) as client:
        with contextlib.suppress(httpx.HTTPError, ValueError):
            response = await client.get("/api/tags")
            response.raise_for_status()
            for item in response.json().get("models") or []:
                name = str(item.get("name") or item.get("model") or "")
                details: dict[str, Any] = item.get("details") or {}
                found[name] = ModelInfo(
                    id=name,
                    size=item.get("size") or None,
                    parameters=details.get("parameter_size") or None,
                    quantization=details.get("quantization_level") or None,
                )
        limit = asyncio.Semaphore(SHOW_CONCURRENCY)

        async def show(model_id: str) -> None:
            async with limit:
                with contextlib.suppress(httpx.HTTPError, ValueError):
                    response = await client.post("/api/show", json={"model": model_id})
                    response.raise_for_status()
                    capabilities = response.json().get("capabilities")
                    if isinstance(capabilities, list):
                        info = found.setdefault(model_id, ModelInfo(id=model_id))
                        info.tools = "tools" in capabilities
                        info.vision = "vision" in capabilities

        await asyncio.gather(*(show(m) for m in ids))
    return found


DEFAULT_WINDOW = 100_000  # proveedores que no dicen la ventana de sus modelos
LOCAL_WINDOW = 32_768  # Ollama local sin cargar aun: suele reservar menos que el maximo del modelo


async def context_window(settings: ProviderSettings, secrets: SecretStore, model: str) -> int:
    """Tokens que caben en una peticion a `model` (aproximado si el proveedor no lo dice)."""
    if settings.context_tokens:
        return settings.context_tokens
    root = ollama_root(settings.base_url) if settings.kind == "openai_compat" else None
    if not root:
        return DEFAULT_WINDOW
    local = httpx.URL(root).host in ("localhost", "127.0.0.1", "::1")
    secret = secrets.get(settings.secret_name) if settings.secret_name else None
    headers = {"Authorization": f"Bearer {secret}"} if secret else {}
    async with httpx.AsyncClient(base_url=root, headers=headers, timeout=5) as client:
        if local:
            # Con el modelo cargado, Ollama dice la ventana que ha reservado de verdad.
            with contextlib.suppress(httpx.HTTPError, ValueError):
                response = await client.get("/api/ps")
                response.raise_for_status()
                for item in response.json().get("models") or []:
                    if model in (item.get("name"), item.get("model")) and item.get("context_length"):
                        return int(item["context_length"])
        with contextlib.suppress(httpx.HTTPError, ValueError):
            response = await client.post("/api/show", json={"model": model})
            response.raise_for_status()
            info: dict[str, Any] = response.json().get("model_info") or {}
            maximum = next((int(v) for k, v in info.items() if k.endswith(".context_length") and v), 0)
            if maximum:
                return min(maximum, LOCAL_WINDOW) if local else maximum
    return LOCAL_WINDOW if local else DEFAULT_WINDOW


def friendly_error(settings: ProviderSettings, exc: BaseException) -> str:
    """Mensaje para la UI: que paso y que hacer."""
    name = settings.label or settings.id
    if isinstance(
        exc, openai.APIConnectionError | httpx.ConnectError | httpx.TimeoutException | TimeoutError
    ):
        if ollama_root(settings.base_url) and "localhost" in settings.base_url:
            return f"{name}: Ollama no responde en {settings.base_url}. ¿Esta abierto?"
        return f"{name}: no responde en {settings.base_url}."
    status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
    if isinstance(exc, openai.AuthenticationError) or status in (401, 403):
        return f"{name}: la clave no es valida o falta (Ajustes → Claves)."
    if status is not None:
        return f"{name}: el servidor respondio {status}."
    return f"{name}: {exc}"


async def list_model_infos(settings: ProviderSettings, secrets: SecretStore) -> list[ModelInfo]:
    ids = await list_models(settings, secrets)
    root = ollama_root(settings.base_url) if settings.kind == "openai_compat" else None
    if not root:
        return [ModelInfo(id=m) for m in ids]
    secret = secrets.get(settings.secret_name) if settings.secret_name else None
    details = await _ollama_details(root, secret, ids)
    return [details.get(m, ModelInfo(id=m)).model_copy(update={"id": m}) for m in ids]


async def list_models(settings: ProviderSettings, secrets: SecretStore) -> list[str]:
    match settings.kind:
        case "openai_compat":
            secret = secrets.get(settings.secret_name) if settings.secret_name else None
            headers = {"Authorization": f"Bearer {secret}"} if secret else {}
            async with httpx.AsyncClient(timeout=15, headers=headers) as client:
                response = await client.get(settings.base_url.rstrip("/") + "/models")
                response.raise_for_status()
                data = response.json().get("data") or []
            return sorted(str(item["id"]) for item in data if isinstance(item, dict) and item.get("id"))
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
