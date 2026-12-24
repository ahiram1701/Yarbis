"""F5: cliente y servidor MCP, skills y plugins."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer

from yarbis.api.app import create_app
from yarbis.config import McpServerConfig
from yarbis.core.messages import Message
from yarbis.mcp import McpManager, load_catalog, tool_name
from yarbis.mcp.server import build_server
from yarbis.permissions import Mode
from yarbis.plugins import PluginError, PluginStore
from yarbis.providers.base import ModelRequest, PTextDelta, PToolCall
from yarbis.providers.fake import FakeProvider
from yarbis.secrets import MemorySecretStore
from yarbis.skills import load_skills, prompt_section
from yarbis.tools.base import ToolError


def demo_server() -> MCPServer:
    server = MCPServer("demo")

    @server.tool()
    def add(a: int, b: int) -> int:
        """Suma dos enteros."""
        return a + b

    @server.tool()
    def explode() -> str:
        """Siempre falla."""
        raise ValueError("boom")

    return server


def inproc(_config: McpServerConfig) -> Client:
    return Client(demo_server())


# --------------------------------------------------------------------------- cliente MCP


async def test_manager_inprocess_tools_and_errors(tmp_path: Path):
    manager = McpManager(MemorySecretStore(), tmp_path, client_factory=inproc)
    await manager.apply([McpServerConfig(name="demo", risk="read")])
    await manager.wait_ready(10)
    [status] = manager.status()
    assert status.state == "connected", status.error
    assert {t.name for t in status.tools} == {"add", "explode"}
    defs = {d.name: d for d in manager.definitions()}
    assert set(defs) == {"mcp__demo__add", "mcp__demo__explode"}
    add = defs["mcp__demo__add"]
    assert add.spec().input_schema["properties"].keys() == {"a", "b"}
    assert str(add.risk) == "read"
    assert await add.func(a=2, b=3) == "5"
    with pytest.raises(ToolError, match="explode"):  # el SDK no filtra el mensaje interno
        await defs["mcp__demo__explode"].func()
    # Quitarlo de la config cierra la conexion.
    await manager.apply([])
    assert manager.status() == [] and manager.definitions() == []
    await manager.close()


async def test_manager_real_stdio_server(tmp_path: Path):
    script = tmp_path / "srv.py"
    script.write_text(
        "from mcp.server.mcpserver import MCPServer\n"
        "s = MCPServer('stdio-demo')\n"
        "@s.tool()\n"
        "def echo(text: str) -> str:\n"
        "    return 'eco:' + text\n"
        "s.run('stdio')\n",
        encoding="utf-8",
    )
    manager = McpManager(MemorySecretStore(), tmp_path / "logs")
    await manager.apply([McpServerConfig(name="local", command=sys.executable, args=[str(script)])])
    await manager.wait_ready(60)
    [status] = manager.status()
    assert status.state == "connected", status.error
    [definition] = manager.definitions()
    assert await definition.func(text="hola") == "eco:hola"
    await manager.close()
    assert manager.status() == []


async def test_missing_secret_marks_error(tmp_path: Path):
    manager = McpManager(MemorySecretStore(), tmp_path)
    config = McpServerConfig(name="gh", transport="http", url="https://example.invalid/mcp",
                             headers={"Authorization": "Bearer ${secret:gh-token}"})  # fmt: skip
    assert config.secret_names() == {"gh-token"}
    await manager.apply([config])
    await manager.wait_ready(10)
    [status] = manager.status()
    assert status.state == "error" and "gh-token" in (status.error or "")
    await manager.close()


def test_tool_name_is_sanitized_and_catalog_loads():
    assert tool_name("srv", "do.thing/now") == "mcp__srv__do_thing_now"
    assert len(tool_name("s", "x" * 100)) == 64
    catalog = {c.id: c for c in load_catalog()}
    assert {"filesystem", "github", "playwright"} <= set(catalog)
    assert catalog["github"].server.secret_names() == {"github-token"}


async def test_agent_uses_mcp_tool(make_runtime):
    seen: list[set[str]] = []

    def script(request: ModelRequest):
        seen.append({t.name for t in request.tools})
        last = request.messages[-1]
        if last.tool_results:
            return [PTextDelta(text=f"resultado {last.tool_results[0].content}")]
        return [PToolCall(id="m", name="mcp__demo__add", input={"a": 20, "b": 22})]

    runtime = await make_runtime(FakeProvider(script), mode=Mode.ASK)
    runtime.mcp.client_factory = inproc
    runtime.settings.mcp_servers = [McpServerConfig(name="demo", risk="read")]
    await runtime.apply_extensions()
    conv = await runtime.store.create_conversation()
    run_id = await runtime.runs.start(conv.id, Message.user("suma"))
    await runtime.runs.wait(run_id)
    messages = await runtime.store.load_messages(conv.id)
    assert messages[-1].text == "resultado 42"
    assert "mcp__demo__add" in seen[0]


# --------------------------------------------------------------------------- servidor MCP


async def test_yarbis_as_mcp_server(make_runtime, workspace: Path):
    (workspace / "nota.txt").write_text("hola desde yarbis")
    runtime = await make_runtime()
    async with Client(build_server(runtime, Mode.PLAN)) as client:
        names = {t.name for t in (await client.list_tools()).tools}
        assert {"read_file", "grep", "memory_search"} <= names
        assert "spawn_agent" not in names and "forge_propose_tool" not in names
        read = await client.call_tool("read_file", {"path": "nota.txt"})
        assert not read.is_error and "hola desde yarbis" in read.content[0].text
        write = await client.call_tool("write_file", {"path": "x.txt", "content": "no"})
        assert write.is_error
    assert not (workspace / "x.txt").exists()


# --------------------------------------------------------------------------- skills


def make_skill(root: Path, name: str, description: str, body: str = "Pasos.") -> Path:
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {description}\n---\n{body}\n")
    return folder


def test_skill_sources_and_priority(tmp_path: Path, workspace: Path):
    make_skill(tmp_path / "user", "informe", "version usuario")
    make_skill(workspace / ".yarbis" / "skills", "informe", "version workspace")
    make_skill(tmp_path / "plug" / "skills", "plugskill", "del plugin")
    skills = load_skills(
        user_dir=tmp_path / "user", workspace=workspace, plugin_dirs=[("p", tmp_path / "plug" / "skills")]
    )
    assert skills["informe"].description == "version workspace"
    assert skills["plugskill"].source == "plugin:p"
    assert "forjar-herramienta" in skills  # integrada
    assert "**informe**" in prompt_section(skills)
    assert "plugskill" not in load_skills(user_dir=tmp_path / "user", disabled=["plugskill"])


async def test_use_skill_in_a_run(make_runtime, tmp_path: Path):
    folder = make_skill(tmp_path / "home" / "skills", "receta", "Como cocinar", body="Hierve agua.")
    (folder / "extra.md").write_text("Sal al gusto.")
    systems: list[str] = []

    def script(request: ModelRequest):
        systems.append(request.system)
        last = request.messages[-1]
        results = last.tool_results
        if not results:
            return [
                PToolCall(id="a", name="use_skill", input={"name": "receta"}),
                PToolCall(id="b", name="use_skill", input={"name": "receta", "file": "extra.md"}),
                PToolCall(id="c", name="use_skill", input={"name": "receta", "file": "../../yarbis.db"}),
            ]
        return [PTextDelta(text=json.dumps({r.tool_use_id: [r.content, r.is_error] for r in results}))]

    runtime = await make_runtime(FakeProvider(script))
    conv = await runtime.store.create_conversation()
    run_id = await runtime.runs.start(conv.id, Message.user("cocina"))
    await runtime.runs.wait(run_id)
    out = json.loads((await runtime.store.load_messages(conv.id))[-1].text)
    assert out["a"][0].startswith("Hierve agua.") and "extra.md" in out["a"][0]
    assert out["b"] == ["Sal al gusto.", False]
    assert out["c"][1] is True
    assert "**receta**: Como cocinar" in systems[0]


# --------------------------------------------------------------------------- plugins


def make_plugin(root: Path, name: str = "demo-plugin") -> Path:
    folder = root / name
    make_skill(folder / "skills", "plugin-skill", "Skill del plugin")
    (folder / "agents").mkdir()
    (folder / "agents" / "revisor.md").write_text("---\nname: revisor\ndescription: Revisa\n---\nRevisa.\n")
    manifest = {
        "name": name,
        "version": "1.2.0",
        "description": "Plugin de prueba",
        "mcp_servers": [{"name": "plugsrv", "command": "plugsrv-bin"}],
    }
    (folder / "yarbis-plugin.json").write_text(json.dumps(manifest))
    return folder


def test_plugin_install_info_and_remove(tmp_path: Path):
    source = make_plugin(tmp_path / "src")
    store = PluginStore(tmp_path / "plugins")
    assert store.install(str(source)).name == "demo-plugin"
    with pytest.raises(PluginError, match="ya esta instalado"):
        store.install(str(source))
    store.install(str(source), replace=True)
    [info] = store.info([])
    assert info.version == "1.2.0" and info.skills == ["plugin-skill"] and info.agents == ["revisor"]
    [server] = store.mcp_servers([])
    assert server.plugin == "demo-plugin" and server.cwd == str(tmp_path / "plugins" / "demo-plugin")
    assert store.mcp_servers(["demo-plugin"]) == []
    store.remove("demo-plugin")
    assert store.info([]) == []
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "yarbis-plugin.json").write_text('{"name": "../x"}')
    with pytest.raises(PluginError):
        store.install(str(bad))
    with pytest.raises(PluginError):
        store.install("ftp://nope")


async def test_plugin_contributes_to_runtime(make_runtime, tmp_path: Path):
    runtime = await make_runtime()
    runtime.plugins.install(str(make_plugin(tmp_path / "src")))
    assert "plugin-skill" in runtime.skills()
    assert [s.name for s in runtime.mcp_servers()] == ["plugsrv"]
    runtime.settings.mcp_servers = [McpServerConfig(name="plugsrv", command="mio", enabled=False)]
    assert runtime.mcp_servers()[0].command == "mio"  # el del usuario gana


async def test_extensions_api(make_runtime, tmp_path: Path):
    runtime = await make_runtime()
    app = create_app(runtime, token="t")
    headers = {"Authorization": "Bearer t"}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
    ) as http:
        catalog = (await http.get("/api/mcp/catalog", headers=headers)).json()
        assert any(c["id"] == "github" for c in catalog)
        assert (await http.get("/api/mcp", headers=headers)).json() == []
        source = make_plugin(tmp_path / "src")
        installed = await http.post("/api/plugins", json={"source": str(source)}, headers=headers)
        assert installed.status_code == 200 and installed.json()[0]["name"] == "demo-plugin"
        skills = {s["name"]: s for s in (await http.get("/api/skills", headers=headers)).json()}
        assert skills["plugin-skill"]["source"] == "plugin:demo-plugin"
        assert (await http.post("/api/plugins", json={"source": "nope"}, headers=headers)).status_code == 422
        assert (await http.delete("/api/plugins/demo-plugin", headers=headers)).status_code == 204
        assert (await http.get("/api/plugins", headers=headers)).json() == []


async def test_oauth_loopback_and_token_storage(tmp_path: Path):
    import asyncio

    from mcp.shared.auth import OAuthToken

    from yarbis.mcp import KeyringTokenStorage, LoopbackCallback

    callback = LoopbackCallback(port=0)
    await callback.start()
    assert callback._server is not None
    port = callback._server.sockets[0].getsockname()[1]
    waiter = asyncio.create_task(callback.wait(10))
    async with httpx.AsyncClient() as http:
        page = await http.get(f"http://127.0.0.1:{port}/callback?code=abc&state=xyz")
    assert "autorizacion recibida" in page.text
    assert await waiter == ("abc", "xyz", None)

    secrets = MemorySecretStore()
    storage = KeyringTokenStorage(secrets, "gh")
    assert await storage.get_tokens() is None
    await storage.set_tokens(OAuthToken(access_token="tok", token_type="Bearer"))
    assert (await storage.get_tokens()).access_token == "tok"
    storage.clear()
    assert await storage.get_tokens() is None


async def _fake_login(monkeypatch, config, secrets):
    """Conexion con OAuth contra un servidor simulado; el «navegador» acepta al momento."""
    import asyncio
    import json
    import socket
    from urllib.parse import parse_qs, urlparse

    import httpx2

    from yarbis import mcp as mcp_module
    from yarbis.mcp import McpConnection

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    monkeypatch.setattr(mcp_module, "OAUTH_PORT", port)
    seen: dict[str, object] = {"registered": 0, "active": 0, "peak": 0}
    base, issuer = "https://mcp.test", "https://accounts.google.com"
    tasks = []

    def handler(request):
        path = request.url.path
        if "oauth-protected-resource" in path:
            meta = {
                "resource": f"{base}/mcp",
                "authorization_servers": [issuer],
                "scopes_supported": ["mail"],
            }
            return httpx2.Response(200, json=meta)
        if "well-known" in path:
            meta = {
                "issuer": issuer,
                "authorization_endpoint": f"{issuer}/auth",
                "token_endpoint": f"{issuer}/token",
                "response_types_supported": ["code"],
                "code_challenge_methods_supported": ["S256"],
            }
            return httpx2.Response(200, json=meta)
        if path == "/token":
            seen["token"] = parse_qs(request.content.decode())
            body = {"access_token": "tok", "token_type": "Bearer", "refresh_token": "r", "expires_in": 3600}
            return httpx2.Response(200, json=body)
        if path == "/register":
            seen["registered"] = 1
            return httpx2.Response(201, json={**json.loads(request.content), "client_id": "auto"})
        if request.headers.get("authorization") == "Bearer tok":
            return httpx2.Response(200, text="dentro")
        return httpx2.Response(401)

    def browser(url):
        async def accept():
            seen["active"] = int(str(seen["active"])) + 1
            seen["peak"] = max(int(str(seen["peak"])), int(str(seen["active"])))
            await asyncio.sleep(0.05)
            seen["active"] = int(str(seen["active"])) - 1
            query = parse_qs(urlparse(url).query)
            async with httpx.AsyncClient() as http:
                await http.get(f"http://127.0.0.1:{port}/callback?code=c&state={query['state'][0]}")

        seen["url"] = parse_qs(urlparse(url).query)
        tasks.append(asyncio.ensure_future(accept()))

    monkeypatch.setattr(mcp_module.webbrowser, "open", browser)

    async def login(cfg):
        conn = McpConnection(cfg, secrets, Path())
        transport = httpx2.MockTransport(handler)
        async with httpx2.AsyncClient(transport=transport, auth=conn._oauth_provider()) as http:
            return await http.get(f"{base}/mcp")

    pages = await asyncio.gather(*(login(c) for c in config))
    return pages, seen


def _oauth_server(name: str, **extra):
    return McpServerConfig(name=name, transport="http", url="https://mcp.test/mcp", oauth=True, **extra)


async def test_own_oauth_client_is_used_and_can_renew(monkeypatch):
    secrets = MemorySecretStore()
    secrets.set("google-oauth-secret", "s3cr3t")
    config = _oauth_server("gmail", oauth_client_id="yo", oauth_client_secret="google-oauth-secret")
    assert config.secret_names() == {"google-oauth-secret"}
    pages, seen = await _fake_login(monkeypatch, [config], secrets)
    assert pages[0].text == "dentro"
    assert seen["registered"] == 0
    assert seen["url"]["client_id"] == ["yo"]
    assert seen["url"]["access_type"] == ["offline"]
    assert seen["token"]["client_secret"] == ["s3cr3t"]
    assert secrets.get("mcp-oauth-gmail-client") is None  # el secreto no se copia a otra clave


async def test_logins_go_one_at_a_time(monkeypatch):
    configs = [_oauth_server("uno"), _oauth_server("dos")]
    pages, seen = await _fake_login(monkeypatch, configs, MemorySecretStore())
    assert [p.text for p in pages] == ["dentro", "dentro"]
    assert seen["registered"] == 1
    assert seen["peak"] == 1


def test_missing_oauth_secret_is_explained():
    from yarbis.mcp import McpConnection

    config = _oauth_server("gmail", oauth_client_id="yo", oauth_client_secret="google-oauth-secret")
    with pytest.raises(ToolError, match="google-oauth-secret"):
        McpConnection(config, MemorySecretStore(), Path())._oauth_provider()


def test_new_connectors_ask_before_acting():
    from yarbis.mcp import load_catalog

    catalog = {e.id: e for e in load_catalog()}
    for name in ("notion", "linear", "todoist", "gmail", "google-calendar"):
        server = catalog[name].server
        assert server.oauth
        assert server.risk == "external"
        assert server.url.startswith("https://")
    assert "http://127.0.0.1:33418/callback" in " ".join(catalog["gmail"].steps)


async def test_saving_a_secret_retries_only_its_servers(make_runtime):
    runtime = await make_runtime()
    config = McpServerConfig(name="eco", command="x", env={"K": "${secret:mi-clave}"})
    other = McpServerConfig(name="otro", command="x")
    runtime.settings.mcp_servers = [config, other]
    retried: list[str] = []

    async def reconnect(name):
        retried.append(name)

    from yarbis.mcp import McpConnection

    for item in (config, other):
        runtime.mcp.connections[item.name] = McpConnection(item, runtime.secrets, Path())
    runtime.mcp.reconnect = reconnect
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(runtime, token="t")), base_url="http://127.0.0.1"
    ) as http:
        saved = await http.put(
            "/api/secrets/mi-clave", json={"value": "v"}, headers={"Authorization": "Bearer t"}
        )
    assert saved.status_code == 204
    assert retried == ["eco"]
    runtime.mcp.connections.clear()
