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


async def test_computer_control_asks_once_per_task(workspace: Path):
    from yarbis.core.events import Event, PermissionRequested
    from yarbis.core.messages import ToolUseBlock
    from yarbis.permissions import PermissionPolicy, Rule, WorkspaceGuard
    from yarbis.tools.base import ToolContext
    from yarbis.tools.builtin import builtin_registry
    from yarbis.tools.executor import PermissionAnswer, ToolExecutor

    asked: list[PermissionRequested] = []

    async def approver(request: PermissionRequested) -> PermissionAnswer:
        asked.append(request)
        return PermissionAnswer(allowed=True, remember=True)

    async def emit(_event: Event) -> None:
        pass

    def task(policy: PermissionPolicy) -> tuple[ToolExecutor, ToolExecutor, ToolContext]:
        ctx = ToolContext(
            workspace=WorkspaceGuard(workspace),
            run_id="r",
            extras={"computer": ComputerController(FakeBackend())},
        )
        # El subagente comparte la politica de la tarea.
        main = ToolExecutor(builtin_registry(), policy, approver=approver)
        child = ToolExecutor(builtin_registry(), policy, approver=approver)
        return main, child, ctx

    def click(n: int) -> ToolUseBlock:
        return ToolUseBlock(id=f"c{n}", name="computer_click", input={"x": n, "y": n})

    policy = PermissionPolicy(mode=Mode.ASK)
    main, child, ctx = task(policy)
    for n in range(3):
        [result] = await main.execute([click(n)], ctx, emit)
        assert not result.is_error
    [result] = await child.execute([click(9)], ctx, emit)
    assert not result.is_error
    assert len(asked) == 1 and asked[0].task_grant == "computer" and asked[0].remember_rule is None
    assert "computer" in policy.grants and not policy.rules  # nada guardado para siempre

    # Otra tarea: vuelve a preguntar.
    main, _, ctx = task(PermissionPolicy(mode=Mode.ASK))
    await main.execute([click(1)], ctx, emit)
    assert len(asked) == 2

    # Una regla deny gana aunque la tarea tenga el permiso.
    deny = PermissionPolicy(mode=Mode.ASK, rules=[Rule.parse("deny", "computer_type")])
    deny.grants.add("computer")
    main, _, ctx = task(deny)
    [typed] = await main.execute(
        [ToolUseBlock(id="t", name="computer_type", input={"text": "hola"})], ctx, emit
    )
    assert typed.is_error and len(asked) == 2


async def test_parallel_subagents_share_one_task_grant_request(workspace: Path):
    import asyncio

    from yarbis.core.events import Event, PermissionRequested
    from yarbis.core.messages import ToolUseBlock
    from yarbis.permissions import PermissionPolicy, WorkspaceGuard
    from yarbis.tools.base import ToolContext
    from yarbis.tools.builtin import builtin_registry
    from yarbis.tools.executor import PermissionAnswer, ToolExecutor

    asked: list[PermissionRequested] = []
    gate = asyncio.Event()

    async def approver(request: PermissionRequested) -> PermissionAnswer:
        asked.append(request)
        await gate.wait()  # el usuario tarda en contestar
        return PermissionAnswer(allowed=True, remember=True)

    async def emit(_event: Event) -> None:
        pass

    policy = PermissionPolicy(mode=Mode.ASK)
    ctx = ToolContext(
        workspace=WorkspaceGuard(workspace),
        run_id="r",
        extras={"computer": ComputerController(FakeBackend())},
    )
    agents = [ToolExecutor(builtin_registry(), policy, approver=approver) for _ in range(2)]
    runs = [
        asyncio.create_task(
            a.execute([ToolUseBlock(id=f"c{i}", name="computer_click", input={"x": 1, "y": 1})], ctx, emit)
        )
        for i, a in enumerate(agents)
    ]
    await asyncio.sleep(0.05)
    assert len(asked) == 1  # el segundo espera la respuesta del primero
    gate.set()
    results = await asyncio.gather(*runs)
    assert all(not r[0].is_error for r in results) and len(asked) == 1


class FakeInspector(FakeBackend):
    """Equipo falso con accesibilidad: una calculadora."""

    def __init__(self) -> None:
        super().__init__()
        from yarbis.computer import Element

        self.window = "Escritorio"
        self.controls = [Element("Botón", "Siete", 1000, 900), Element("Botón", "Fuera", 9000, 100)]
        self.focused: list[str] = []
        self.opened: list[str] = []

    def elements(self):  # type: ignore[no-untyped-def]
        return self.window, self.controls

    def windows(self) -> list[str]:
        return ["Calculadora", "Bloc de notas"]

    def focus(self, title: str) -> str | None:
        match = next((w for w in self.windows() if title.lower() in w.lower()), None)
        if match:
            self.focused.append(match)
            self.window = match
        return match

    def open(self, target: str) -> None:
        self.opened.append(target)
        self.window = "Calculadora"


