"""Busqueda web: motores, numeracion estable de fuentes y modo investigacion."""

from __future__ import annotations

import httpx
import pytest
import respx

from yarbis.config import WebSettings
from yarbis.core.messages import Message
from yarbis.permissions import Mode
from yarbis.providers.base import ModelRequest, PTextDelta, PToolCall
from yarbis.providers.fake import FakeProvider
from yarbis.search import SearchError, backends, format_results, search, wants_research
from yarbis.secrets import MemorySecretStore

WIKI = "https://es.wikipedia.org/w/api.php"


def wiki_ok() -> httpx.Response:
    return httpx.Response(
        200,
        json={"query": {"search": [{"title": "Madrid", "snippet": "capital de <span>España</span>"}]}},
    )


def test_backend_order_follows_keys():
    secrets = MemorySecretStore()
    web = WebSettings()
    assert backends(web, secrets) == ["wikipedia"]
    secrets.set("brave-api-key", "b")
    secrets.set("ollama-cloud-api-key", "o")
    assert backends(web, secrets) == ["brave", "ollama", "wikipedia"]
    assert backends(WebSettings(search_backend="searxng", searxng_url="http://s"), secrets) == ["searxng"]


@respx.mock
async def test_falls_back_when_a_backend_fails():
    secrets = MemorySecretStore()
    secrets.set("tavily-api-key", "mala")
    respx.post("https://api.tavily.com/search").mock(return_value=httpx.Response(401))
    respx.get(WIKI).mock(return_value=wiki_ok())
    engine, results = await search("madrid", 5, WebSettings(), secrets)
    assert engine == "wikipedia"
    assert results[0].url == "https://es.wikipedia.org/wiki/Madrid"
    assert results[0].snippet == "capital de España"


@respx.mock
async def test_ollama_backend_and_errors():
    secrets = MemorySecretStore()
    secrets.set("ollama-cloud-api-key", "k")
    route = respx.post("https://ollama.com/api/web_search").mock(
        return_value=httpx.Response(
            200, json={"results": [{"title": "T", "url": "https://a.b", "content": "c"}]}
        )
    )
    engine, results = await search("hoy", 3, WebSettings(search_backend="ollama"), secrets)
    assert (engine, results[0].url) == ("ollama", "https://a.b")
    assert route.calls[0].request.headers["authorization"] == "Bearer k"
    with pytest.raises(SearchError, match="Brave"):
        await search("x", 3, WebSettings(search_backend="brave"), MemorySecretStore())


def test_numbers_are_stable_across_searches():
    from yarbis.search import SearchResult

    numbers: dict[str, int] = {}
    first = format_results(
        [SearchResult("A", "https://a", "a"), SearchResult("B", "https://b", "b")], numbers, "brave"
    )
    second = format_results(
        [SearchResult("B", "https://b", "b"), SearchResult("C", "https://c", "c")], numbers, "brave"
    )
    assert "[1] A" in first and "[2] B" in first
    assert "[2] B" in second and "[3] C" in second
    assert "Solo Wikipedia" in format_results([], {}, "wikipedia")


@respx.mock
async def test_tool_and_research_mode(make_runtime):
    respx.get(WIKI).mock(return_value=wiki_ok())
    respx.get("https://es.wikipedia.org/wiki/Madrid").mock(
        return_value=httpx.Response(200, text="<p>Madrid</p>")
    )
    seen: list[ModelRequest] = []

    def script(request: ModelRequest):
        seen.append(request)
        last = request.messages[-1]
        if last.role == "user" and any(getattr(b, "type", "") == "text" for b in last.content):
            return [
                PToolCall(id="s", name="web_search", input={"query": "madrid"}),
                PToolCall(id="f", name="web_fetch", input={"url": "https://es.wikipedia.org/wiki/Madrid"}),
            ]
        return [PTextDelta(text="Madrid es la capital [1].")]

    runtime = await make_runtime(FakeProvider(script))
    runtime.settings.permissions.mode = Mode.ASK
    conv = await runtime.store.create_conversation()

    # Investigacion: el prompt trae las instrucciones, pero leer paginas sigue pidiendo
    # permiso en modo Preguntar (se aprueba aqui).
    asked: list[str] = []
    run_id = await runtime.runs.start(conv.id, Message.user("investiga madrid"), research=True)
    async for _, event in runtime.runs.subscribe(run_id):
        if event.type == "permission.requested":
            asked.append(event.tool)
            runtime.runs.resolve_permission(run_id, event.request_id, allowed=True)
    assert "# Investigacion a fondo" in seen[0].system
    assert "web_fetch" in asked  # no se salta el permiso
    messages = await runtime.store.load_messages(conv.id)
    outputs = [b for m in messages for b in m.content if getattr(b, "type", "") == "tool_result"]
    text = " ".join(str(getattr(b, "content", "")) for b in outputs)
    assert "[1] Madrid" in text and "URL: https://es.wikipedia.org/wiki/Madrid" in text
    assert "HTTP 200" in text


def test_wants_research():
    assert wants_research("Investiga a fondo el mercado de baterías")
    assert wants_research("investigar en profundidad la IA en México")
    assert wants_research("hazme una investigación sobre Teotihuacan")
    assert not wants_research("hazme un informe de este archivo")
    assert wants_research("Deep research on solar panels")
    assert not wants_research("busca el clima en Madrid")
    assert not wants_research("investiga quién ganó ayer")
