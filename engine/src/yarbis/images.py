"""Generar y editar imagenes.

Motores (en "auto", el primero disponible):
- ComfyUI local (`127.0.0.1:8188` por defecto): gratis y privado, con tu modelo.
- Un proveedor compatible con OpenAI: `/images/generations` y `/images/edits`
  (OpenAI gpt-image-1, o cualquier servidor que los imite).
- Puter: la pasarela de Puter de Yarbis (`/image`), con tu cuenta de Puter.
"""

from __future__ import annotations

import asyncio
import base64
import random
import re
import uuid
from typing import Any

import httpx

from yarbis.config import ImageSettings, ProviderSettings, Settings
from yarbis.secrets import SecretStore

TIMEOUT = 180


class ImageError(Exception):
    pass


def _image_provider(settings: Settings, secrets: SecretStore) -> tuple[ProviderSettings, str] | None:
    """El proveedor openai_compat para imagenes: el elegido o el primero con clave que no sea Ollama."""
    wanted = settings.images.provider
    for provider in settings.providers:
        if provider.kind != "openai_compat" or not provider.base_url:
            continue
        if wanted and provider.id != wanted:
            continue
        key = secrets.get(provider.secret_name) if provider.secret_name else None
        if wanted or (key and "ollama" not in provider.base_url):
            return provider, key or ""
    return None


def _puter(settings: Settings, secrets: SecretStore) -> tuple[str, str] | None:
    for provider in settings.providers:
        if provider.kind == "puter" and provider.base_url and provider.secret_name:
            secret = secrets.get(provider.secret_name)
            if secret:
                return provider.base_url.rstrip("/"), secret
    return None


async def _comfy_up(url: str) -> bool:
    try:
        async with httpx.AsyncClient(timeout=1.5) as http:
            return (await http.get(f"{url.rstrip('/')}/system_stats")).is_success
    except httpx.HTTPError:
        return False


async def backends(settings: Settings, secrets: SecretStore) -> list[str]:
    images = settings.images
    if images.backend != "auto":
        return [images.backend]
    found: list[str] = []
    if await _comfy_up(images.comfyui_url):
        found.append("comfyui")
    if _image_provider(settings, secrets):
        found.append("openai")
    if _puter(settings, secrets):
        found.append("puter")
    return found


async def generate(
    prompt: str, size: str, settings: Settings, secrets: SecretStore, source: tuple[bytes, str] | None = None
) -> tuple[str, bytes, str]:
    """Devuelve (motor, bytes, tipo MIME). `source` = (imagen, tipo) para editar una existente."""
    engines = await backends(settings, secrets)
    if source is not None:
        # Solo el motor OpenAI-compatible sabe editar: los demas harian una imagen nueva.
        if "openai" not in engines:
            raise ImageError(
                "Para editar una imagen hace falta un proveedor compatible con OpenAI con clave "
                "(ComfyUI y Puter solo crean imágenes nuevas). Configúralo en Ajustes → Imágenes."
            )
        engines = ["openai"]
    if not engines:
        raise ImageError(
            "No hay ningún generador de imágenes configurado. Opciones: abre ComfyUI en tu equipo, "
            "añade una clave de OpenAI (u otro compatible) o configura Puter (Ajustes → Imágenes)."
        )
    errors: list[str] = []
    for engine in engines:
        try:
            if engine == "comfyui":
                data, media = await _comfyui(prompt, size, settings.images)
            elif engine == "openai":
                data, media = await _openai(prompt, size, settings, secrets, source)
            else:
                data, media = await _puter_image(prompt, settings, secrets)
            return engine, data, media
        except (httpx.HTTPError, ImageError, KeyError, ValueError) as exc:
            errors.append(f"{engine}: {exc}")
    raise ImageError("; ".join(errors))


def _ok(response: httpx.Response) -> Any:
    if not response.is_success:
        try:
            detail = response.json().get("error", {})
            message = detail.get("message") if isinstance(detail, dict) else str(detail)
        except ValueError:
            message = response.text[:300]
        raise ImageError(f"respondió {response.status_code}: {message}")
    return response.json()


async def _decode(item: dict[str, Any], http: httpx.AsyncClient) -> tuple[bytes, str]:
    if item.get("b64_json"):
        return base64.b64decode(item["b64_json"]), "image/png"
    if item.get("url"):
        response = await http.get(item["url"])
        response.raise_for_status()
        return response.content, response.headers.get("content-type", "image/png").split(";")[0]
    raise ImageError("la respuesta no trae imagen")


