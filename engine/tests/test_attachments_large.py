"""Adjuntos grandes: subida por bloques, imagenes reducidas y documentos largos por partes."""

from __future__ import annotations

import io

import httpx
from PIL import Image

import yarbis.api.app as api_app
from yarbis.api.app import create_app
from yarbis.attachments import MAX_IMAGE_SIDE, MAX_TEXT_CHARS, prepare_image
from yarbis.core.messages import DocumentBlock, Message
from yarbis.providers.base import ModelRequest, PTextDelta, PToolCall
from yarbis.providers.fake import FakeProvider
from yarbis.providers.openai_format import to_openai_messages

HEADERS = {"Authorization": "Bearer t"}


def png(width: int, height: int) -> bytes:
    out = io.BytesIO()
    Image.new("RGBA", (width, height), (200, 30, 30, 128)).save(out, "PNG")
    return out.getvalue()


async def test_upload_bigger_than_old_limit_streams_to_disk(make_runtime, monkeypatch):
    runtime = await make_runtime()
    app = create_app(runtime, token="t")
    big = b"\x00\x01" * (15 * 1024 * 1024)  # 30 MB: antes se rechazaba (25 MB)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
    ) as http:
        up = await http.post(
            "/api/attachments",
            files={"file": ("datos.bin", big, "application/octet-stream")},
            headers=HEADERS,
        )
        assert up.status_code == 201, up.text
        info = up.json()
        assert info["size"] == len(big) and info["text_chars"] is None
        down = await http.get(f"/api/attachments/{info['id']}/content", headers=HEADERS)
        assert down.content == big

        monkeypatch.setattr(api_app, "MAX_UPLOAD_BYTES", 1024)
        too_big = await http.post(
            "/api/attachments",
            files={"file": ("x.bin", b"a" * 5000, "application/octet-stream")},
            headers=HEADERS,
        )
        assert too_big.status_code == 413
    # Ningun temporal se queda a medias.
    assert list((runtime.blobs.root / ".incoming").iterdir()) == []


def test_prepare_image_shrinks_only_when_needed():
    small = png(40, 30)
    assert prepare_image(small, "image/png") == ("image/png", small)
    media, data = prepare_image(png(4000, 1000), "image/png")
    assert media == "image/jpeg"
    with Image.open(io.BytesIO(data)) as image:
        assert max(image.size) == MAX_IMAGE_SIDE and image.mode == "RGB"


async def test_big_image_is_sent_reduced_but_kept_original(make_runtime):
    runtime = await make_runtime()
    original = png(3000, 2000)
    info = await runtime.ingest(original, "foto.png", None)
    message = await runtime.user_message("mira", [info.id])
    assert message.content[0].media_type == "image/jpeg"  # type: ignore[union-attr]
    assert runtime.blobs.get(info.sha256) == original


async def test_long_document_is_read_and_searched_in_parts(make_runtime):
    def script(request: ModelRequest):
        last = request.messages[-1]
        if last.tool_results:
            result = last.tool_results[0].content
            if "offset~" in result and len(request.messages) < 5:
                offset = int(result.split("offset~")[1].split("]")[0])
                return [
                    PToolCall(
                        id="r",
                        name="attachment_read",
                        input={"attachment_id": doc_id, "offset": offset, "limit": 2000},
                    )
                ]
            return [PTextDelta(text=result)]
        return [
            PToolCall(id="s", name="attachment_search", input={"attachment_id": doc_id, "query": "tesoro"})
        ]

    runtime = await make_runtime(FakeProvider(script))
    body = "\n\n".join(f"Parrafo {i}. " + "relleno " * 100 for i in range(400))
    body += "\n\nAl final esta el tesoro escondido bajo el roble."
    assert len(body) > MAX_TEXT_CHARS
    info = await runtime.ingest(body.encode(), "libro.txt", None)
    doc_id = info.id
    assert info.text_chars == len(body) and await runtime.store.attachment_indexed(info.id)

    message = await runtime.user_message("busca el tesoro", [info.id])
    block = message.content[0]
    assert isinstance(block, DocumentBlock) and block.truncated and "tesoro" not in block.text
    sent = to_openai_messages("", [message])[-1]["content"]
    assert f'id="{info.id}"' in sent and "attachment_read" in sent

    conv = await runtime.store.create_conversation()
    run_id = await runtime.runs.start(conv.id, message)
    await runtime.runs.wait(run_id)
    answer = (await runtime.store.load_messages(conv.id))[-1].text
    assert "libro.txt: caracteres" in answer and "tesoro escondido" in answer


async def test_old_attachments_without_text_cache_still_work(make_runtime):
    runtime = await make_runtime()
    info = await runtime.ingest(b"texto antiguo", "viejo.md", None)
    runtime.blobs.text_path(info.sha256).unlink()
    assert await runtime.attachment_text(info) == "texto antiguo"
    assert runtime.blobs.get_text(info.sha256) == "texto antiguo"  # se vuelve a guardar
    message = await runtime.user_message("hola", [info.id])
    assert isinstance(message, Message)


def test_huge_text_file_is_read_only_up_to_the_cap(tmp_path, monkeypatch):
    import yarbis.attachments as att

    monkeypatch.setattr(att, "MAX_TEXT_READ_BYTES", 1000)
    path = tmp_path / "enorme.txt"
    path.write_bytes(("ñandú " * 1000).encode())  # multibyte: el corte cae a mitad de caracter
    found = att.extract_text(path, "enorme.txt", "text/plain")
    assert found is not None and found.startswith("ñandú") and found.endswith(att.CUT_NOTE)
    assert len(found) < 1000 + len(att.CUT_NOTE) and "Ã" not in found  # no cae a latin-1


def test_big_image_is_shrunk_from_disk(tmp_path):
    path = tmp_path / "foto.jpg"
    Image.new("RGB", (5000, 3000), "navy").save(path, "JPEG")
    media, data = prepare_image(path, "image/jpeg")
    with Image.open(io.BytesIO(data)) as image:
        assert media == "image/jpeg" and max(image.size) <= MAX_IMAGE_SIDE


async def test_unreadable_image_does_not_break_the_message(make_runtime, monkeypatch):
    import yarbis.attachments as att

    runtime = await make_runtime()
    info = await runtime.ingest(png(3000, 2000), "foto.png", None)
    monkeypatch.setattr(att, "MAX_DECODE_PIXELS", 10)
    message = await runtime.user_message("mira", [info.id])
    assert "no enviada" in message.content[0].text  # type: ignore[union-attr]
