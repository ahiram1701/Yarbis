"""F4: adjuntos (extraccion de texto) y proyectos con conocimiento."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import httpx
import pytest

from yarbis.api.app import create_app
from yarbis.attachments import AttachmentError, BlobStore, chunk_text, extract_text
from yarbis.core.messages import DocumentBlock, ImageBlock, Message
from yarbis.providers.base import ModelRequest, PTextDelta, PToolCall
from yarbis.providers.fake import FakeProvider
from yarbis.providers.openai_format import to_openai_messages

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)


def make_pdf(text: str) -> bytes:
    """PDF minimo de una pagina con texto (Helvetica)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        out.write(f"{offset:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


def make_zip(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
S = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'


def make_docx() -> bytes:
    body = f"<w:document {W}><w:body><w:p><w:r><w:t>Hola </w:t></w:r><w:r><w:t>Word</w:t></w:r></w:p>"
    body += "<w:p><w:r><w:t>Segundo parrafo</w:t></w:r></w:p></w:body></w:document>"
    return make_zip({"word/document.xml": body})


def make_xlsx() -> bytes:
    shared = f"<sst {S}><si><t>nombre</t></si><si><t>Ana</t></si></sst>"
    sheet = (
        f'<worksheet {S}><sheetData><row><c t="s"><v>0</v></c><c><v>42</v></c></row>'
        '<row><c t="s"><v>1</v></c><c t="inlineStr"><is><t>texto</t></is></c></row></sheetData></worksheet>'
    )
    return make_zip({"xl/sharedStrings.xml": shared, "xl/worksheets/sheet1.xml": sheet})


def test_extract_text_formats():
    assert "Hola PDF" in (extract_text(make_pdf("Hola PDF"), "a.pdf", "application/pdf") or "")
    assert extract_text(make_docx(), "a.docx", "application/octet-stream") == "Hola Word\nSegundo parrafo"
    xlsx = extract_text(make_xlsx(), "a.xlsx", "application/octet-stream") or ""
    assert "nombre\t42" in xlsx and "Ana\ttexto" in xlsx
    assert extract_text("café".encode(), "n.md", "text/markdown") == "café"
    assert extract_text(b"\x00\x01\x02", "x.bin", "application/octet-stream") is None
    with pytest.raises(AttachmentError):
        extract_text(b"no es un zip", "roto.docx", "application/octet-stream")
    bomb = make_zip({"word/document.xml": '<!DOCTYPE x [<!ENTITY a "a">]><x>&a;</x>'})
    with pytest.raises(AttachmentError):
        extract_text(bomb, "x.docx", "application/octet-stream")


def test_blob_store_dedup_and_chunks(tmp_path: Path):
    blobs = BlobStore(tmp_path)
    assert blobs.put(b"abc") == blobs.put(b"abc")
    assert len(list(tmp_path.rglob("*"))) == 2  # una carpeta y un fichero
    with pytest.raises(AttachmentError):
        blobs.path("../../etc")
    chunks = chunk_text("\n\n".join(f"parrafo {i} " + "x" * 300 for i in range(20)), size=1000, overlap=100)
    assert len(chunks) > 3 and all(len(c) <= 1300 for c in chunks)


async def test_user_message_with_attachments_reaches_provider(make_runtime):
    seen: list[ModelRequest] = []

    def script(request: ModelRequest):
        seen.append(request)
        return [PTextDelta(text="visto")]

    runtime = await make_runtime(FakeProvider(script))
    doc = await runtime.ingest(make_pdf("Informe secreto"), "informe.pdf", "application/pdf")
    img = await runtime.ingest(PNG, "punto.png", None)
    assert doc.text_chars and img.media_type == "image/png" and img.text_chars is None
    message = await runtime.user_message("resume", [doc.id, img.id])
    conv = await runtime.store.create_conversation()
    run_id = await runtime.runs.start(conv.id, message)
    await runtime.runs.wait(run_id)
    sent = seen[0].messages[-1]
    assert isinstance(sent.content[0], DocumentBlock) and "Informe secreto" in sent.content[0].text
    assert isinstance(sent.content[1], ImageBlock) and sent.content[1].name == "punto.png"
    openai = to_openai_messages("", [sent])[-1]["content"]
    assert openai[0]["type"] == "text" and '<documento nombre="informe.pdf">' in openai[0]["text"]
    assert openai[1]["type"] == "image_url"
    # Se guarda en el historial y se recarga igual.
    stored = (await runtime.store.load_messages(conv.id))[0]
    assert stored == message


async def test_project_knowledge_inline_and_search(make_runtime, workspace: Path):
    systems: list[str] = []

    def script(request: ModelRequest):
        systems.append(request.system)
        last = request.messages[-1]
        if last.tool_results:
            return [PTextDelta(text=last.tool_results[0].content)]
        if "project_search" in last.text:
            return [PToolCall(id="s", name="project_search", input={"query": "dragones"})]
        return [PTextDelta(text="ok")]

    runtime = await make_runtime(FakeProvider(script))
    project = await runtime.store.create_project("Novela", instructions="Responde como editor.")
    small = await runtime.ingest(b"El protagonista se llama Rodrigo.", "personajes.md", None)
    await runtime.add_project_file(project.id, small.id)
    conv = await runtime.store.create_conversation(project_id=project.id)
    run_id = await runtime.runs.start(conv.id, Message.user("hola"))
    await runtime.runs.wait(run_id)
    assert "# Proyecto: Novela" in systems[-1] and "Responde como editor." in systems[-1]
    assert "Rodrigo" in systems[-1]  # cabe: va en el prompt

    big_text = "\n\n".join(f"Capitulo {i}. " + "relleno " * 200 for i in range(30))
    big_text += "\n\nCapitulo final: aparecen los dragones de cristal."
    big = await runtime.ingest(big_text.encode(), "novela.txt", None)
    await runtime.add_project_file(project.id, big.id)
    run_id = await runtime.runs.start(conv.id, Message.user("usa project_search"))
    await runtime.runs.wait(run_id)
    assert "project_search" in systems[-1] and "relleno relleno" not in systems[-1]
    answer = (await runtime.store.load_messages(conv.id))[-1].text
    assert "[novela.txt]" in answer and "dragones de cristal" in answer

    await runtime.store.remove_project_file(project.id, big.id)
    assert await runtime.store.search_knowledge(project.id, "dragones") == []


async def test_project_workspace_applies(make_runtime, tmp_path: Path):
    runtime = await make_runtime()
    other = tmp_path / "proyecto-ws"
    project = await runtime.store.create_project("P", workspace=str(other))
    settings, found = await runtime.conversation_context({"project_id": project.id})
    assert found is not None and settings["workspace"] == str(other)
    own, _ = await runtime.conversation_context({"project_id": project.id, "workspace": "propio"})
    assert own["workspace"] == "propio"


async def test_attachments_and_projects_api(make_runtime):
    runtime = await make_runtime(FakeProvider(lambda r: [PTextDelta(text="ok")]))
    app = create_app(runtime, token="t")
    headers = {"Authorization": "Bearer t"}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
    ) as http:
        up = await http.post(
            "/api/attachments", files={"file": ("nota.txt", b"contenido", "text/plain")}, headers=headers
        )
        assert up.status_code == 201
        attachment = up.json()
        assert attachment["text_chars"] == 9
        content = await http.get(f"/api/attachments/{attachment['id']}/content", headers=headers)
        assert (
            content.content == b"contenido" and content.headers["content-type"] == "application/octet-stream"
        )
        bad = await http.post(
            "/api/attachments",
            files={"file": ("x.docx", b"roto", "application/octet-stream")},
            headers=headers,
        )
        assert bad.status_code == 422

        project = (await http.post("/api/projects", json={"name": "Trabajo"}, headers=headers)).json()
        added = await http.post(
            f"/api/projects/{project['id']}/files", json={"attachment_id": attachment["id"]}, headers=headers
        )
        assert [f["name"] for f in added.json()["files"]] == ["nota.txt"]
        patched = await http.patch(
            f"/api/projects/{project['id']}", json={"instructions": "Se breve"}, headers=headers
        )
        assert patched.json()["instructions"] == "Se breve"

        conv = (
            await http.post("/api/conversations", json={"project_id": project["id"]}, headers=headers)
        ).json()
        await http.post("/api/conversations", json={}, headers=headers)
        listed = (await http.get(f"/api/conversations?project_id={project['id']}", headers=headers)).json()
        assert [c["id"] for c in listed] == [conv["id"]]
        sent = await http.post(
            f"/api/conversations/{conv['id']}/messages",
            json={"text": "lee", "attachment_ids": [attachment["id"]]},
            headers=headers,
        )
        assert sent.status_code == 202
        missing = await http.post(
            f"/api/conversations/{conv['id']}/messages",
            json={"text": "x", "attachment_ids": ["nope"]},
            headers=headers,
        )
        assert missing.status_code == 422
        removed = await http.delete(
            f"/api/projects/{project['id']}/files/{attachment['id']}", headers=headers
        )
        assert removed.json()["files"] == []
        assert (await http.delete(f"/api/projects/{project['id']}", headers=headers)).status_code == 204
