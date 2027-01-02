"""Proveedor guionizado para tests y e2e (`yarbis serve --fake-provider`)."""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator, Callable, Sequence

from yarbis.core.messages import DocumentBlock, ImageBlock
from yarbis.providers.base import ModelRequest, ProviderEvent, PStop, PTextDelta, PToolCall

Turn = Sequence[ProviderEvent]
Script = Sequence[Turn] | Callable[[ModelRequest], Turn]


class FakeProvider:
    """Devuelve un turno del guion por cada llamada; registra las peticiones."""

    def __init__(self, script: Script | None = None, *, delay: float = 0.0) -> None:
        self.name = "fake"
        self._script = script
        self._delay = delay
        self.requests: list[ModelRequest] = []

    async def stream(self, request: ModelRequest) -> AsyncIterator[ProviderEvent]:
        self.requests.append(request)
        turn = self._next_turn(request)
        has_stop = False
        for event in turn:
            if self._delay:
                await asyncio.sleep(self._delay)
            has_stop = has_stop or isinstance(event, PStop)
            yield event
        if not has_stop:
            calls = any(isinstance(e, PToolCall) for e in turn)
            yield PStop(reason="tool_use" if calls else "end_turn")

    def _next_turn(self, request: ModelRequest) -> Turn:
        if callable(self._script):
            return self._script(request)
        index = len(self.requests) - 1
        if self._script is None:
            return [PTextDelta(text=f"eco: {request.messages[-1].text}")]
        if index < len(self._script):
            return self._script[index]
        return [PTextDelta(text="(fin del guion)")]


DEMO_ARTIFACTS = {
    "html": {
        "kind": "html",
        "title": "Saludo",
        "content": "<!DOCTYPE html><html><body><h1 id='t'>Hola desde un artefacto</h1></body></html>",
    },
    "react": {
        "kind": "react",
        "title": "Contador",
        "content": (
            'import { useState } from "react";\n\n'
            "export default function Contador() {\n"
            "  const [n, setN] = useState(0);\n"
            "  return <button onClick={() => setN(n + 1)}>Pulsado {n} veces</button>;\n"
            "}\n"
        ),
    },
    "markdown": {"kind": "markdown", "title": "Notas", "content": "# Notas\n\n- uno\n- dos\n"},
    "informe": {
        "kind": "markdown",
        "title": "Ventas",
        "content": "# Ventas\n\n| mes | total |\n|---|---:|\n| enero | 120 |\n| febrero | 95 |\n",
    },
    "app": {
        "kind": "react",
        "title": "Visitas",
        "content": (
            'import { useEffect, useState } from "react";\n'
            'import { BarChart, Bar, XAxis } from "recharts";\n\n'
            "export default function Visitas() {\n"
            "  const [n, setN] = useState(null);\n"
            "  useEffect(() => {\n"
            '    yarbis.storage.get("visitas").then((v) => {\n'
            "      const next = (v || 0) + 1;\n"
            "      setN(next);\n"
            '      return yarbis.storage.set("visitas", next);\n'
            "    });\n"
            "  }, []);\n"
            '  const data = [{ d: "lun", v: 3 }, { d: "mar", v: 5 }];\n'
            "  return (\n"
            "    <div>\n"
            '      <p id="visitas">Visitas: {n ?? "..."}</p>\n'
            "      <BarChart width={300} height={150} data={data}>\n"
            '        <XAxis dataKey="d" /><Bar dataKey="v" fill="#0aa" />\n'
            "      </BarChart>\n"
            "    </div>\n"
            "  );\n"
            "}\n"
        ),
    },
}

DEMO_IDS = ("demo-agent", "demo-forge", "demo-shout", "demo-artifact", "demo-followup", "demo-automation")

DEMO_PYTHON = """import struct, zlib
open("cuadrados.csv", "w").write("n,cuadrado\\n" + "".join(f"{i},{i * i}\\n" for i in range(1, 6)))
w = h = 64
rows = b"".join(b"\\x00" + bytes(v for x in range(w) for v in (x * 4, y * 4, 200)) for y in range(h))
def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
png = b"\\x89PNG\\r\\n\\x1a\\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
png += chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")
open("degradado.png", "wb").write(png)
print("Listo: 5 filas y una imagen")
"""

DEMO_FORGE = {
    "name": "shout",
    "description": "Pasa un texto a mayusculas",
    "parameters": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
    "code": "def run(text: str) -> str:\n    return text.upper()\n",
    "tests": "from tool import run\n\n\ndef test_upper():\n    assert run(text='ab') == 'AB'\n",
}


