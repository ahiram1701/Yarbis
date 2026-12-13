"""Acceso remoto (movil), cerrojo del modo proactivo y servicio de usuario."""

from __future__ import annotations

import contextlib
import ipaddress
import json
import os
import shutil
import socket
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import IO, Any

REMOTE_TOKEN_SECRET = "remote-device-token"  # noqa: S105 - nombre de la entrada en keyring
SERVICE_NAME = "Yarbis"
UNIT_NAME = "yarbis.service"
PLIST_LABEL = "com.yarbis.engine"


# ------------------------------------------------------------------ red


def local_addresses() -> list[str]:
    """IPv4 propias (no loopback) para escuchar: Tailscale (100.64/10) primero."""
    found: set[str] = set()
    with contextlib.suppress(OSError):
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.add(str(info[4][0]))
    with contextlib.suppress(OSError), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("192.0.2.1", 9))  # no envia nada: solo elige la interfaz de salida
        found.add(probe.getsockname()[0])
    tailscale = ipaddress.ip_network("100.64.0.0/10")
    addresses = [a for a in found if not ipaddress.ip_address(a).is_loopback]
    return sorted(addresses, key=lambda a: (ipaddress.ip_address(a) not in tailscale, a))


def is_local_address(host: str) -> bool:
    return host in local_addresses()


# ------------------------------------------------------------- cerrojo


