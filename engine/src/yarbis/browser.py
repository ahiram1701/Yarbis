"""Navegador controlado por el agente (Playwright, extra opcional `yarbis[browser]`).

Usa el Edge/Chrome del sistema (sin descargar navegadores) con un perfil propio en
<home>/browser-profile. El modelo ve la pagina como texto: un resumen con las
referencias [n] de los elementos interactivos, que luego usa para pulsar o escribir.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

MAX_SNAPSHOT_CHARS = 12_000

# Marca los elementos interactivos visibles con data-yarbis-ref y devuelve su lista.
SNAPSHOT_JS = """
() => {
  const selector = 'a[href], button, input, select, textarea, summary, [role=button], [role=link], [role=checkbox], [role=tab], [role=menuitem], [contenteditable=true]';
  document.querySelectorAll('[data-yarbis-ref]').forEach(e => e.removeAttribute('data-yarbis-ref'));
  const out = [];
  let n = 0;
  for (const el of document.querySelectorAll(selector)) {
    const r = el.getBoundingClientRect();
    const style = getComputedStyle(el);
    if (r.width === 0 || r.height === 0 || style.visibility === 'hidden' || style.display === 'none') continue;
    if (el.disabled) continue;
    n += 1;
    el.setAttribute('data-yarbis-ref', String(n));
    const tag = el.tagName.toLowerCase();
    const role = el.getAttribute('role') || (tag === 'a' ? 'enlace' : tag === 'input' ? (el.type || 'texto') : tag);
    let name = el.getAttribute('aria-label') || el.innerText || el.value || el.placeholder || el.title || el.name || '';
    name = name.replace(/\\s+/g, ' ').trim().slice(0, 80);
    let extra = '';
    if (tag === 'a') extra = ' -> ' + (el.getAttribute('href') || '').slice(0, 80);
    if (tag === 'input' && (el.type === 'checkbox' || el.type === 'radio')) extra = el.checked ? ' (marcado)' : '';
    out.push('[' + n + '] ' + role + ' "' + name + '"' + extra);
  }
  const text = (document.body ? document.body.innerText : '').replace(/\\n{3,}/g, '\\n\\n');
  return { title: document.title, url: location.href, elements: out, text };
}
"""


class BrowserError(Exception):
    pass


def check_url(url: str) -> str:
    """Solo http(s): nada de file://, javascript: ni esquemas internos del navegador."""
    if "://" not in url and not url.startswith(("about:", "data:", "javascript:")):
        url = "https://" + url
    scheme = urlparse(url).scheme.lower()
    if scheme not in ("http", "https"):
        raise BrowserError(f"Esquema no permitido: {scheme}: (solo http y https)")
    return url


def _channels() -> list[str | None]:
    if sys.platform == "win32":
        return ["msedge", "chrome", None]
    if sys.platform == "darwin":
        return ["chrome", "msedge", None]
    return ["chrome", "chromium", None]


class BrowserManager:
    def __init__(self, profile_dir: Path, *, headless: bool = False) -> None:
        self.profile_dir = profile_dir
        self.headless = headless
        self._lock = asyncio.Lock()
        self._playwright: Any = None
        self._context: Any = None
        self._page: Any = None

    @property
    def running(self) -> bool:
        return self._context is not None

    async def page(self) -> Any:
        async with self._lock:
            if self._page is not None and not self._page.is_closed():
                return self._page
            context: Any = self._context or await self._launch()
            pages = [p for p in context.pages if not p.is_closed()]
            self._page = pages[-1] if pages else await context.new_page()
            return self._page

    async def _launch(self) -> Any:
        try:
            from playwright.async_api import async_playwright
        except ImportError as exc:
            raise BrowserError(
                "El navegador no esta instalado. Instala el extra: uv pip install 'yarbis[browser]'"
            ) from exc
        self._playwright = await async_playwright().start()
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        errors: list[str] = []
        for channel in _channels():
            try:
                self._context = await self._playwright.chromium.launch_persistent_context(
                    str(self.profile_dir),
                    channel=channel,
                    headless=self.headless,
                    accept_downloads=False,
                    viewport={"width": 1280, "height": 860},
                )
                break
            except Exception as exc:
                errors.append(f"{channel or 'chromium'}: {str(exc).splitlines()[0]}")
        if self._context is None:
            await self._playwright.stop()
            self._playwright = None
            raise BrowserError("No se pudo abrir ningun navegador (" + "; ".join(errors) + ")")
        self._context.on("page", self._on_page)
        return self._context

    def _on_page(self, page: Any) -> None:
        # Las ventanas nuevas (target=_blank) pasan a ser la pagina activa.
        self._page = page

    async def snapshot(self) -> str:
        page = await self.page()
        data = await page.evaluate(SNAPSHOT_JS)
        elements = "\n".join(data["elements"]) or "(ninguno)"
        body = (
            f"# {data['title']}\nURL: {data['url']}\n\n## Elementos\n{elements}\n\n## Texto\n{data['text']}"
        )
        if len(body) > MAX_SNAPSHOT_CHARS:
            body = body[:MAX_SNAPSHOT_CHARS] + "\n[... recortado]"
        return body

    async def navigate(self, url: str) -> str:
        page = await self.page()
        await page.goto(check_url(url), wait_until="domcontentloaded", timeout=30_000)
        return await self.snapshot()

    async def _element(self, ref: int) -> Any:
        page = await self.page()
        element = await page.query_selector(f'[data-yarbis-ref="{int(ref)}"]')
        if element is None:
            raise BrowserError(f"No existe el elemento [{ref}]; pide una instantanea nueva")
        return element

    async def click(self, ref: int) -> str:
        page = await self.page()
        await (await self._element(ref)).click(timeout=10_000)
        await page.wait_for_load_state("domcontentloaded")
        return await self.snapshot()

    async def type(self, ref: int, text: str, *, submit: bool = False) -> str:
        element = await self._element(ref)
        await element.fill(text, timeout=10_000)
        if submit:
            await element.press("Enter")
            await (await self.page()).wait_for_load_state("domcontentloaded")
        return await self.snapshot()

    async def screenshot(self) -> bytes:
        return await (await self.page()).screenshot(type="png")

    async def close(self) -> None:
        async with self._lock:
            if self._context is not None:
                await self._context.close()
            if self._playwright is not None:
                await self._playwright.stop()
            self._context = self._playwright = self._page = None
