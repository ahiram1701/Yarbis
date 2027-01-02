"""Galeria de artefactos, enlace publico, exportar a Office, datos e IA de las apps."""

from __future__ import annotations

import io
import zipfile

import httpx
from docx import Document
from openpyxl import load_workbook

from yarbis.api.app import create_app
from yarbis.export import export_formats, markdown_tables, markdown_to_docx
from yarbis.providers.base import ModelRequest, PTextDelta
from yarbis.providers.fake import FakeProvider

H = {"Authorization": "Bearer t"}
MD = """# Informe

Texto con **negrita** y `codigo`.

- uno
- dos

| producto | ventas |
|---|---:|
| manzanas | 12 |
| peras | 3,5 |
"""


def client(runtime) -> httpx.AsyncClient:  # type: ignore[no-untyped-def]
    app = create_app(runtime, token="t")
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000")


async def test_gallery_pin_rename_delete(make_runtime):
    runtime = await make_runtime()
    one = await runtime.store.create_conversation(title="Ventas")
    two = await runtime.store.create_conversation(title="Juego")
    a = await runtime.store.save_artifact(
        conversation_id=one.id, content=MD, title="Informe", kind="markdown"
    )
    b = await runtime.store.save_artifact(
        conversation_id=two.id, content="<p>x</p>", title="Snake", kind="html"
    )
    async with client(runtime) as http:
        listed = (await http.get("/api/artifacts", headers=H)).json()
        assert [x["id"] for x in listed] == [b.id, a.id]  # el mas reciente primero
        assert listed[1]["conversation_title"] == "Ventas"

        pinned = await http.patch(
            f"/api/artifacts/{a.id}", json={"pinned": True, "title": "Informe Q4"}, headers=H
        )
        assert pinned.json()["pinned"] is True and pinned.json()["title"] == "Informe Q4"
        listed = (await http.get("/api/artifacts", headers=H)).json()
        assert listed[0]["id"] == a.id  # fijado arriba
        assert [x["id"] for x in (await http.get("/api/artifacts?q=jueg", headers=H)).json()] == [b.id]

        assert (await http.delete(f"/api/artifacts/{b.id}", headers=H)).status_code == 204
        assert (await http.get(f"/api/artifacts/{b.id}", headers=H)).status_code == 404


async def test_share_link_is_public_and_revocable(make_runtime):
    runtime = await make_runtime()
    conv = await runtime.store.create_conversation()
    art = await runtime.store.save_artifact(
        conversation_id=conv.id, content="<p>hola</p>", title="P", kind="html"
    )
    runtime.remote_url = "https://pc.tailnet.ts.net:8443"
    async with client(runtime) as http:
        shared = (await http.post(f"/api/artifacts/{art.id}/share", headers=H)).json()
        token = shared["token"]
        assert shared["url"] == f"https://pc.tailnet.ts.net:8443/?share={token}"
        again = (await http.post(f"/api/artifacts/{art.id}/share", headers=H)).json()
        assert again["token"] == token  # mismo enlace
        public = await http.get(f"/share/{token}.json")  # sin token de la API
        assert public.status_code == 200 and public.json()["content"] == "<p>hola</p>"
        assert public.json()["conversation_id"] == ""
        assert (await http.get(f"/api/artifacts/{art.id}", headers=H)).json()["shared"] is True

        assert (await http.delete(f"/api/artifacts/{art.id}/share", headers=H)).status_code == 204
        assert (await http.get(f"/share/{token}.json")).status_code == 404
        assert (await http.get(f"/api/artifacts/{art.id}/share", headers=H)).json() == {
            "shared": False,
            "token": None,
            "url": None,
        }


def test_markdown_to_docx_and_tables():
    tables = markdown_tables(MD)
    assert tables == [[["producto", "ventas"], ["manzanas", "12"], ["peras", "3,5"]]]
    document = Document(io.BytesIO(markdown_to_docx(MD, "Informe")))
    texts = [p.text for p in document.paragraphs]
    assert "Informe" in texts and "Texto con negrita y codigo." in texts and "uno" in texts
    assert document.tables[0].cell(1, 0).text == "manzanas"
    assert export_formats("markdown", MD) == ["docx", "xlsx"]
    assert export_formats("code:csv", "a,b") == ["xlsx"]
    assert export_formats("html", "<p>") == []


