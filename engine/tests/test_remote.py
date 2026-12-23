"""F8: acceso movil, cerrojo del modo proactivo y servicio de usuario."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from yarbis.api.app import create_app
from yarbis.remote import BackgroundLock, launchd_plist, schtasks_create, serve_command, systemd_unit


@pytest.fixture
def ui(tmp_path: Path) -> Path:
    folder = tmp_path / "ui"
    folder.mkdir()
    (folder / "index.html").write_text("<html>Yarbis movil</html>", encoding="utf-8")
    return folder


async def test_remote_access_with_device_token(make_runtime, ui: Path):
    runtime = await make_runtime()
    settings = runtime.settings.model_copy(deep=True)
    settings.remote.enabled = True
    settings.remote.mode = "ip"
    settings.remote.host = "100.64.1.2"
    await runtime.save_settings(settings)
    app = create_app(runtime, token="local", ui_dir=ui)
    remote = "http://100.64.1.2:8766"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=remote) as phone:
        # La interfaz se sirve sin token (no tiene datos); la API exige token.
        page = await phone.get("/")
        assert page.status_code == 200 and "Yarbis movil" in page.text
        assert (await phone.get("/api/conversations")).status_code == 401

        local = {"Authorization": "Bearer local"}
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:1"
        ) as desk:
            status = (await desk.post("/api/remote/token", headers=local)).json()
        parsed = urlparse(status["pairing_url"])
        query = parse_qs(parsed.fragment)
        assert f"{parsed.scheme}://{parsed.netloc}" == remote and status["ui_available"]
        assert not parsed.query  # el token nunca en la query (acabaria en registros)
        device = {"Authorization": f"Bearer {query['token'][0]}", "Origin": remote}
        assert (await phone.get("/api/conversations", headers=device)).status_code == 200

        # Revocar deja fuera al movil sin tocar el token de la app.
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:1"
        ) as desk:
            assert (await desk.delete("/api/remote/token", headers=local)).status_code == 204
            assert (await desk.get("/api/conversations", headers=local)).status_code == 200
        assert (await phone.get("/api/conversations", headers=device)).status_code == 401

    # Con el acceso remoto apagado, ese Host se rechaza (DNS rebinding).
    settings.remote.enabled = False
    await runtime.save_settings(settings)
    closed = create_app(runtime, token="local")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=closed), base_url=remote) as phone:
        assert (await phone.get("/api/health")).status_code == 421


def test_background_lock_is_exclusive(tmp_path: Path):
    first, second = BackgroundLock(tmp_path / "bg.lock"), BackgroundLock(tmp_path / "bg.lock")
    assert first.acquire()
    assert not second.acquire()
    first.release()
    assert second.acquire()
    second.release()


async def test_only_one_runtime_runs_background(make_runtime):
    runtime = await make_runtime()
    assert await runtime.start_background()
    other = await make_runtime()  # mismo home
    assert not await other.start_background()
    assert other.background is False


def test_service_definitions(tmp_path: Path):
    command = serve_command(8765, tmp_path / "datos con espacio")
    assert command[1:6] == ["-m", "yarbis", "serve", "--port", "8765"]
    unit = systemd_unit(command)
    assert "ExecStart=" in unit and '"' + str(tmp_path / "datos con espacio") + '"' in unit
    assert "WantedBy=default.target" in unit
    assert "<key>RunAtLoad</key><true/>" in launchd_plist(command)
    task = schtasks_create(command)
    assert task[task.index("/RL") + 1] == "LIMITED" and "SYSTEM" not in " ".join(task)
    assert task[-1] == subprocess.list2cmdline(command)


@pytest.mark.skipif(sys.platform != "win32", reason="schtasks solo en Windows")
def test_install_service_windows_uses_user_task(tmp_path: Path):
    from yarbis.remote import install_service

    calls: list[list[str]] = []

    def runner(args: list[str]):
        calls.append(args)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    install_service(8765, tmp_path, runner=runner)
    assert calls[0][:2] == ["schtasks", "/Create"] and calls[1][:2] == ["schtasks", "/Run"]


async def test_background_starts_without_keyring(tmp_path: Path):
    from yarbis.runtime import Runtime
    from yarbis.secrets import SecretStoreError

    class BrokenSecrets:
        def get(self, name: str) -> str | None:
            raise SecretStoreError("sin keyring")

        def set(self, name: str, value: str) -> None:
            raise SecretStoreError("sin keyring")

        def delete(self, name: str) -> None:
            raise SecretStoreError("sin keyring")

    runtime = await Runtime.create(tmp_path / "home", secrets=BrokenSecrets())  # type: ignore[arg-type]
    try:
        settings = runtime.settings.model_copy(deep=True)
        settings.telegram.enabled = True
        await runtime.save_settings(settings)
        assert await runtime.start_background()
        assert runtime.telegram is None and runtime.remote_token is None
        runtime.set_remote_token("abc")  # sin keyring: solo en memoria
        assert runtime.remote_token == "abc"
    finally:
        await runtime.close()


# ------------------------------------------------------------------ tailscale

TS_STATUS = {
    "BackendState": "Running",
    "Self": {"DNSName": "pc.tail1.ts.net."},
    "CertDomains": ["pc.tail1.ts.net"],
}


class FakeTailscale:
    """Imita la CLI de tailscale: status, serve status y serve --https=N."""

    def __init__(self, web: dict[str, str] | None = None, status: dict | None = None):
        self.web = dict(web or {})  # "host:puerto" -> proxy
        self.status = status or TS_STATUS
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str]):
        self.calls.append(args)
        rest = args[1:]
        out = ""
        if rest[:1] == ["status"]:
            out = json.dumps(self.status)
        elif rest[:2] == ["serve", "status"]:
            out = json.dumps(
                {
                    "TCP": {key.rsplit(":", 1)[1]: {"HTTPS": True} for key in self.web},
                    "Web": {key: {"Handlers": {"/": {"Proxy": proxy}}} for key, proxy in self.web.items()},
                }
            )
        elif rest[:1] == ["serve"]:
            port = next(a.split("=", 1)[1] for a in rest if a.startswith("--https="))
            key = f"pc.tail1.ts.net:{port}"
            if rest[-1] == "off":
                self.web.pop(key, None)
            else:
                self.web[key] = rest[-1]
        return SimpleNamespace(returncode=0, stdout=out, stderr="")


@pytest.fixture
def tailscale(monkeypatch):
    from yarbis import remote

    monkeypatch.setattr(remote, "_tailscale_exe", lambda: "tailscale")
    return FakeTailscale


def test_tailscale_serve_publishes_only_its_port(tailscale):
    from yarbis.remote import tailscale_hostname, tailscale_serve_ensure, tailscale_serve_remove

    others = {
        "pc.tail1.ts.net:443": "http://127.0.0.1:8765",  # otras apps del usuario
        "pc.tail1.ts.net:8443": "http://127.0.0.1:8766",
    }
    fake = tailscale(others)
    assert tailscale_hostname(runner=fake) == "pc.tail1.ts.net"
    url = tailscale_serve_ensure("pc.tail1.ts.net", 8444, 5000, runner=fake)
    assert url == "https://pc.tail1.ts.net:8444"
    assert fake.web["pc.tail1.ts.net:8444"] == "http://127.0.0.1:5000"
    # Reiniciar con otro puerto local sustituye solo nuestra regla.
    tailscale_serve_ensure("pc.tail1.ts.net", 8444, 5001, previous_ports=[5000], runner=fake)
    assert fake.web["pc.tail1.ts.net:8444"] == "http://127.0.0.1:5001"
    assert tailscale_serve_remove("pc.tail1.ts.net", 8444, [5001], runner=fake)
    assert fake.web == others


def test_tailscale_never_takes_a_port_from_another_app(tailscale):
    from yarbis.remote import TailscaleError, tailscale_serve_ensure, tailscale_serve_remove

    fake = tailscale({"pc.tail1.ts.net:8443": "http://127.0.0.1:8766"})
    with pytest.raises(TailscaleError, match="otra aplicacion"):
        tailscale_serve_ensure("pc.tail1.ts.net", 8443, 5000, runner=fake)
    assert not tailscale_serve_remove("pc.tail1.ts.net", 8443, [5000], runner=fake)
    assert fake.web == {"pc.tail1.ts.net:8443": "http://127.0.0.1:8766"}


def test_tailscale_without_https_explains_what_to_do(tailscale):
    from yarbis.remote import TailscaleError, tailscale_hostname

    fake = tailscale(status={"BackendState": "Running", "Self": {"DNSName": "pc.tail1.ts.net."}})
    with pytest.raises(TailscaleError, match="certificados HTTPS"):
        tailscale_hostname(runner=fake)


async def test_tailscale_mode_serves_https_origin(make_runtime, ui: Path, tailscale, monkeypatch):
    from yarbis import remote

    fake = tailscale()
    monkeypatch.setattr(remote, "_run", fake)
    runtime = await make_runtime()
    runtime.local_port = 5000
    runtime.background = True
    settings = runtime.settings.model_copy(deep=True)
    settings.remote.enabled = True
    settings.remote.mode = "tailscale"
    await runtime.save_settings(settings)
    assert runtime.remote_url == "https://pc.tail1.ts.net:8444"
    app = create_app(runtime, token="local", ui_dir=ui)
    origin = "https://pc.tail1.ts.net:8444"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=origin) as phone:
        local = {"Authorization": "Bearer local"}
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:1"
        ) as desk:
            status = (await desk.post("/api/remote/token", headers=local)).json()
        assert status["active"] and status["pairing_url"].startswith(f"{origin}/#token=")
        token = parse_qs(urlparse(status["pairing_url"]).fragment)["token"][0]
        device = {"Authorization": f"Bearer {token}", "Origin": origin}
        assert (await phone.post("/api/conversations", json={}, headers=device)).status_code == 201

    # Apagarlo retira la regla y ese host deja de valer, sin reiniciar.
    settings.remote.enabled = False
    await runtime.save_settings(settings)
    assert fake.web == {}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=origin) as phone:
        assert (await phone.get("/api/health")).status_code == 421


async def wait_until(condition) -> None:
    async with asyncio.timeout(10):
        while not condition():  # noqa: ASYNC110 - sondeo corto, solo en pruebas
            await asyncio.sleep(0.01)


async def test_tailscale_late_after_boot_is_retried(make_runtime, tailscale, monkeypatch):
    """Tras encender el PC, Tailscale conecta despues que Yarbis: la regla guardada apunta
    al puerto de la sesion anterior y el movil veria una pantalla en blanco (502)."""
    from yarbis import remote
    from yarbis import runtime as runtime_module

    key = "pc.tail1.ts.net:8444"
    fake = tailscale({key: "http://127.0.0.1:5000"}, status={"BackendState": "NoState"})
    monkeypatch.setattr(remote, "_run", fake)
    monkeypatch.setattr(runtime_module, "REMOTE_RETRY_DELAYS", (0.01,))
    runtime = await make_runtime()
    (runtime.home / "remote-ports.json").write_text("[5000]", encoding="utf-8")
    runtime.settings.remote.enabled = True
    runtime.settings.remote.mode = "tailscale"
    runtime.local_port = 5001
    runtime.background = True

    await runtime.apply_remote()
    assert runtime.remote_error and "no esta conectado" in runtime.remote_error
    tries = len(fake.calls)
    await wait_until(lambda: len(fake.calls) > tries + 1)  # sigue probando mientras falle
    assert fake.web[key] == "http://127.0.0.1:5000"

    fake.status = TS_STATUS
    await wait_until(lambda: runtime._remote_retry.done())
    assert fake.web[key] == "http://127.0.0.1:5001"
    assert runtime.remote_url == "https://pc.tail1.ts.net:8444" and runtime.remote_error is None


async def test_tailscale_retry_stops_when_disabled_or_closed(make_runtime, tailscale, monkeypatch):
    from yarbis import remote
    from yarbis import runtime as runtime_module

    fake = tailscale(status={"BackendState": "NoState"})
    monkeypatch.setattr(remote, "_run", fake)
    monkeypatch.setattr(runtime_module, "REMOTE_RETRY_DELAYS", (0.01,))
    runtime = await make_runtime()
    runtime.local_port = 5000
    runtime.background = True
    settings = runtime.settings.model_copy(deep=True)
    settings.remote.enabled = True
    settings.remote.mode = "tailscale"
    await runtime.save_settings(settings)
    first = runtime._remote_retry
    assert first is not None

    settings = settings.model_copy(deep=True)
    settings.remote.enabled = False
    await runtime.save_settings(settings)
    await wait_until(first.done)
    assert runtime.remote_error is None and fake.web == {}

    settings = settings.model_copy(deep=True)
    settings.remote.enabled = True
    await runtime.save_settings(settings)
    second = runtime._remote_retry
    assert second is not None and second is not first
    await runtime.close()
    assert second.cancelled()


def test_old_remote_settings_keep_ip_mode():
    from yarbis.config import RemoteSettings

    assert RemoteSettings.model_validate({"enabled": True, "host": "100.64.1.2"}).mode == "ip"
    assert RemoteSettings.model_validate({}).mode == "tailscale"


async def test_service_endpoints_detect_and_remove(make_runtime, monkeypatch):
    from yarbis import remote

    calls: list[list[str]] = []
    installed = {"yes": True}

    def fake(args: list[str]):
        calls.append(args)
        if "/Delete" in args or "disable" in args or "unload" in args:
            installed["yes"] = False
        ok = installed["yes"] or "/Query" not in args
        return SimpleNamespace(returncode=0 if ok else 1, stdout="", stderr="")

    monkeypatch.setattr(remote, "_run", fake)
    monkeypatch.setattr(remote.uninstall_service, "__kwdefaults__", {"runner": fake})
    monkeypatch.setattr(
        remote, "_paths", lambda: {"systemd": FakePath(installed), "launchd": FakePath(installed)}
    )
    runtime = await make_runtime()
    app = create_app(runtime, token="t")
    auth = {"Authorization": "Bearer t"}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as c:
        assert (await c.get("/api/service", headers=auth)).json() == {"installed": True}
        assert (await c.delete("/api/service", headers=auth)).json() == {"installed": False}


class FakePath:
    def __init__(self, state: dict[str, bool]):
        self.state = state

    def exists(self) -> bool:
        return self.state["yes"]

    def unlink(self, missing_ok: bool = False) -> None:
        self.state["yes"] = False


async def test_pair_installed_app_with_a_code(make_runtime, ui: Path, tailscale, monkeypatch):
    """iPhone: la app de la pantalla de inicio no ve lo que el QR guardo en Safari."""
    from yarbis import remote

    monkeypatch.setattr(remote, "_run", tailscale())
    runtime = await make_runtime()
    runtime.local_port = 5000
    runtime.background = True
    settings = runtime.settings.model_copy(deep=True)
    settings.remote.enabled = True
    settings.remote.mode = "tailscale"
    await runtime.save_settings(settings)
    app = create_app(runtime, token="local", ui_dir=ui)
    origin = "https://pc.tail1.ts.net:8444"
    local = {"Authorization": "Bearer local"}
    async with (
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:1") as desk,
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=origin) as phone,
    ):
        code = (await desk.post("/api/remote/pairing", headers=local)).json()["code"]
        assert len(code) == 6 and code.isdigit()
        assert (await phone.post("/api/remote/pairing", headers={"Origin": origin})).status_code == 401
        wrong = "000000" if code != "000000" else "111111"
        assert (
            await phone.post("/api/remote/pair", json={"code": wrong}, headers={"Origin": origin})
        ).status_code == 403
        paired = await phone.post("/api/remote/pair", json={"code": code}, headers={"Origin": origin})
        assert paired.status_code == 200
        device = {"Authorization": f"Bearer {paired.json()['token']}", "Origin": origin}
        assert (await phone.post("/api/conversations", json={}, headers=device)).status_code == 201
        # Un solo uso.
        again = await phone.post("/api/remote/pair", json={"code": code}, headers={"Origin": origin})
        assert again.status_code == 403


def test_pairing_code_expires_and_locks_after_failures():
    from yarbis.remote_pairing import CODE_SECONDS, MAX_ATTEMPTS, DevicePairing

    now = [0.0]
    pairing = DevicePairing(clock=lambda: now[0])
    code = pairing.new_code()
    now[0] = CODE_SECONDS + 1
    assert not pairing.redeem(code)  # caducado
    now[0] = 0
    code = pairing.new_code()
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(MAX_ATTEMPTS):
        assert not pairing.redeem(wrong)
    assert not pairing.redeem(code)  # anulado tras los fallos
    code = pairing.new_code()
    assert pairing.redeem(f" {code[:3]} {code[3:]} ")  # espacios permitidos


async def test_ui_page_is_always_revalidated(make_runtime, ui: Path):
    # Sin Cache-Control, Safari guardaba index.html y el iPhone seguia en la version vieja.
    (ui / "assets").mkdir()
    (ui / "assets" / "index-abc123.js").write_text("console.log(1)", encoding="utf-8")
    (ui / "sw.js").write_text("// sw", encoding="utf-8")
    runtime = await make_runtime()
    app = create_app(runtime, token="local", ui_dir=ui)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
    ) as client:
        for path in ("/", "/index.html", "/sw.js"):
            assert (await client.get(path)).headers["cache-control"] == "no-cache"
        asset = await client.get("/assets/index-abc123.js")
        assert "immutable" in asset.headers["cache-control"]
