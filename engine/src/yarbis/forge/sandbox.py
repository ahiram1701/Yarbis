"""Lanza el runner de una herramienta forjada con el aislamiento disponible.

Capas (de fuera a dentro):
1. Sistema operativo:
   - `yarbis-sandbox` (binario Rust, ADR 0004) si esta disponible: AppContainer +
     Job Object en Windows, Landlock + seccomp en Linux, Seatbelt en macOS. Solo
     ve el interprete, la herramienta y las rutas del manifiesto; sin red ni
     subprocesos salvo que el manifiesto los pida.
   - Si no: bubblewrap en Linux; en Windows un Job Object con limite de memoria,
     de procesos y KILL_ON_JOB_CLOSE; en otros, limites de recursos (rlimit).
2. Proceso: `python -I` (sin site del usuario ni variables PYTHON*), entorno
   minimo, cwd en una carpeta temporal y timeout duro.
3. Audit hook dentro del runner (ver runner.py).

`describe_backend()` dice que capas hay, para mostrarlo en la UI.
"""

from __future__ import annotations

import asyncio
import functools
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

RUNNER = Path(__file__).with_name("runner.py")
DEFAULT_TIMEOUT = 60.0
DEFAULT_MEMORY_MB = 512
SANDBOX_EXE = "yarbis-sandbox.exe" if sys.platform == "win32" else "yarbis-sandbox"
SANDBOX_FAILED = 125  # yarbis-sandbox no pudo aislar y no ejecuto nada


@dataclass
class SandboxPolicy:
    network: list[str] = field(default_factory=list[str])
    read: list[str] = field(default_factory=list[str])
    write: list[str] = field(default_factory=list[str])
    subprocess: bool = False
    timeout: float = DEFAULT_TIMEOUT
    memory_mb: int = DEFAULT_MEMORY_MB

    def for_runner(self) -> dict[str, Any]:
        return {
            "network": self.network,
            "read": self.read,
            "write": self.write,
            "subprocess": self.subprocess,
            # Dentro del AppContainer realpath no resuelve un prefijo que sea un junction (los
            # Python de uv), pero si los archivos que cuelgan de el: se resuelve aqui, fuera.
            "runtime": sorted({os.path.realpath(p) for p in (sys.prefix, sys.base_prefix)}),
        }


class SandboxError(Exception):
    pass


