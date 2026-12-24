"""Proceso hijo que ejecuta una herramienta forjada (no importa nada de yarbis).

Se lanza como `python -I runner.py <carpeta_de_la_herramienta>` y lee UNA linea
JSON por stdin:

    {"mode": "call" | "test", "args": {...}, "policy": {...}}

y escribe UNA linea JSON por stdout con el resultado. Antes de cargar el codigo
de la herramienta instala un audit hook (PEP 578) que no se puede quitar y que
hace cumplir el manifiesto: red, rutas de lectura/escritura, subprocesos y
ctypes. Es defensa en profundidad: el aislamiento del sistema operativo
(Job Object / bubblewrap) va por fuera.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import traceback
from typing import Any

ALWAYS_BANNED = {"ctypes", "_ctypes", "cffi", "winreg", "_winapi", "msvcrt"}
# `subprocess` los importa por dentro en Windows: se permiten solo con esa capacidad.
SUBPROCESS_INTERNALS = {"msvcrt", "_winapi"}
NETWORK_MODULES = {"socket", "_socket", "ssl", "_ssl"}
SUBPROCESS_EVENTS = {
    "subprocess.Popen",
    "os.system",
    "os.exec",
    "os.spawn",
    "os.posix_spawn",
    "os.fork",
    "os.forkpty",
    "os.startfile",
    "_winapi.CreateProcess",
}
WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC


def _norm(path: object) -> str | None:
    if isinstance(path, int):
        return None  # descriptor ya abierto
    if isinstance(path, bytes):
        path = os.fsdecode(path)
    if not isinstance(path, str):
        return None
    plain = os.path.normcase(path)
    if plain.startswith(("\\\\.\\", "\\\\?\\pipe\\")):
        return plain  # dispositivo o named pipe: realpath se conectaria a el
    return os.path.normcase(os.path.realpath(path))


def _under(path: str, roots: list[str]) -> bool:
    return any(path == root or path.startswith(root.rstrip(os.sep) + os.sep) for root in roots)


def install_guard(policy: dict, tool_dir: str) -> None:
    network = policy.get("network", [])  # lista de hosts permitidos, o ["*"]
    allow_subprocess = bool(policy.get("subprocess", False))
    # Carpeta temporal propia de esta llamada (la crea y la borra sandbox.py). AppContainer
    # redirige TEMP a otra, asi que se fija aqui.
    temp = [policy["temp"]] if policy.get("temp") else []
    for name in ("TEMP", "TMP", "TMPDIR") if temp else ():
        os.environ[name] = temp[0]
    if temp and sys.platform == "win32":
        # mkdtemp usa mkdir(0o700), que en Windows deja la carpeta solo para el usuario: el
        # AppContainer no podria entrar. Sin modo hereda los permisos de la temporal. Fuera
        # de ella se respeta el modo pedido.
        real_mkdir = os.mkdir
        temp_roots = [p for p in (_norm(temp[0]),) if p]

        def mkdir(path: Any, mode: int = 0o777, *, dir_fd: int | None = None) -> None:
            target = _norm(os.fspath(path))
            if target is not None and _under(target, temp_roots):
                mode = 0o777
            real_mkdir(path, mode, dir_fd=dir_fd)

        os.mkdir = mkdir
    write_roots = [_norm(p) for p in [*policy.get("write", []), *temp]]
    read_roots = [
        _norm(p)
        for p in [
            *policy.get("read", []),
            *policy.get("write", []),
            *temp,
            *policy.get("runtime", []),
            tool_dir,
            sys.prefix,
            sys.base_prefix,
        ]
    ]
    write_roots = [p for p in write_roots if p]
    read_roots = [p for p in read_roots if p]
    banned_imports = set(ALWAYS_BANNED)
    if allow_subprocess:
        banned_imports -= SUBPROCESS_INTERNALS
    if not network:
        banned_imports |= NETWORK_MODULES

    def check_target(target: object) -> None:
        path = _norm(target)
        if path is not None and not _under(path, write_roots):
            raise PermissionError(f"Modificacion no permitida: {target}")

    def hook(event: str, args: tuple[Any, ...]) -> None:
        if event == "import":
            top = str(args[0]).split(".")[0]
            if top in banned_imports:
                raise ImportError(f"Importar {top} no esta permitido para esta herramienta")
        elif event == "open":
            target = args[0]
            path = _norm(target)
            if path is None:
                return
            mode = args[1] if len(args) > 1 and isinstance(args[1], str) else "r"
            flags = args[2] if len(args) > 2 and isinstance(args[2], int) else 0
            writing = any(c in mode for c in "wax+") or bool(flags & WRITE_FLAGS)
            if writing and not _under(path, write_roots):
                raise PermissionError(f"Escritura no permitida: {target}")
            if not writing and not _under(path, read_roots):
                raise PermissionError(f"Lectura no permitida: {target}")
        elif event in SUBPROCESS_EVENTS and not allow_subprocess:
            raise PermissionError("Esta herramienta no puede lanzar procesos")
        elif event in ("socket.connect", "socket.getaddrinfo", "socket.bind", "socket.sendto"):
            if not network:
                raise PermissionError("Esta herramienta no tiene acceso a la red")
            if "*" not in network and event in ("socket.getaddrinfo", "socket.connect"):
                host = args[1] if event == "socket.getaddrinfo" else (args[1][0] if args[1] else "")
                if isinstance(host, bytes):
                    host = host.decode()
                if event == "socket.getaddrinfo" and str(host) not in network:
                    raise PermissionError(f"Host no permitido: {host}")
        elif event in ("ctypes.dlopen", "ctypes.dlsym", "ctypes.cdata"):
            raise PermissionError("ctypes no esta permitido")
        elif event in ("os.remove", "os.rename", "os.rmdir", "os.mkdir", "shutil.rmtree", "os.chmod"):
            path = _norm(args[0])
            if path is not None and not _under(path, write_roots):
                raise PermissionError(f"Modificacion no permitida: {args[0]}")
            if event == "os.rename":
                check_target(args[1])
        elif event in ("os.link", "os.symlink"):
            # Un enlace en la carpeta temporal no puede servir para tocar algo de fuera.
            check_target(args[0])
            check_target(args[1])

    sys.addaudithook(hook)


def _load(tool_dir: str, filename: str, module_name: str):  # type: ignore[no-untyped-def]
    import importlib.util

    spec = importlib.util.spec_from_file_location(module_name, os.path.join(tool_dir, filename))  # noqa: PTH118
    if spec is None or spec.loader is None:
        raise ImportError(f"No pude cargar {filename}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _run_tests(tool_dir: str) -> dict:
    results = []
    test_module = _load(tool_dir, "test_tool.py", "test_tool")
    for name in sorted(n for n in dir(test_module) if n.startswith("test_")):
        func = getattr(test_module, name)
        if not callable(func):
            continue
        try:
            func()
            results.append({"name": name, "ok": True})
        except Exception:
            results.append({"name": name, "ok": False, "error": traceback.format_exc(limit=4)})
    if not results:
        return {"ok": False, "error": "test_tool.py no define ninguna funcion test_*", "tests": []}
    return {"ok": all(r["ok"] for r in results), "tests": results}


def main() -> None:
    tool_dir = os.path.realpath(sys.argv[1])
    request = json.loads(sys.stdin.readline())
    out = sys.stdout
    sys.path.insert(0, tool_dir)
    install_guard(request.get("policy", {}), tool_dir)
    logs = io.StringIO()
    try:
        with contextlib.redirect_stdout(logs):
            if request.get("mode") == "test":
                response = _run_tests(tool_dir)
            else:
                module = _load(tool_dir, "tool.py", "tool")
                result = module.run(**request.get("args", {}))
                if not isinstance(result, str):
                    result = json.dumps(result, ensure_ascii=False, default=str)
                response = {"ok": True, "result": result}
    except Exception as exc:
        response = {
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
            "trace": traceback.format_exc(limit=4),
        }
    response["logs"] = logs.getvalue()[-4000:]
    out.write(json.dumps(response, ensure_ascii=False) + "\n")
    out.flush()


if __name__ == "__main__":
    main()
