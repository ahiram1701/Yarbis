"""python_exec: ejecuta aislado, ve los adjuntos y devuelve los ficheros que crea."""

from __future__ import annotations

from yarbis.core.messages import Message
from yarbis.permissions import Mode
from yarbis.providers.base import PTextDelta, PToolCall
from yarbis.providers.fake import FakeProvider

CODE = """
import csv
rows = list(csv.reader(open("datos.csv", encoding="utf-8")))
total = sum(int(r[1]) for r in rows[1:])
print("total", total)
open("resumen.txt", "w", encoding="utf-8").write(f"Total: {total}")
"""


async def test_python_exec_reads_attachments_and_returns_files(make_runtime):
    runtime = await make_runtime(
        FakeProvider(
            lambda request: (
                [PToolCall(id="py", name="python_exec", input={"code": CODE})]
                if request.messages[-1].role == "user" and not request.messages[-1].tool_results
                else [PTextDelta(text="listo")]
            )
        ),
        mode=Mode.AUTO,
    )
    # Sin descargar librerias: el codigo de la prueba solo usa la biblioteca estandar.
    runtime.interpreter.site.mkdir(parents=True)
    (runtime.interpreter.site / ".ready").write_text("ok")
    conv = await runtime.store.create_conversation()
    csv_file = await runtime.ingest(b"mes,ventas\nene,10\nfeb,32\n", "datos.csv", "text/csv")
    message = await runtime.user_message("suma las ventas", [csv_file.id])

    await runtime.runs.wait(await runtime.runs.start(conv.id, message))

    results = [b for m in await runtime.store.load_messages(conv.id) for b in m.tool_results]
    output = str(results[0].content)
    assert not results[0].is_error, output
    assert "total 42" in output
    line = next(x for x in output.splitlines() if x.startswith("[fichero]"))
    _, attachment_id, media, name = line.split(" ", 3)
    assert (media, name) == ("text/plain", "resumen.txt")
    info = await runtime.store.get_attachment(attachment_id)
    assert info is not None and runtime.blobs.path(info.sha256).read_text(encoding="utf-8") == "Total: 42"


async def test_python_exec_has_no_network(make_runtime):
    runtime = await make_runtime(FakeProvider([[PTextDelta(text="-")]]))
    runtime.interpreter.site.mkdir(parents=True)
    (runtime.interpreter.site / ".ready").write_text("ok")
    workdir = runtime.interpreter.workdir("x")
    result = await runtime.interpreter.run(
        "import socket\nsocket.create_connection(('example.com', 80))", workdir
    )
    assert "sin red" in result.error
    result = await runtime.interpreter.run("print(sum(range(10)))", workdir)
    assert result.stdout.strip() == "45" and not result.new_files


def test_message_keeps_image_attachment_id():
    from yarbis.core.messages import ImageBlock

    block = ImageBlock(media_type="image/png", data="", name="a.png", attachment_id="abc")
    assert Message.user("x").role == "user" and block.attachment_id == "abc"
