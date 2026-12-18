"""F3: navegador, control del equipo e imagenes en resultados de herramientas."""

from __future__ import annotations

import io
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from PIL import Image

from yarbis.browser import BrowserError, BrowserManager, check_url
from yarbis.computer import ComputerController
from yarbis.core.messages import ImageBlock, Message, ToolResultBlock
from yarbis.permissions import Mode
from yarbis.providers.base import ModelRequest, PTextDelta, PToolCall
from yarbis.providers.fake import FakeProvider
from yarbis.providers.openai_format import to_openai_messages

PAGES = {
    "/": b"""<html><head><title>Inicio</title></head><body>
<h1>Tienda</h1><a href="/b">Ir a la busqueda</a>
<button style="display:none">Oculto</button></body></html>""",
    "/b": b"""<html><head><title>Busqueda</title></head><body>
<form action="/r"><input name="q" placeholder="Buscar"></form></body></html>""",
    "/r": b"""<html><head><title>Resultados</title></head><body><p>Resultados para la consulta</p></body></html>""",
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = PAGES.get(self.path.split("?")[0], b"no")
        if self.path.startswith("/r?"):
            body = body.replace(b"la consulta", self.path.split("q=")[1].encode())
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def site() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def test_check_url():
    assert check_url("example.com") == "https://example.com"
    for bad in ("file:///C:/Windows/win.ini", "javascript:alert(1)", "chrome://settings"):
        with pytest.raises(BrowserError):
            check_url(bad)


async def test_browser_navigates_clicks_and_types(site: str, tmp_path: Path):
    browser = BrowserManager(tmp_path / "perfil", headless=True)
    try:
        first = await browser.navigate(site)
    except BrowserError as exc:
        pytest.skip(f"Sin navegador en esta maquina: {exc}")
    try:
        assert "# Inicio" in first and '[1] enlace "Ir a la busqueda" -> /b' in first
        assert "Oculto" not in first.split("## Texto")[0]
        second = await browser.click(1)
        assert "# Busqueda" in second and '[1] text "Buscar"' in second
        third = await browser.type(1, "zapatos", submit=True)
        assert "Resultados para zapatos" in third
        png = await browser.screenshot()
        assert png.startswith(b"\x89PNG")
        with pytest.raises(BrowserError, match="No existe"):
            await browser.click(9)
    finally:
        await browser.close()


class FakeBackend:
    def __init__(self) -> None:
        self.calls: list[tuple[object, ...]] = []

    def screenshot(self) -> tuple[bytes, int, int]:
        out = io.BytesIO()
        Image.new("RGB", (2560, 1440), "white").save(out, format="PNG")
        return out.getvalue(), 2560, 1440

    def click(self, x: int, y: int, button: str, count: int) -> None:
        self.calls.append(("click", x, y, button, count))

    def type(self, text: str) -> None:
        self.calls.append(("type", text))

    def keys(self, combo: list[str]) -> None:
        self.calls.append(("keys", *combo))

    def scroll(self, x: int, y: int, dy: int) -> None:
        self.calls.append(("scroll", x, y, dy))


async def test_computer_scales_coordinates():
    backend = FakeBackend()
    computer = ComputerController(backend)
    screen = await computer.screenshot()
    assert (screen.width, screen.height, screen.scale) == (1280, 720, 2.0)
    await computer.click(100, 50, "right", 2)
    await computer.keys("ctrl + shift+esc")
    await computer.scroll(10, 10, -3)
    assert backend.calls == [
        ("click", 200, 100, "right", 2),
        ("keys", "ctrl", "shift", "esc"),
        ("scroll", 20, 20, -3),
    ]


async def test_computer_tools_ask_and_return_screenshots(make_runtime):
    backend = FakeBackend()
    seen: list[ModelRequest] = []

    def script(request: ModelRequest):
        seen.append(request)
        last = request.messages[-1]
        if last.tool_results:
            return [PTextDelta(text="visto")]
        return [
            PToolCall(id="s", name="computer_screenshot", input={}),
            PToolCall(id="c", name="computer_click", input={"x": 10, "y": 20}),
        ]

    runtime = await make_runtime(FakeProvider(script))
    runtime.computer = ComputerController(backend)
    runtime.overrides.mode = Mode.AUTO
    conv = await runtime.store.create_conversation()
    run_id = await runtime.runs.start(conv.id, Message.user("abre algo"))
    asked = []
    async for _, event in runtime.runs.subscribe(run_id, 0):
        if event.type == "permission.requested":
            asked.append(event.tool)
            runtime.runs.resolve_permission(run_id, event.request_id, allowed=True, remember=True)
    # CRITICAL pide permiso incluso en modo auto; la captura (READ) no.
    assert asked == ["computer_click"]
    assert backend.calls == [("click", 20, 40, "left", 1)]
    results = seen[-1].messages[-1].tool_results
    assert all(len(r.images) == 1 for r in results)
    openai = to_openai_messages("", [seen[-1].messages[-1]])
    assert [m["role"] for m in openai] == ["tool", "tool", "user"]
    assert sum(1 for p in openai[-1]["content"] if p["type"] == "image_url") == 2


def test_tool_result_images_roundtrip():
    block = ToolResultBlock(
        tool_use_id="x", content="ok", images=[ImageBlock(media_type="image/png", data="AA")]
    )
    assert ToolResultBlock.model_validate_json(block.model_dump_json()) == block
    assert ToolResultBlock.model_validate({"tool_use_id": "y", "content": "sin imagenes"}).images == []


def test_critical_ignores_allow_rules():
    from yarbis.permissions import PermissionPolicy, Risk, Rule

    policy = PermissionPolicy(mode=Mode.AUTO, rules=[Rule.parse("allow", "computer_*")])
    assert policy.decide("computer_click", Risk.CRITICAL).action == "ask"
    assert policy.decide("computer_screenshot", Risk.READ).action == "allow"
    deny = PermissionPolicy(mode=Mode.AUTO, rules=[Rule.parse("deny", "computer_click")])
    assert deny.decide("computer_click", Risk.CRITICAL).action == "deny"


async def test_screen_capture_endpoint_saves_an_attachment(make_runtime):
    import httpx

    from yarbis.api.app import create_app

    runtime = await make_runtime()
    runtime.computer = ComputerController(FakeBackend())
    app = create_app(runtime, token="t")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
    ) as client:
        response = await client.post("/api/screen/capture", headers={"Authorization": "Bearer t"})
    assert response.status_code == 201
    info = response.json()
    assert info["media_type"] == "image/png" and info["name"].startswith("pantalla-")
    stored = await runtime.store.get_attachment(info["id"])
    assert stored is not None
    with Image.open(runtime.blobs.path(stored.sha256)) as image:
        assert image.size == (1280, 720)
