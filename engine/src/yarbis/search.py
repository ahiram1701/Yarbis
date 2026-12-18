"""Busqueda web con varios motores.

Orden en "auto": Tavily o Brave (si hay clave), la busqueda web de Ollama (con la clave
de Ollama Cloud que Yarbis ya usa), SearXNG (si configuras una URL) y, como ultimo
recurso, Wikipedia (sin clave, pero solo enciclopedica).
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Any

import httpx

from yarbis.config import WebSettings
from yarbis.secrets import SecretStore

OLLAMA_SECRET = "ollama-cloud-api-key"  # noqa: S105 - nombre de la entrada en keyring
TIMEOUT = 20
USER_AGENT = "Yarbis/2 (+https://github.com/ahiram1701/Yarbis)"


class SearchError(Exception):
    pass


@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str


def _clean(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", html.unescape(text or ""))
    return re.sub(r"\s+", " ", text).strip()


def backends(web: WebSettings, secrets: SecretStore) -> list[str]:
    """Motores disponibles en orden de preferencia."""
    if web.search_backend != "auto":
        return [web.search_backend]
    found: list[str] = []
    if secrets.get(web.tavily_secret):
        found.append("tavily")
    if secrets.get(web.brave_secret):
        found.append("brave")
    if secrets.get(OLLAMA_SECRET):
        found.append("ollama")
    if web.searxng_url:
        found.append("searxng")
    found.append("wikipedia")
    return found


async def search(
    query: str, count: int, web: WebSettings, secrets: SecretStore, client: httpx.AsyncClient | None = None
) -> tuple[str, list[SearchResult]]:
    """Busca con el primer motor que funcione. Devuelve (motor, resultados)."""
    errors: list[str] = []
    own = client is None
    http = client or httpx.AsyncClient(
        timeout=TIMEOUT, headers={"User-Agent": USER_AGENT}, follow_redirects=True
    )
    try:
        for name in backends(web, secrets):
            try:
                results = await ENGINES[name](http, query, count, web, secrets)
            except (httpx.HTTPError, SearchError, KeyError, ValueError) as exc:
                errors.append(f"{name}: {exc}")
                continue
            if results or name == "wikipedia":
                return name, results[:count]
            errors.append(f"{name}: sin resultados")
    finally:
        if own:
            await http.aclose()
    raise SearchError("; ".join(errors) or "no hay motor de busqueda")


def _ok(response: httpx.Response) -> Any:
    if response.status_code in (401, 403):
        raise SearchError(f"clave rechazada ({response.status_code})")
    response.raise_for_status()
    return response.json()


async def _tavily(
    http: httpx.AsyncClient, q: str, n: int, web: WebSettings, secrets: SecretStore
) -> list[SearchResult]:
    key = secrets.get(web.tavily_secret)
    if not key:
        raise SearchError("falta la clave de Tavily")
    data = _ok(
        await http.post(
            "https://api.tavily.com/search",
            json={"query": q, "max_results": n},
            headers={"Authorization": f"Bearer {key}"},
        )
    )
    return [
        SearchResult(_clean(r.get("title", "")), r["url"], _clean(r.get("content", "")))
        for r in data.get("results", [])
    ]


async def _brave(
    http: httpx.AsyncClient, q: str, n: int, web: WebSettings, secrets: SecretStore
) -> list[SearchResult]:
    key = secrets.get(web.brave_secret)
    if not key:
        raise SearchError("falta la clave de Brave")
    data = _ok(
        await http.get(
            "https://api.search.brave.com/res/v1/web/search",
            params={"q": q, "count": n},
            headers={"X-Subscription-Token": key, "Accept": "application/json"},
        )
    )
    items = data.get("web", {}).get("results", [])
    return [
        SearchResult(_clean(r.get("title", "")), r["url"], _clean(r.get("description", ""))) for r in items
    ]


async def _ollama(
    http: httpx.AsyncClient, q: str, n: int, web: WebSettings, secrets: SecretStore
) -> list[SearchResult]:
    key = secrets.get(OLLAMA_SECRET)
    if not key:
        raise SearchError("falta la clave de Ollama Cloud")
    data = _ok(
        await http.post(
            "https://ollama.com/api/web_search",
            json={"query": q, "max_results": min(n, 10)},
            headers={"Authorization": f"Bearer {key}"},
        )
    )
    return [
        SearchResult(_clean(r.get("title", "")), r["url"], _clean(r.get("content", ""))[:500])
        for r in data.get("results", [])
    ]


async def _searxng(
    http: httpx.AsyncClient, q: str, n: int, web: WebSettings, secrets: SecretStore
) -> list[SearchResult]:
    if not web.searxng_url:
        raise SearchError("falta la URL de SearXNG")
    data = _ok(await http.get(f"{web.searxng_url.rstrip('/')}/search", params={"q": q, "format": "json"}))
    return [
        SearchResult(_clean(r.get("title", "")), r["url"], _clean(r.get("content", "")))
        for r in data.get("results", [])[:n]
    ]


async def _wikipedia(
    http: httpx.AsyncClient, q: str, n: int, web: WebSettings, secrets: SecretStore
) -> list[SearchResult]:
    lang = web.wikipedia_language or "es"
    data = _ok(
        await http.get(
            f"https://{lang}.wikipedia.org/w/api.php",
            params={
                "action": "query",
                "list": "search",
                "srsearch": q,
                "srlimit": n,
                "format": "json",
                "utf8": 1,
            },
        )
    )
    return [
        SearchResult(
            r["title"],
            f"https://{lang}.wikipedia.org/wiki/{r['title'].replace(' ', '_')}",
            _clean(r.get("snippet", "")),
        )
        for r in data.get("query", {}).get("search", [])
    ]


ENGINES = {
    "tavily": _tavily,
    "brave": _brave,
    "ollama": _ollama,
    "searxng": _searxng,
    "wikipedia": _wikipedia,
}

ENGINE_LABELS = {
    "tavily": "Tavily",
    "brave": "Brave Search",
    "ollama": "Ollama",
    "searxng": "SearXNG",
    "wikipedia": "Wikipedia",
}


def format_results(results: list[SearchResult], numbers: dict[str, int], engine: str) -> str:
    """Resultados numerados de forma estable en toda la ejecucion ([n] no se repite)."""
    lines: list[str] = []
    for r in results:
        n = numbers.setdefault(r.url, len(numbers) + 1)
        lines.append(f"[{n}] {r.title}\nURL: {r.url}\n{r.snippet}".rstrip())
    note = ""
    if engine == "wikipedia":
        note = (
            "\n\n(Solo Wikipedia: no hay buscador web configurado. Para noticias o datos de hoy, usa el "
            "navegador o pide al usuario que configure la busqueda en Ajustes → Búsqueda web.)"
        )
    body = "\n\n".join(lines) if lines else "Sin resultados."
    return f"Resultados ({ENGINE_LABELS.get(engine, engine)}):\n\n{body}{note}"


_RESEARCH_ASK = re.compile(
    r"\binvestig\w*\s+(?:\w+\s+){0,3}?(?:a\s+fondo|en\s+profundidad|exhaustiv\w*|complet\w*)"
    r"|\binvestigaci[oó]n\s+(?:a\s+fondo|en\s+profundidad|exhaustiva|completa|profunda)"
    r"|\bdeep\s+research\b|\bresearch\s+(?:in\s+depth|thoroughly)\b"
    r"|\b(?:haz(?:me)?|prepara(?:me)?|escr[ií]be(?:me)?)\s+(?:un|una)\s+(?:informe|investigaci[oó]n)\b",
    re.IGNORECASE,
)


def wants_research(text: str) -> bool:
    """El mensaje pide una investigacion a fondo (sin boton: basta con pedirlo)."""
    return bool(_RESEARCH_ASK.search(text))


RESEARCH_PROMPT = """
# Investigacion a fondo
El usuario ha pedido una investigacion a fondo. Trabaja asi:
1. Divide la pregunta en 3-6 subpreguntas concretas que, juntas, la respondan.
2. Lanza un subagente `researcher` por subpregunta con `spawn_agent` (en paralelo) y
   espera con `wait_agents`. Pide a cada uno datos concretos con sus URLs.
3. Completa los huecos tu mismo con `web_search` y `web_fetch`. Contrasta: si dos
   fuentes discrepan, dilo. Prefiere fuentes primarias y recientes.
4. Escribe el informe como artefacto Markdown (`artifact`, kind "markdown"): resumen
   ejecutivo, secciones por tema, conclusiones y una seccion final "Fuentes" con la
   lista numerada [n] Titulo — URL. Cita con [n] cada dato en el texto.
5. Responde en el chat con un resumen de 3-5 lineas y di que el informe esta en el
   artefacto.
"""
