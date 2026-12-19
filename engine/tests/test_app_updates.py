"""Actualizar la app de escritorio desde el movil y avisar de versiones nuevas."""

from __future__ import annotations

import httpx

from yarbis import __version__
from yarbis.api.app import create_app
from yarbis.app_updates import AppUpdates, UpdateReport
from yarbis.channels.telegram import TelegramChannel
from yarbis.storage.store import NotificationInfo

HEADERS = {"Authorization": "Bearer t"}


def client(runtime) -> httpx.AsyncClient:
    app = create_app(runtime, token="t")
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000")


async def test_report_notifies_once_and_install_reaches_desktop(make_runtime):
    runtime = await make_runtime()
    delivered: list[NotificationInfo] = []

    async def sink(info: NotificationInfo, quiet: bool) -> None:
        delivered.append(info)

    runtime.notifier.sinks.append(sink)
    published: list[str] = []
    publish = runtime.events.publish

    def record(type_: str, **data: object) -> None:
        published.append(type_)
        publish(type_, **data)

    runtime.events.publish = record  # type: ignore[method-assign]
    async with client(runtime) as http:
        status = (await http.get("/api/app/update", headers=HEADERS)).json()
        assert status["current"] == __version__
        assert status["available"] is None and not status["desktop_connected"]
        # Sin escritorio conectado no hay quien instale.
        assert (await http.post("/api/app/update/install", headers=HEADERS)).status_code == 409

        report = {"available": "99.0.0", "notes": "Novedades", "state": "idle"}
        for _ in range(3):  # el escritorio informa en cada busqueda: un solo aviso
            status = (await http.post("/api/app/update/status", json=report, headers=HEADERS)).json()
        assert status["available"] == "99.0.0" and status["desktop_connected"]
        assert [n.kind for n in delivered] == ["update"]
        assert "99.0.0" in delivered[0].body
        assert published.count("app.update.changed") == 1

        assert (await http.post("/api/app/update/install", headers=HEADERS)).status_code == 200
        assert "app.update.install" in published
        # Si el escritorio no estaba escuchando, lo ve en la respuesta a su siguiente informe.
        status = (await http.post("/api/app/update/status", json=report, headers=HEADERS)).json()
        assert status["install_requested"]
        # En cuanto empieza a instalar, el pedido se da por recibido.
        installing = {**report, "state": "installing"}
        status = (await http.post("/api/app/update/status", json=installing, headers=HEADERS)).json()
        assert not status["install_requested"]

        # Una «nueva» igual a la instalada ya no se ofrece ni se puede instalar.
        await http.post("/api/app/update/status", json={"available": __version__}, headers=HEADERS)
        assert (await http.get("/api/app/update", headers=HEADERS)).json()["available"] is None
        assert (await http.post("/api/app/update/install", headers=HEADERS)).status_code == 409


async def test_notified_version_survives_restart(make_runtime, tmp_path):
    runtime = await make_runtime()
    path = tmp_path / "updates.json"
    await AppUpdates(runtime, path).report(UpdateReport(available="99.0.0"))
    await AppUpdates(runtime, path).report(UpdateReport(available="99.0.0"))
    kinds = [n.kind for n in await runtime.store.list_notifications()]
    assert kinds == ["update"]


async def test_startup_announces_new_version_but_not_first_install(make_runtime, tmp_path):
    runtime = await make_runtime()
    path = tmp_path / "updates.json"
    await AppUpdates(runtime, path, version="2.16.0").on_start()  # primera vez: sin aviso
    assert await runtime.store.list_notifications() == []
    await AppUpdates(runtime, path, version="2.16.0").on_start()  # reinicio normal
    assert await runtime.store.list_notifications() == []
    await AppUpdates(runtime, path, version="2.17.0").on_start()
    [note] = await runtime.store.list_notifications()
    assert note.kind == "update" and "2.17.0" in note.body


async def test_telegram_does_not_forward_update_notices(make_runtime):
    runtime = await make_runtime()
    channel = TelegramChannel(runtime, "123:abc")
    sent: list[str] = []

    async def send(text: str, **_: object) -> None:
        sent.append(text)

    channel.send = send  # type: ignore[method-assign]
    info = await runtime.store.add_notification("update", "Hay una versión nueva", "La 9.9.9")
    await channel.deliver(info, False)
    assert sent == []


async def test_check_on_demand_reaches_desktop_and_reports_back(make_runtime):
    runtime = await make_runtime()
    published: list[str] = []
    publish = runtime.events.publish

    def record(type_: str, **data: object) -> None:
        published.append(type_)
        publish(type_, **data)

    runtime.events.publish = record  # type: ignore[method-assign]
    async with client(runtime) as http:
        # Sin escritorio no hay quien busque.
        assert (await http.post("/api/app/update/check", headers=HEADERS)).status_code == 409
        await http.post("/api/app/update/status", json={}, headers=HEADERS)
        published.clear()

        status = (await http.post("/api/app/update/check", headers=HEADERS)).json()
        assert status["checking"] and published == ["app.update.check"]
        # El escritorio contesta "nada nuevo" (igual que antes): aun asi el movil se entera.
        status = (await http.post("/api/app/update/status", json={}, headers=HEADERS)).json()
        assert not status["checking"] and published[-1] == "app.update.changed"