class BackgroundLock:
    """Solo un proceso (app o servicio) ejecuta el planificador y Telegram."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._file: IO[str] | None = None

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = self.path.open("a+")
        try:
            if sys.platform == "win32":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return False
        handle.seek(0)
        handle.truncate()
        handle.write(str(os.getpid()))
        handle.flush()
        self._file = handle
        return True

    def release(self) -> None:
        if self._file is None:
            return
        with contextlib.suppress(OSError):
            if sys.platform == "win32":
                import msvcrt

                self._file.seek(0)
                msvcrt.locking(self._file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._file.fileno(), fcntl.LOCK_UN)
        self._file.close()
        self._file = None


# ---------------------------------------------------- servicio de usuario


def serve_command(port: int, home: Path | None = None) -> list[str]:
    python = Path(sys.executable)
    if sys.platform == "win32":
        windowless = python.with_name("pythonw.exe")
        python = windowless if windowless.exists() else python
    command = [str(python), "-m", "yarbis", "serve", "--port", str(port)]
    if home is not None:
        command += ["--home", str(home)]
    return command


def systemd_unit(command: list[str]) -> str:
    quoted = " ".join(f'"{part}"' if " " in part else part for part in command)
    return (
        "[Unit]\nDescription=Yarbis (motor del asistente)\nAfter=network-online.target\n\n"
        f"[Service]\nExecStart={quoted}\nRestart=on-failure\nRestartSec=10\n\n"
        "[Install]\nWantedBy=default.target\n"
    )


def launchd_plist(command: list[str]) -> str:
    args = "".join(f"\n    <string>{part}</string>" for part in command)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0">\n<dict>\n'
        f"  <key>Label</key><string>{PLIST_LABEL}</string>\n"
        f"  <key>ProgramArguments</key>\n  <array>{args}\n  </array>\n"
        "  <key>RunAtLoad</key><true/>\n  <key>KeepAlive</key><true/>\n"
        "</dict>\n</plist>\n"
    )


def schtasks_create(command: list[str]) -> list[str]:
    # Tarea del usuario al iniciar sesion, con privilegios limitados (nunca SYSTEM).
    action = subprocess.list2cmdline(command)
    return [
        "schtasks",
        "/Create",
        "/F",
        "/TN",
        SERVICE_NAME,
        "/SC",
        "ONLOGON",
        "/RL",
        "LIMITED",
        "/TR",
        action,
    ]


def _paths() -> dict[str, Path]:
    home = Path.home()
    return {
        "systemd": home / ".config" / "systemd" / "user" / UNIT_NAME,
        "launchd": home / "Library" / "LaunchAgents" / f"{PLIST_LABEL}.plist",
    }


def _run(args: list[str]) -> subprocess.CompletedProcess[str]:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # sin consola que parpadee en Windows
    return subprocess.run(  # noqa: S603
        args, capture_output=True, text=True, check=False, timeout=30, creationflags=flags
    )


def install_service(port: int, home: Path | None = None, *, runner: Any = _run) -> str:
    command = serve_command(port, home)
    if sys.platform == "win32":
        result = runner(schtasks_create(command))
        if result.returncode != 0:
            raise RuntimeError(result.stderr or result.stdout)
        runner(["schtasks", "/Run", "/TN", SERVICE_NAME])
        return f"Tarea programada «{SERVICE_NAME}» creada: arranca al iniciar sesion."
    if sys.platform == "darwin":
        path = _paths()["launchd"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(launchd_plist(command), encoding="utf-8")
        runner(["launchctl", "load", "-w", str(path)])
        return f"LaunchAgent instalado en {path}."
    path = _paths()["systemd"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(systemd_unit(command), encoding="utf-8")
    runner(["systemctl", "--user", "daemon-reload"])
    result = runner(["systemctl", "--user", "enable", "--now", UNIT_NAME])
    if result.returncode != 0:
        raise RuntimeError(result.stderr or result.stdout)
    return f"Servicio de usuario {UNIT_NAME} activado (systemctl --user)."


def uninstall_service(*, runner: Any = _run) -> str:
    if sys.platform == "win32":
        runner(["schtasks", "/End", "/TN", SERVICE_NAME])
        runner(["schtasks", "/Delete", "/F", "/TN", SERVICE_NAME])
        return "Tarea programada eliminada."
    if sys.platform == "darwin":
        path = _paths()["launchd"]
        runner(["launchctl", "unload", "-w", str(path)])
        path.unlink(missing_ok=True)
        return "LaunchAgent eliminado."
    runner(["systemctl", "--user", "disable", "--now", UNIT_NAME])
    _paths()["systemd"].unlink(missing_ok=True)
    runner(["systemctl", "--user", "daemon-reload"])
    return "Servicio de usuario eliminado."


def service_installed(*, runner: Any = None) -> bool:
    """Hay un servicio de usuario de Yarbis (instalado con `yarbis service install`)."""
    run = runner or _run
    if sys.platform == "win32":
        return run(["schtasks", "/Query", "/TN", SERVICE_NAME]).returncode == 0
    if sys.platform == "darwin":
        return _paths()["launchd"].exists()
    return _paths()["systemd"].exists()


def service_status(*, runner: Any = _run) -> str:
    if sys.platform == "win32":
        result = runner(["schtasks", "/Query", "/TN", SERVICE_NAME, "/FO", "LIST"])
    elif sys.platform == "darwin":
        result = runner(["launchctl", "list", PLIST_LABEL])
    else:
        result = runner(["systemctl", "--user", "status", UNIT_NAME, "--no-pager"])
    return (result.stdout or result.stderr).strip() or "No instalado."


# ------------------------------------------------------------- tailscale


class TailscaleError(RuntimeError):
    """Mensaje para mostrar tal cual en la UI (que hacer para arreglarlo)."""


def _tailscale_exe() -> str | None:
    found = shutil.which("tailscale")
    if found:
        return found
    if sys.platform == "win32":
        default = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Tailscale" / "tailscale.exe"
        return str(default) if default.exists() else None
    if sys.platform == "darwin":
        app = Path("/Applications/Tailscale.app/Contents/MacOS/Tailscale")
        return str(app) if app.exists() else None
    return None


def _tailscale_json(args: list[str], runner: Any) -> dict[str, Any]:
    exe = _tailscale_exe()
    if exe is None:
        raise TailscaleError("Tailscale no esta instalado en este equipo.")
    result = (runner or _run)([exe, *args, "--json"])
    if result.returncode != 0:
        raise TailscaleError((result.stderr or result.stdout or "tailscale fallo").strip())
    try:
        data = json.loads(result.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise TailscaleError(f"Respuesta de tailscale ilegible: {exc}") from exc
    return data if isinstance(data, dict) else {}


def tailscale_hostname(*, runner: Any = None) -> str:
    """Nombre MagicDNS de este equipo (p. ej. pc.tailnet.ts.net) con certificado HTTPS."""
    status = _tailscale_json(["status"], runner)
    if status.get("BackendState") not in (None, "Running"):
        raise TailscaleError("Tailscale no esta conectado: abrelo e inicia sesion.")
    domains = [d for d in status.get("CertDomains") or [] if isinstance(d, str)]
    if not domains:
        raise TailscaleError(
            "Activa MagicDNS y los certificados HTTPS de tu tailnet "
            "(https://login.tailscale.com/admin/dns) y vuelve a intentarlo."
        )
    dns = str((status.get("Self") or {}).get("DNSName") or "").rstrip(".")
    return dns if dns in domains else domains[0]


def _serve_target(config: dict[str, Any], host: str, https_port: int) -> str | None:
    handlers = ((config.get("Web") or {}).get(f"{host}:{https_port}") or {}).get("Handlers") or {}
    root = handlers.get("/") or {}
    proxy = root.get("Proxy")
    return str(proxy) if proxy else None


def tailscale_serve_ensure(
    host: str, https_port: int, local_port: int, *, previous_ports: Iterable[int] = (), runner: Any = None
) -> str:
    """Publica https://host:https_port -> 127.0.0.1:local_port solo dentro de la tailnet.

    Nunca pisa un puerto que ya use otra aplicacion: si esta ocupado por algo que no
    apunta a un puerto local de Yarbis, falla con un mensaje claro."""
    exe = _tailscale_exe()
    if exe is None:
        raise TailscaleError("Tailscale no esta instalado en este equipo.")
    target = f"http://127.0.0.1:{local_port}"
    config = _tailscale_json(["serve", "status"], runner)
    current = _serve_target(config, host, https_port)
    if current == target:
        return f"https://{host}:{https_port}" if https_port != 443 else f"https://{host}"
    tcp = (config.get("TCP") or {}).get(str(https_port))
    if tcp is not None and current is None:
        raise TailscaleError(f"El puerto {https_port} de Tailscale ya lo usa otra aplicacion: elige otro.")
    if current is not None and not _is_ours(current, [local_port, *previous_ports]):
        raise TailscaleError(f"El puerto {https_port} de Tailscale ya lo usa otra aplicacion: elige otro.")
    result = (runner or _run)([exe, "serve", "--bg", f"--https={https_port}", target])
    if result.returncode != 0:
        raise TailscaleError((result.stderr or result.stdout or "tailscale serve fallo").strip())
    return f"https://{host}:{https_port}" if https_port != 443 else f"https://{host}"


def tailscale_serve_remove(host: str, https_port: int, ports: Iterable[int], *, runner: Any = None) -> bool:
    """Quita solo la regla de Yarbis (si la que hay en ese puerto es nuestra)."""
    exe = _tailscale_exe()
    if exe is None:
        return False
    try:
        current = _serve_target(_tailscale_json(["serve", "status"], runner), host, https_port)
    except TailscaleError:
        return False
    if current is None or not _is_ours(current, ports):
        return False
    return (runner or _run)([exe, "serve", f"--https={https_port}", "off"]).returncode == 0


def _is_ours(proxy: str, ports: Iterable[int]) -> bool:
    return any(proxy.rstrip("/") == f"http://127.0.0.1:{port}" for port in ports)