async def _openai(
    prompt: str, size: str, settings: Settings, secrets: SecretStore, source: tuple[bytes, str] | None
) -> tuple[bytes, str]:
    found = _image_provider(settings, secrets)
    if found is None:
        raise ImageError("no hay proveedor compatible con OpenAI con clave")
    provider, key = found
    base = provider.base_url.rstrip("/")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    model = settings.images.model
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True) as http:
        if source is not None:
            data, media = source
            ext = media.split("/")[-1]
            response = await http.post(
                f"{base}/images/edits",
                headers=headers,
                data={"model": model, "prompt": prompt, "size": size, "n": "1"},
                files={"image": (f"imagen.{ext}", data, media)},
            )
        else:
            body: dict[str, Any] = {"model": model, "prompt": prompt, "size": size, "n": 1}
            if model.startswith("dall-e"):
                body["response_format"] = "b64_json"
            response = await http.post(f"{base}/images/generations", headers=headers, json=body)
        items = _ok(response).get("data") or []
        if not items:
            raise ImageError("la respuesta no trae imagen")
        return await _decode(items[0], http)


async def _puter_image(prompt: str, settings: Settings, secrets: SecretStore) -> tuple[bytes, str]:
    found = _puter(settings, secrets)
    if found is None:
        raise ImageError("Puter no está configurado")
    url, secret = found
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True) as http:
        response = await http.post(
            f"{url}/image", json={"prompt": prompt, "model": settings.images.puter_model or None},
            headers={"X-Puter-Secret": secret},
        )  # fmt: skip
        payload = _ok(response)
        src = str(payload.get("src") or "")
        if src.startswith("data:"):
            head, _, data = src.partition(",")
            media = head[5:].split(";")[0] or "image/png"
            return base64.b64decode(data), media
        if src.startswith("http"):
            image = await http.get(src)
            image.raise_for_status()
            return image.content, image.headers.get("content-type", "image/png").split(";")[0]
    raise ImageError("la pasarela de Puter no devolvió imagen (vuelve a desplegarla para tener /image)")


def _size(size: str) -> tuple[int, int]:
    match = re.fullmatch(r"(\d{2,4})x(\d{2,4})", size)
    if not match:
        return 1024, 1024
    w, h = (int(match.group(1)) // 8 * 8, int(match.group(2)) // 8 * 8)
    return max(256, min(w, 2048)), max(256, min(h, 2048))


def comfy_workflow(prompt: str, checkpoint: str, width: int, height: int, seed: int) -> dict[str, Any]:
    """Texto a imagen basico (el mismo grafo que la plantilla por defecto de ComfyUI)."""
    return {
        "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": checkpoint}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["4", 1]}},
        "7": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": "blurry, low quality, watermark", "clip": ["4", 1]},
        },
        "5": {
            "class_type": "EmptyLatentImage",
            "inputs": {"width": width, "height": height, "batch_size": 1},
        },
        "3": {
            "class_type": "KSampler",
            "inputs": {
                "seed": seed,
                "steps": 25,
                "cfg": 7,
                "sampler_name": "euler",
                "scheduler": "normal",
                "denoise": 1,
                "model": ["4", 0],
                "positive": ["6", 0],
                "negative": ["7", 0],
                "latent_image": ["5", 0],
            },
        },
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["4", 2]}},
        "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": "yarbis", "images": ["8", 0]}},
    }


async def comfy_checkpoints(url: str) -> list[str]:
    """Modelos (checkpoints) instalados en ComfyUI, para elegirlos en Ajustes."""
    async with httpx.AsyncClient(timeout=5) as http:
        info = _ok(await http.get(f"{url.rstrip('/')}/object_info/CheckpointLoaderSimple"))
    names = info["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]
    return [str(n) for n in names]


async def _comfyui(prompt: str, size: str, images: ImageSettings) -> tuple[bytes, str]:
    base = images.comfyui_url.rstrip("/")
    async with httpx.AsyncClient(timeout=30) as http:
        checkpoint = images.comfyui_checkpoint
        if not checkpoint:
            info = _ok(await http.get(f"{base}/object_info/CheckpointLoaderSimple"))
            names = info["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]
            if not names:
                raise ImageError("ComfyUI no tiene ningún modelo (checkpoint) instalado")
            checkpoint = names[0]
        width, height = _size(size)
        workflow = comfy_workflow(prompt, checkpoint, width, height, random.randint(0, 2**32 - 1))  # noqa: S311
        queued = _ok(
            await http.post(f"{base}/prompt", json={"prompt": workflow, "client_id": uuid.uuid4().hex})
        )
        prompt_id = queued["prompt_id"]
        for _ in range(TIMEOUT):
            history = _ok(await http.get(f"{base}/history/{prompt_id}"))
            entry = history.get(prompt_id)
            if entry and entry.get("outputs"):
                for output in entry["outputs"].values():
                    for image in output.get("images", []):
                        params = {k: image[k] for k in ("filename", "subfolder", "type")}
                        view = await http.get(f"{base}/view", params=params)
                        view.raise_for_status()
                        return view.content, view.headers.get("content-type", "image/png").split(";")[0]
                raise ImageError("ComfyUI terminó sin imagen")
            await asyncio.sleep(1)
    raise ImageError("ComfyUI tardó demasiado")