async def test_export_endpoint(make_runtime):
    runtime = await make_runtime()
    conv = await runtime.store.create_conversation()
    md = await runtime.store.save_artifact(
        conversation_id=conv.id, content=MD, title="Ventas 2026", kind="markdown"
    )
    csv = await runtime.store.save_artifact(
        conversation_id=conv.id, content="a,b\n1,2", title="Datos", kind="code:csv"
    )
    async with client(runtime) as http:
        docx = await http.get(f"/api/artifacts/{md.id}/export?format=docx", headers=H)
        assert docx.status_code == 200 and zipfile.is_zipfile(io.BytesIO(docx.content))
        assert "Ventas%202026.docx" in docx.headers["content-disposition"]
        xlsx = await http.get(f"/api/artifacts/{csv.id}/export?format=xlsx", headers=H)
        sheet = load_workbook(io.BytesIO(xlsx.content)).active
        assert sheet is not None and [c.value for c in sheet[2]] == [1, 2]  # numeros, no texto
        html = await runtime.store.save_artifact(
            conversation_id=conv.id, content="<p>", title="H", kind="html"
        )
        bad = await http.get(f"/api/artifacts/{html.id}/export?format=xlsx", headers=H)
        assert bad.status_code == 422


async def test_app_data_and_ai(make_runtime, monkeypatch):
    import yarbis.storage.store as store_module

    seen: list[ModelRequest] = []

    def script(request: ModelRequest):
        seen.append(request)
        return [PTextDelta(text="respuesta de la IA")]

    runtime = await make_runtime(FakeProvider(script))
    conv = await runtime.store.create_conversation()
    art = await runtime.store.save_artifact(conversation_id=conv.id, content="x", title="App", kind="react")
    base = f"/api/artifacts/{art.id}"
    async with client(runtime) as http:
        assert (await http.get(f"{base}/data/tareas", headers=H)).json() == {"value": None}
        put = await http.put(
            f"{base}/data/tareas", json={"value": [{"t": "comprar", "hecha": False}]}, headers=H
        )
        assert put.status_code == 204
        assert (await http.get(f"{base}/data/tareas", headers=H)).json()["value"][0]["t"] == "comprar"
        assert (await http.get(f"{base}/data", headers=H)).json() == ["tareas"]

        monkeypatch.setattr(store_module, "MAX_ARTIFACT_DATA_BYTES", 100)
        big = await http.put(f"{base}/data/otro", json={"value": "x" * 200}, headers=H)
        assert big.status_code == 413
        assert (await http.delete(f"{base}/data/tareas", headers=H)).status_code == 204

        denied = await http.post(f"{base}/ask", json={"prompt": "hola"}, headers=H)
        assert denied.status_code == 403  # primero hay que dar permiso
        await http.patch(base, json={"ai_allowed": True}, headers=H)
        answer = await http.post(f"{base}/ask", json={"prompt": "resume", "system": "breve"}, headers=H)
        assert answer.json() == {"text": "respuesta de la IA"}
        assert seen[-1].system == "breve" and seen[-1].tools == []


async def test_full_mode_lets_apps_use_ai_only_while_it_lasts(make_runtime):
    runtime = await make_runtime(FakeProvider(lambda _: [PTextDelta(text="hola")]))
    conv = await runtime.store.create_conversation(mode="full")
    art = await runtime.store.save_artifact(conversation_id=conv.id, content="x", title="App", kind="react")
    base = f"/api/artifacts/{art.id}"
    async with client(runtime) as http:
        assert (await http.get(base, headers=H)).json()["ai_allowed"] is True
        assert (await http.post(f"{base}/ask", json={"prompt": "x"}, headers=H)).status_code == 200
        token = (await http.post(f"{base}/share", headers=H)).json()["token"]
        shared = await http.get(f"/share/{token}.json", headers=H)
        assert shared.status_code == 200 and shared.json()["ai_allowed"] is False
        await http.patch(f"/api/conversations/{conv.id}", json={"mode": "ask"}, headers=H)
        assert (await http.post(f"{base}/ask", json={"prompt": "x"}, headers=H)).status_code == 403
