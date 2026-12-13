"""Selector de modelos: lista por proveedor con detalles de Ollama y errores claros."""

from __future__ import annotations

import httpx
import respx

from yarbis.api.app import create_app
from yarbis.config import Settings

TOKEN = "t"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
OLLAMA = "http://localhost:11434"


def mock_ollama(router: respx.Router) -> None:
    router.get(f"{OLLAMA}/v1/models").respond(
        json={
            "object": "list",
            "data": [{"id": "qwen3:8b", "object": "model"}, {"id": "llava", "object": "model"}],
        }
    )
    router.get(f"{OLLAMA}/api/tags").respond(
        json={
            "models": [
                {
                    "name": "qwen3:8b",
                    "size": 5_200_000_000,
                    "details": {"parameter_size": "8.2B", "quantization_level": "Q4_K_M"},
                }
            ]
        }
    )

    def show(request: httpx.Request) -> httpx.Response:
        model = request.read().decode()
        caps = ["completion", "tools"] if "qwen3" in model else ["completion", "vision"]
        return httpx.Response(200, json={"capabilities": caps})

    router.post(f"{OLLAMA}/api/show").mock(side_effect=show)


async def client_for(runtime):
    app = create_app(runtime, token=TOKEN)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1")


async def test_models_endpoint_groups_providers_with_ollama_details(make_runtime):
    runtime = await make_runtime()
    with respx.mock(assert_all_called=False) as router:
        mock_ollama(router)
        router.get("https://ollama.com/v1/models").mock(side_effect=httpx.ConnectError("sin red"))
        router.route(host="127.0.0.1").pass_through()
        async with await client_for(runtime) as client:
            groups = {g["provider"]: g for g in (await client.get("/api/models", headers=AUTH)).json()}
    ollama = groups["ollama"]
    assert ollama["error"] is None
    llava, qwen = ollama["models"]  # orden alfabetico
    assert qwen["id"] == "qwen3:8b" and qwen["tools"] is True and qwen["parameters"] == "8.2B"
    assert llava["id"] == "llava" and llava["tools"] is False and llava["vision"] is True
    # Un proveedor caido no tapa a los demas y explica que pasa.
    assert groups["ollama-cloud"]["models"] == [] and "no responde" in groups["ollama-cloud"]["error"]
    assert "gpt-5-nano" in [m["id"] for m in groups["puter"]["models"]]


async def test_models_are_cached_until_refresh(make_runtime):
    runtime = await make_runtime()
    with respx.mock(assert_all_called=False) as router:
        mock_ollama(router)
        await runtime.provider_models("ollama")
        await runtime.provider_models("ollama")
        assert router.routes[0].call_count == 1
        await runtime.provider_models("ollama", refresh=True)
        assert router.routes[0].call_count == 2


async def test_local_ollama_down_says_so(make_runtime):
    runtime = await make_runtime()
    with respx.mock() as router:
        router.get(f"{OLLAMA}/v1/models").mock(side_effect=httpx.ConnectError("refused"))
        result = await runtime.provider_models("ollama")
    assert result.models == [] and "Ollama no responde" in (result.error or "")


def test_global_default_model_moves_into_provider():
    settings = Settings.model_validate({"default_provider": "ollama", "default_model": "llama3.2"})
    assert settings.default_model == ""
    assert settings.provider("ollama").default_model == "llama3.2"
    assert settings.model_for() == "llama3.2"


def test_provider_errors_say_what_to_do():
    from yarbis.providers.openai_compat import status_message

    missing = status_message("ollama", "qwen3:8b", 404, "model 'qwen3:8b' not found")
    assert "qwen3:8b" in missing and "selector de modelo" in missing and "ollama pull qwen3:8b" in missing
    assert "Claves" in status_message("openrouter", "x", 401, "unauthorized")
    assert "429" in status_message("groq", "x", 429, "rate limit")
    assert status_message("x", "m", 500, "boom") == "x respondio 500: boom"
