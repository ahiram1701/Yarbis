"""Generacion de imagenes: motores, edicion y la herramienta."""

from __future__ import annotations

import base64

import httpx
import pytest
import respx

from yarbis.config import ProviderSettings, Settings
from yarbis.images import ImageError, backends, comfy_workflow, generate
from yarbis.secrets import MemorySecretStore

PNG = b"\x89PNG\r\n\x1a\nfalso"
COMFY = "http://127.0.0.1:8188"


def openai_settings() -> tuple[Settings, MemorySecretStore]:
    settings = Settings()
    settings.providers.append(
        ProviderSettings(
            id="oa", kind="openai_compat", base_url="https://api.example.com/v1", secret_name="oa"
        )
    )
    secrets = MemorySecretStore()
    secrets.set("oa", "sk")
    return settings, secrets


@respx.mock
async def test_auto_prefers_comfyui_then_openai():
    settings, secrets = openai_settings()
    respx.get(f"{COMFY}/system_stats").mock(side_effect=httpx.ConnectError("apagado"))
    assert await backends(settings, secrets) == ["openai"]
    assert await backends(Settings(), MemorySecretStore()) == []
    with pytest.raises(ImageError, match="ComfyUI"):
        await generate("un gato", "1024x1024", Settings(), MemorySecretStore())


@respx.mock
async def test_openai_generate_and_edit():
    settings, secrets = openai_settings()
    settings.images.backend = "openai"
    gen = respx.post("https://api.example.com/v1/images/generations").mock(
        return_value=httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(PNG).decode()}]})
    )
    edit = respx.post("https://api.example.com/v1/images/edits").mock(
        return_value=httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(PNG).decode()}]})
    )
    engine, data, media = await generate("un gato", "512x512", settings, secrets)
    assert (engine, data, media) == ("openai", PNG, "image/png")
    assert b'"size":"512x512"' in gen.calls[0].request.content
    assert gen.calls[0].request.headers["authorization"] == "Bearer sk"
    await generate("ponle sombrero", "1024x1024", settings, secrets, source=(PNG, "image/png"))
    assert b'name="image"' in edit.calls[0].request.content


@respx.mock
async def test_comfyui_workflow_roundtrip():
    settings = Settings()
    settings.images.backend = "comfyui"
    respx.get(f"{COMFY}/object_info/CheckpointLoaderSimple").mock(
        return_value=httpx.Response(
            200,
            json={"CheckpointLoaderSimple": {"input": {"required": {"ckpt_name": [["sdxl.safetensors"]]}}}},
        )
    )
    queued = respx.post(f"{COMFY}/prompt").mock(return_value=httpx.Response(200, json={"prompt_id": "p1"}))
    respx.get(f"{COMFY}/history/p1").mock(
        return_value=httpx.Response(
            200,
            json={
                "p1": {
                    "outputs": {"9": {"images": [{"filename": "a.png", "subfolder": "", "type": "output"}]}}
                }
            },
        )
    )
    respx.get(f"{COMFY}/view").mock(
        return_value=httpx.Response(200, content=PNG, headers={"content-type": "image/png"})
    )
    engine, data, _ = await generate("un gato", "1000x700", settings, MemorySecretStore())
    assert (engine, data) == ("comfyui", PNG)
    sent = queued.calls[0].request.content
    assert b"sdxl.safetensors" in sent and b'"width":1000' in sent and b'"height":696' in sent
    assert comfy_workflow("x", "m", 512, 512, 1)["9"]["class_type"] == "SaveImage"


@respx.mock
async def test_tool_saves_the_image_as_attachment(make_runtime):
    from yarbis.core.messages import Message
    from yarbis.permissions import Mode
    from yarbis.providers.base import PTextDelta, PToolCall
    from yarbis.providers.fake import FakeProvider

    runtime = await make_runtime(
        FakeProvider(
            [[PToolCall(id="i", name="image_generate", input={"prompt": "un gato"})], [PTextDelta(text="ya")]]
        ),
        mode=Mode.AUTO,
    )
    runtime.settings.providers.append(
        ProviderSettings(
            id="oa", kind="openai_compat", base_url="https://api.example.com/v1", secret_name="oa"
        )
    )
    runtime.secrets.set("oa", "sk")
    respx.get(f"{COMFY}/system_stats").mock(side_effect=httpx.ConnectError("apagado"))
    respx.post("https://api.example.com/v1/images/generations").mock(
        return_value=httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(PNG).decode()}]})
    )
    conv = await runtime.store.create_conversation()
    await runtime.runs.wait(await runtime.runs.start(conv.id, Message.user("dibuja un gato")))
    result = next(b for m in await runtime.store.load_messages(conv.id) for b in m.tool_results)
    line = next(x for x in str(result.content).splitlines() if x.startswith("[fichero]"))
    _, attachment_id, media, name = line.split(" ", 3)
    info = await runtime.store.get_attachment(attachment_id)
    assert media == "image/png" and name.endswith(".png")
    assert info is not None and runtime.blobs.path(info.sha256).read_bytes() == PNG


@respx.mock
async def test_edit_needs_an_editing_backend():
    settings = Settings()
    settings.images.backend = "comfyui"
    with pytest.raises(ImageError, match="editar"):
        await generate(
            "ponle sombrero", "1024x1024", settings, MemorySecretStore(), source=(PNG, "image/png")
        )


@respx.mock
async def test_comfyui_checkpoints_endpoint(make_runtime):
    from yarbis.api.app import create_app

    runtime = await make_runtime()
    respx.get(f"{COMFY}/object_info/CheckpointLoaderSimple").mock(
        return_value=httpx.Response(
            200,
            json={
                "CheckpointLoaderSimple": {
                    "input": {"required": {"ckpt_name": [["a.safetensors", "b.ckpt"]]}}
                }
            },
        )
    )
    respx.get("http://127.0.0.1:9999/object_info/CheckpointLoaderSimple").mock(
        side_effect=httpx.ConnectError("no")
    )
    app = create_app(runtime, token="t")
    auth = {"Authorization": "Bearer t"}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
    ) as client:
        ok = await client.get("/api/images/comfyui/checkpoints", headers=auth)
        down = await client.get("/api/images/comfyui/checkpoints?url=http://127.0.0.1:9999", headers=auth)
    assert ok.json() == ["a.safetensors", "b.ckpt"]
    assert down.status_code == 502