@functools.cache
def _bwrap_works() -> bool:
    """bwrap puede existir y aun asi fallar (p. ej. userns restringidos por AppArmor)."""
    exe = shutil.which("bwrap")
    if not exe:
        return False
    try:
        probe = subprocess.run(  # noqa: S603
            [exe, "--ro-bind", "/", "/", "--unshare-all", "true"],
            capture_output=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return probe.returncode == 0


@dataclass(frozen=True)
class NativeSandbox:
    path: str
    backend: str


def _native_candidates() -> list[Path]:
    explicit = os.environ.get("YARBIS_SANDBOX")
    if explicit:
        return [Path(explicit)]
    # Empaquetado: junto al Python embebido (bundle_engine.py lo copia ahi).
    candidates = [Path(sys.prefix) / SANDBOX_EXE, Path(sys.base_prefix) / SANDBOX_EXE]
    found = shutil.which("yarbis-sandbox")
    if found:
        candidates.append(Path(found))
    return candidates


@functools.cache
def native_sandbox() -> NativeSandbox | None:
    """El binario `yarbis-sandbox`, si existe y el sistema lo soporta (`--probe`)."""
    for candidate in _native_candidates():
        if not candidate.is_file():
            continue
        try:
            probe = subprocess.run(  # noqa: S603
                [str(candidate), "--probe"], capture_output=True, timeout=30, check=False
            )
            info = json.loads(probe.stdout.decode("utf-8", errors="replace") or "{}")
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
            continue
        if probe.returncode == 0 and info.get("available"):
            return NativeSandbox(path=str(candidate), backend=str(info.get("backend", "native")))
    return None


def describe_backend() -> dict[str, Any]:
    native = native_sandbox()
    if native is not None:
        return {"backend": native.backend, "os_isolation": True, "native": True}
    if sys.platform.startswith("linux") and _bwrap_works():
        return {"backend": "bubblewrap", "os_isolation": True}
    if sys.platform == "win32":
        return {"backend": "windows-job", "os_isolation": False}
    return {"backend": "process", "os_isolation": False}


def _minimal_env(home: str) -> dict[str, str]:
    keep = {"SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TZ", "LANG"}
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    env.update({"HOME": home, "USERPROFILE": home, "TEMP": home, "TMP": home, "PYTHONIOENCODING": "utf-8"})
    if sys.platform == "win32":
        env["PATH"] = os.environ.get("SYSTEMROOT", r"C:\Windows") + r"\System32"
    else:
        env["PATH"] = "/usr/bin:/bin"
    return env


def _bwrap_prefix(policy: SandboxPolicy, tool_dir: Path, scratch: Path) -> list[str]:
    cmd = [
        "bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",  # noqa: S108 - /tmp propio dentro del sandbox
        "--bind", str(scratch), str(scratch), "--ro-bind", str(tool_dir), str(tool_dir),
        "--unshare-all", "--die-with-parent", "--new-session",
    ]  # fmt: skip
    if policy.network:
        cmd.append("--share-net")
    for path in policy.write:
        cmd += ["--bind", path, path]
    return cmd


def _native_policy(
    policy: SandboxPolicy, tool_dir: Path, scratch: Path, python: str, runner: Path = RUNNER
) -> dict[str, Any]:
    """Politica para yarbis-sandbox: el interprete, el runner y la herramienta se
    leen; solo `scratch` y las rutas de escritura del manifiesto se escriben."""
    executables = {sys.prefix, sys.base_prefix, str(Path(python).parent)}
    return {
        "network": bool(policy.network),
        "exec": sorted(executables),
        "read": [*policy.read, str(tool_dir), str(runner.parent)],
        "write": [*policy.write, str(scratch)],
        "memory_mb": policy.memory_mb,
        "max_processes": 0 if policy.subprocess else 1,
    }


def _posix_limits(policy: SandboxPolicy):  # type: ignore[no-untyped-def]
    def apply() -> None:  # pragma: no cover - corre en el hijo
        if sys.platform == "win32":
            return
        import resource

        memory = policy.memory_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
        if not policy.subprocess and hasattr(resource, "RLIMIT_NPROC"):
            resource.setrlimit(resource.RLIMIT_NPROC, (64, 64))

    return apply


def _windows_job(pid_handle: int, policy: SandboxPolicy) -> Any:
    """Mete el proceso en un Job Object; devuelve el handle (cerrarlo lo mata)."""
    if sys.platform != "win32":
        raise SandboxError("Job Object solo existe en Windows")
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class IoCounters(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ulonglong) for n in ("r", "w", "o", "rb", "wb", "ob")]

    class BasicLimits(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_longlong),
            ("PerJobUserTimeLimit", ctypes.c_longlong),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", BasicLimits),
            ("IoInfo", IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kill_on_close, active_process, job_memory = 0x2000, 0x8, 0x200
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        raise SandboxError("CreateJobObjectW fallo")
    info = ExtendedLimits()
    info.BasicLimitInformation.LimitFlags = (
        kill_on_close | job_memory | (0 if policy.subprocess else active_process)
    )
    info.BasicLimitInformation.ActiveProcessLimit = 1
    info.JobMemoryLimit = policy.memory_mb * 1024 * 1024
    extended_info_class = 9
    if not kernel32.SetInformationJobObject(
        job, extended_info_class, ctypes.byref(info), ctypes.sizeof(info)
    ):
        kernel32.CloseHandle(job)
        raise SandboxError(f"SetInformationJobObject fallo ({ctypes.get_last_error()})")
    if not kernel32.AssignProcessToJobObject(job, wintypes.HANDLE(pid_handle)):
        kernel32.CloseHandle(job)
        raise SandboxError(f"AssignProcessToJobObject fallo ({ctypes.get_last_error()})")
    return (kernel32, job)


async def run_sandboxed(
    tool_dir: Path,
    request: dict[str, Any],
    policy: SandboxPolicy,
    *,
    python: str | None = None,
    runner: Path = RUNNER,
    cwd: Path | None = None,
) -> dict[str, Any]:
    """Ejecuta el runner y devuelve su respuesta JSON.

    `runner` es el script hijo (el de la forja por defecto) y `cwd`, si se da, la
    carpeta de trabajo que se conserva (si no, una temporal que se borra)."""
    # En Windows el python.exe de un venv es un lanzador que crea OTRO proceso (el limite
    # de un proceso del job lo impediria): se usa el interprete base. El runner solo usa stdlib.
    python = python or str(getattr(sys, "_base_executable", None) or sys.executable)
    with tempfile.TemporaryDirectory(prefix="yarbis-forge-") as tmp:
        scratch = cwd or Path(tmp)
        home = Path(tmp)
        command = [python, "-I", "-X", "utf8", str(runner), str(tool_dir)]
        kwargs: dict[str, Any] = {}
        native = native_sandbox()
        if native is not None:
            native_policy = _native_policy(policy, tool_dir, scratch, python, runner)
            native_policy["write"] = sorted({*native_policy["write"], str(home)})
            policy_json = json.dumps(native_policy)
            command = [native.path, "--policy", policy_json, "--", *command]
        elif describe_backend()["backend"] == "bubblewrap":
            extra = ["--bind", str(home), str(home)] if home != scratch else []
            command = [*_bwrap_prefix(policy, tool_dir, scratch), *extra, *command]
        elif sys.platform != "win32":
            kwargs["preexec_fn"] = _posix_limits(policy)
        if sys.platform == "win32":
            kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
        process = await asyncio.create_subprocess_exec(
            *command,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=scratch,
            env=_minimal_env(str(home)),
            **kwargs,
        )
        job: tuple[Any, Any] | None = None
        try:
            if sys.platform == "win32" and native is None:
                # El runner espera a leer stdin: se mete en el job antes de ejecutar nada.
                job = _windows_job(int(process._transport.get_extra_info("subprocess")._handle), policy)  # type: ignore[attr-defined]
            runner_policy = {**policy.for_runner(), "temp": str(home)}
            payload = json.dumps({**request, "policy": runner_policy}).encode() + b"\n"
            out, err = await asyncio.wait_for(process.communicate(payload), policy.timeout)
        except TimeoutError as exc:
            process.kill()
            await process.wait()
            raise SandboxError(f"La herramienta tardo mas de {policy.timeout:.0f}s") from exc
        finally:
            if job is not None:
                kernel32, handle = job
                kernel32.CloseHandle(handle)
        line = out.decode("utf-8", errors="replace").strip().splitlines()
        if not line and process.returncode == SANDBOX_FAILED and native is not None:
            raise SandboxError(f"No se pudo aislar la herramienta: {err.decode(errors='replace')[-2000:]}")
        if not line:
            raise SandboxError(f"La herramienta no respondio. stderr: {err.decode(errors='replace')[-2000:]}")
        try:
            return json.loads(line[-1])
        except json.JSONDecodeError as exc:
            raise SandboxError(f"Respuesta invalida de la herramienta: {line[-1][:500]}") from exc