def demo_script(request: ModelRequest) -> Turn:
    """Guion de `yarbis serve --fake-provider` (e2e y demos sin modelo real).

    - "escribe <texto>": pide `write_file` de nota.txt (dispara un permiso en modo ask).
    - "python demo": ejecuta `python_exec` (solo biblioteca estandar) y crea un CSV y un PNG.
    - "busca <consulta>": usa `web_search` y responde citando [n].
    - "delega <tarea>": lanza un subagente explorer que responde con la tarea.
    - "artefacto html|react|markdown": crea un artefacto de ejemplo.
    - "forja": propone la herramienta `shout`; "grita <texto>": la usa (si esta aprobada).
    - "recuerdame <cosa>": crea un seguimiento para manana.
    - "automatiza <cosa>": propone una automatizacion con webhook.
    - "abre <programa>": `computer_open` (dispara el permiso para controlar el equipo).
    - un seguimiento que vence: pregunta por el (o, si es una revision, "sin novedades").
    - "tarea larga": mira la carpeta y escribe despacio (para escribirle mientras trabaja).
    - tras un resultado de herramienta: "Hecho." / "No pude: ...".
    - cualquier otra cosa: eco en varios deltas, con algo de markdown.
    """
    last = request.messages[-1]
    if "subagente" in request.system:  # dentro de un subagente
        return [PTextDelta(text=f"Subagente informa: {request.messages[0].text}")]
    if last.tool_results and last.tool_results[0].tool_use_id == "demo-search":
        found = re.findall(r"^\[(\d+)\] (.+)$", str(last.tool_results[0].content), re.M)
        if not found:
            return [PTextDelta(text=f"No pude: {last.tool_results[0].content}")]
        cites = " ".join(f"{title} [{n}]." for n, title in found[:2])
        return [PTextDelta(text=f"Esto encontré: {cites}")]
    if last.tool_results and last.tool_results[0].tool_use_id.startswith(DEMO_IDS):
        return [PTextDelta(text=f"Resultado: {last.tool_results[0].content}")]
    if last.tool_results and last.tool_results[0].tool_use_id == "demo-long":
        return [PTextDelta(text=f"Paso {i}. ") for i in range(1, 121)]
    if last.tool_results:
        result = last.tool_results[0]
        text = f"No pude: {result.content}" if result.is_error else "Hecho. He escrito **nota.txt**."
        return [PTextDelta(text=text)]
    text = last.text.strip()
    received = [f"{b.name} ({len(b.text)} caracteres)" for b in last.content if isinstance(b, DocumentBlock)]
    received += [f"imagen {b.name}" for b in last.content if isinstance(b, ImageBlock)]
    if received:
        return [PTextDelta(text="Recibido: " + ", ".join(received))]
    if text.lower() == "proyecto?":
        match = re.search(r"# Proyecto: (.+)", request.system)
        return [PTextDelta(text=f"Proyecto activo: {match.group(1) if match else 'ninguno'}")]
    if text.lower() == "tarea larga":
        return [PToolCall(id="demo-long", name="list_dir", input={})]
    if text.lower() == "python demo":
        return [PToolCall(id="demo-python", name="python_exec", input={"code": DEMO_PYTHON})]
    if text.lower().startswith("busca "):
        return [PToolCall(id="demo-search", name="web_search", input={"query": text[6:], "count": 3})]
    if text.lower().startswith("delega "):
        args = {"task": text[7:], "agent_type": "explorer"}
        return [PToolCall(id="demo-agent", name="spawn_agent", input=args)]
    if text.lower().startswith("artefacto ") and text[10:].strip() in DEMO_ARTIFACTS:
        args = {"command": "create", **DEMO_ARTIFACTS[text[10:].strip()]}
        return [PToolCall(id=f"demo-artifact-{len(request.messages)}", name="artifact", input=args)]
    if text.startswith("[Seguimiento #"):
        head, _, rest = text.partition("] ")
        if "· revisar" in head:
            return [PTextDelta(text="[[SIN NOVEDADES]]")]
        return [PTextDelta(text=f"¿Como te fue con {rest.split(chr(10))[0]}?")]
    if text.lower().startswith(("recuerdame ", "recuérdame ")):
        args = {"instruction": text.split(" ", 1)[1], "when": "+1d"}
        return [PToolCall(id="demo-followup", name="followup_create", input=args)]
    if text.lower().startswith("automatiza "):
        args = {"name": text[11:], "trigger": "hook", "instructions": f"Cuentame las {text[11:]}"}
        return [PToolCall(id="demo-automation", name="automation_propose", input=args)]
    if text.lower().startswith("abre "):
        return [PToolCall(id="demo-open", name="computer_open", input={"target": text[5:]})]
    if text.lower() == "forja":
        return [PToolCall(id="demo-forge", name="forge_propose_tool", input=DEMO_FORGE)]
    if text.lower().startswith("grita "):
        return [PToolCall(id="demo-shout", name="forged_shout", input={"text": text[6:]})]
    if text.lower().startswith("escribe "):
        return [
            PToolCall(id="demo-write", name="write_file", input={"path": "nota.txt", "content": text[8:]})
        ]
    words = f"**eco:** {text}".split(" ")
    return [PTextDelta(text=word + (" " if i < len(words) - 1 else "")) for i, word in enumerate(words)]
