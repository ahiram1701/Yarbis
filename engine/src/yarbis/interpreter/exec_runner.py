# ruff: noqa: PTH109, PTH110, PTH118, PTH120
"""Proceso hijo de `python_exec` (solo stdlib de arranque; no importa yarbis).

Se lanza como `python -I exec_runner.py <site>` y lee UNA linea JSON por stdin:

    {"code": "...", "policy": {...}}

Ejecuta el codigo en la carpeta de trabajo (cwd) con las librerias de datos de
<site>, sin red ni subprocesos (audit hook, ademas del aislamiento del sistema), y
escribe UNA linea JSON por stdout: {"stdout", "stderr", "error", "figures"}.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import traceback

MAX_OUTPUT = 20_000
BLOCKED_EVENTS = {
    "socket.connect",
    "socket.bind",
    "socket.getaddrinfo",
    "subprocess.Popen",
    "os.system",
    "os.exec",
    "os.spawn",
    "os.posix_spawn",
    "os.fork",
    "os.startfile",
    "_winapi.CreateProcess",
}


def _guard(write_root: str, read_roots: list[str]) -> None:
    write_root = os.path.normcase(os.path.realpath(write_root))
    allowed_reads = [os.path.normcase(os.path.realpath(r)) for r in read_roots]

    def under(path: str, roots: list[str]) -> bool:
        return any(path == r or path.startswith(r.rstrip(os.sep) + os.sep) for r in roots)

    def hook(event: str, args: tuple) -> None:  # type: ignore[type-arg]
        if event in BLOCKED_EVENTS:
            raise PermissionError(f"No permitido en el interprete: {event} (sin red ni procesos)")
        if event == "open" and args and isinstance(args[0], (str, bytes)):
            path = os.path.normcase(os.path.realpath(os.fsdecode(args[0])))
            mode = args[1] if len(args) > 1 and isinstance(args[1], str) else "r"
            flags = args[2] if len(args) > 2 and isinstance(args[2], int) else 0
            writing = any(c in mode for c in "wax+") or flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)
            if writing and not under(path, [write_root]):
                raise PermissionError(f"Solo se puede escribir en la carpeta de trabajo: {path}")
            if not writing and not under(path, [write_root, *allowed_reads]):
                raise PermissionError(f"Lectura fuera de lo permitido: {path}")

    sys.addaudithook(hook)


def _cut(text: str) -> str:
    return text if len(text) <= MAX_OUTPUT else text[:MAX_OUTPUT] + f"\n… (recortado, {len(text)} caracteres)"


def main() -> None:
    site = sys.argv[1]
    request = json.loads(sys.stdin.readline())
    sys.path.insert(0, site)
    os.environ["MPLBACKEND"] = "Agg"
    os.environ.setdefault("MPLCONFIGDIR", os.path.join(os.getcwd(), ".mpl"))
    workdir = os.getcwd()
    reads = [
        site,
        sys.prefix,
        sys.base_prefix,
        os.path.dirname(os.__file__),
        *request["policy"].get("read", []),
    ]
    _guard(workdir, reads)
    out, err = io.StringIO(), io.StringIO()
    error = ""
    figures: list[str] = []
    namespace: dict[str, object] = {"__name__": "__main__"}
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            exec(compile(request["code"], "<python_exec>", "exec"), namespace)  # noqa: S102 - es el interprete
        except BaseException:
            error = "".join(traceback.format_exception(*sys.exc_info())[1:])
        # Graficas que el codigo no guardo: se guardan solas.
        plt = sys.modules.get("matplotlib.pyplot")
        if plt is not None:
            for number in plt.get_fignums():  # type: ignore[attr-defined]
                name = f"grafica_{number}.png"
                if not os.path.exists(name):
                    with contextlib.suppress(Exception):
                        plt.figure(number).savefig(name, dpi=120, bbox_inches="tight")  # type: ignore[attr-defined]
                        figures.append(name)
    sys.__stdout__.write(  # type: ignore[union-attr]
        json.dumps(
            {
                "stdout": _cut(out.getvalue()),
                "stderr": _cut(err.getvalue()),
                "error": _cut(error),
                "figures": figures,
            }
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