async def test_screenshot_lists_controls_and_clicks_by_number(workspace: Path, monkeypatch):
    from yarbis.permissions import WorkspaceGuard
    from yarbis.tools.base import ToolContext
    from yarbis.tools.builtin import computer as tools

    monkeypatch.setattr(tools, "SETTLE_SECONDS", 0)
    backend = FakeInspector()
    ctx = ToolContext(
        workspace=WorkspaceGuard(workspace), run_id="r", extras={"computer": ComputerController(backend)}
    )
    shot = await tools.computer_screenshot.call(tools.computer_screenshot.args_model(), ctx)  # type: ignore[attr-defined]
    text = shot.text
    # Escala 2 (2560 -> 1280): el centro real (1000, 900) es (500, 450) en la captura.
    assert "Ventana activa: Escritorio" in text and "[1] Botón «Siete» (500, 450)" in text
    assert "Fuera" not in text  # fuera de la pantalla capturada
    assert "Ventanas abiertas: Calculadora | Bloc de notas" in text

    args = tools.computer_click.args_model(element=1)  # type: ignore[attr-defined]
    out = await tools.computer_click.call(args, ctx)  # type: ignore[attr-defined]
    assert "«Siete»" in out.text and backend.calls[-1] == ("click", 1000, 900, "left", 1)

    from yarbis.tools.base import ToolError

    with pytest.raises(ToolError, match="No hay elemento"):
        await tools.computer_click.call(tools.computer_click.args_model(element=7), ctx)  # type: ignore[attr-defined]
    with pytest.raises(ToolError, match="element"):
        await tools.computer_click.call(tools.computer_click.args_model(), ctx)  # type: ignore[attr-defined]


async def test_open_and_focus_windows(workspace: Path, monkeypatch):
    import asyncio

    from yarbis.permissions import WorkspaceGuard
    from yarbis.tools.base import ToolContext, ToolError
    from yarbis.tools.builtin import computer as tools

    monkeypatch.setattr(tools, "SETTLE_SECONDS", 0)
    real_sleep = asyncio.sleep
    monkeypatch.setattr(tools.asyncio, "sleep", lambda _s: real_sleep(0))
    backend = FakeInspector()
    ctx = ToolContext(
        workspace=WorkspaceGuard(workspace), run_id="r", extras={"computer": ComputerController(backend)}
    )
    out = await tools.computer_open.call(tools.computer_open.args_model(target="calculadora"), ctx)  # type: ignore[attr-defined]
    assert backend.opened == ["calculadora"] and "Ventana activa: Calculadora" in out.text

    out = await tools.computer_focus.call(tools.computer_focus.args_model(window="bloc"), ctx)  # type: ignore[attr-defined]
    assert backend.focused == ["Bloc de notas"] and "Al frente: Bloc de notas" in out.text
    with pytest.raises(ToolError, match="Abiertas: Calculadora"):
        await tools.computer_focus.call(tools.computer_focus.args_model(window="excel"), ctx)  # type: ignore[attr-defined]


def test_grants_expire_after_30_minutes_without_use():
    from yarbis.permissions import GrantStore

    now = [0.0]
    store = GrantStore(ttl=1800, clock=lambda: now[0])
    voice = store.for_conversation("c1")
    voice.add("computer")
    now[0] = 1700
    assert "computer" in store.for_conversation("c1")  # otra frase (otra ejecucion): sigue
    now[0] = 3400
    assert "computer" in voice  # cada uso lo renueva
    assert "computer" not in store.for_conversation("c2")  # otra conversacion: no
    now[0] = 5300
    assert "computer" not in voice  # 30 min sin usarlo: caduca


async def test_computer_grant_spans_the_conversation_runs(make_runtime):
    runtime = await make_runtime()
    conv = await runtime.store.create_conversation()

    async def approver(_request):  # type: ignore[no-untyped-def]
        raise AssertionError("no deberia preguntar")

    runtime.grants.for_conversation(conv.id).add("computer")
    runner, _ = await runtime._runner_factory(conv.id, approver)
    assert "computer" in runner.executor.policy.grants
    unattended, _ = await runtime._runner_factory(conv.id, approver, forced_mode="proactive")
    assert "computer" not in unattended.executor.policy.grants  # lo desatendido no lo hereda


async def test_full_mode_never_asks_for_computer_control(workspace: Path):
    from yarbis.core.events import Event, PermissionRequested
    from yarbis.core.messages import ToolUseBlock
    from yarbis.permissions import PermissionPolicy, WorkspaceGuard
    from yarbis.tools.base import ToolContext
    from yarbis.tools.builtin import builtin_registry
    from yarbis.tools.executor import PermissionAnswer, ToolExecutor

    asked: list[PermissionRequested] = []

    async def approver(request: PermissionRequested) -> PermissionAnswer:
        asked.append(request)
        return PermissionAnswer(allowed=False)

    async def emit(_event: Event) -> None:
        pass

    ctx = ToolContext(
        workspace=WorkspaceGuard(workspace),
        run_id="r",
        extras={"computer": ComputerController(FakeBackend())},
    )
    executor = ToolExecutor(builtin_registry(), PermissionPolicy(mode=Mode.FULL), approver=approver)
    [result] = await executor.execute(
        [ToolUseBlock(id="c", name="computer_click", input={"x": 1, "y": 1})], ctx, emit
    )
    assert not result.is_error and asked == []
