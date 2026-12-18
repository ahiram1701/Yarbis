"""Descarga de paginas web como texto."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from typing import Annotated

import httpx
from pydantic import Field

from yarbis.permissions import Risk
from yarbis.tools.base import ToolContext, ToolError, tool

MAX_BYTES = 3_000_000
_BLOCK_TAGS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article"}


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style", "noscript", "svg"):
            self._skip += 1
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "noscript", "svg") and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    parser = _TextExtractor()
    parser.feed(html)
    text = "".join(parser.parts)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


@tool(risk=Risk.EXTERNAL, category="web", subject="url", timeout=60)
async def web_fetch(url: Annotated[str, Field(description="URL http(s) a descargar")]) -> str:
    """Descarga una URL y devuelve su texto (HTML convertido a texto plano)."""
    if not url.startswith(("http://", "https://")):
        raise ToolError("Solo se admiten URLs http(s).")
    headers = {"User-Agent": "Yarbis/2 (+https://github.com/ahiram1701/Yarbis)"}
    async with httpx.AsyncClient(follow_redirects=True, timeout=30, headers=headers) as client:
        try:
            response = await client.get(url)
        except httpx.HTTPError as exc:
            raise ToolError(f"No pude descargar {url}: {exc}") from exc
    if len(response.content) > MAX_BYTES:
        raise ToolError(f"Respuesta demasiado grande ({len(response.content)} bytes).")
    kind = response.headers.get("content-type", "")
    body = response.text
    if "html" in kind:
        body = html_to_text(body)
    return f"[HTTP {response.status_code}] {response.url}\n\n{body}"


@tool(risk=Risk.READ, category="web", timeout=60)
async def web_search(
    query: Annotated[str, Field(min_length=1, description="Lo que buscar, como en un buscador")],
    count: Annotated[int, Field(ge=1, le=20, description="Cuantos resultados")] = 8,
    *,
    ctx: ToolContext,
) -> str:
    """Busca en la web. Devuelve resultados numerados [n] con titulo, URL y extracto.

    Cita en tu respuesta con [n] lo que saques de cada fuente. Para leer una pagina
    entera usa web_fetch con su URL.
    """
    from yarbis.search import SearchError, format_results, search

    web = ctx.extras.get("web")
    if web is None:
        raise ToolError("La busqueda web no esta disponible aqui.")
    settings, secrets = web()
    numbers: dict[str, int] = ctx.extras.setdefault("web_sources", {})
    try:
        engine, results = await search(query, count, settings, secrets)
    except SearchError as exc:
        raise ToolError(f"No pude buscar: {exc}") from exc
    return format_results(results, numbers, engine)
