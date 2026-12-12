"""F8: acceso movil, cerrojo del modo proactivo y servicio de usuario."""

from __future__ import annotations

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
        query = parse_qs(urlparse(status["pairing_url"]).query)
        assert query["engine"] == [remote] and status["ui_available"]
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
