"""Empaqueta el motor para Tauri (ADR 0002).

Descarga python-build-standalone 3.13 ("install_only") de astral-sh, verifica su
SHA256 contra el SHA256SUMS del release, lo extrae en
src-tauri/resources/engine e instala alli el motor (`engine/`) con uv. Copia
tambien `yarbis-sandbox` (el aislamiento de la forja) junto al interprete, que es
donde el motor lo busca.

Uso: python app/scripts/bundle_engine.py [--target x86_64-pc-windows-msvc] [--sandbox ruta]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
ENGINE_DIR = APP_DIR.parent / "engine"
OUT_DIR = APP_DIR / "src-tauri" / "resources" / "engine"
# Partes de CPython que el motor no usa (unos 100 MB menos).
PRUNE = ("tcl", "include", "libs", "Scripts", "Lib/test", "Lib/idlelib", "Lib/tkinter", "Lib/turtledemo",
         "Lib/ensurepip", "Lib/site-packages/pip", "DLLs/_tkinter.pyd", "DLLs/tcl86t.dll", "DLLs/tk86t.dll",
         "lib/python3.13/test", "lib/python3.13/idlelib", "lib/python3.13/tkinter", "lib/python3.13/ensurepip",
         "share")
RELEASES = "https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest"
PYTHON_MINOR = "3.13"


def default_target() -> str:
    if sys.platform == "win32":
        return "x86_64-pc-windows-msvc"
    if sys.platform == "darwin":
        return "aarch64-apple-darwin"
    return "x86_64-unknown-linux-gnu"


def fetch(url: str) -> bytes:
    """Descarga con reintentos. En CI la API de GitHub se llama con el token del job:
    sin el, los runners compartidos agotan el limite anonimo (403 rate limit)."""
    headers = {"User-Agent": "yarbis-bundler"}
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        headers["Authorization"] = f"Bearer {token}"
    for attempt in range(5):
        try:
            request = urllib.request.Request(url, headers=headers)  # noqa: S310
            with urllib.request.urlopen(request, timeout=120) as response:  # noqa: S310
                return response.read()
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt == 4:
                raise
            wait = 15 * (attempt + 1)
            print(f"Fallo descargando {url} ({exc}); reintento en {wait}s")
            time.sleep(wait)
    raise AssertionError("inalcanzable")


def pick_asset(release: dict, target: str) -> tuple[str, str]:
    suffix = f"-{target}-install_only.tar.gz"
    for asset in release["assets"]:
        name: str = asset["name"]
        if name.startswith(f"cpython-{PYTHON_MINOR}.") and name.endswith(suffix) and "+" in name:
            return name, asset["browser_download_url"]
    raise SystemExit(f"No hay python-build-standalone {PYTHON_MINOR} para {target}")


def expected_sha(release: dict, name: str) -> str:
    sums = next(a for a in release["assets"] if a["name"] == "SHA256SUMS")
    for line in fetch(sums["browser_download_url"]).decode().splitlines():
        digest, _, file = line.partition("  ")
        if file.strip() == name:
            return digest
    raise SystemExit(f"{name} no aparece en SHA256SUMS")


def default_sandbox() -> Path:
    exe = "yarbis-sandbox.exe" if sys.platform == "win32" else "yarbis-sandbox"
    return APP_DIR.parent / "sandbox" / "target" / "release" / exe


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", default=default_target())
    parser.add_argument(
        "--sandbox", type=Path, default=default_sandbox(), help="binario yarbis-sandbox compilado"
    )
    parser.add_argument("--allow-missing-sandbox", action="store_true", help="solo para pruebas locales")
    args = parser.parse_args()
    if not args.sandbox.is_file() and not args.allow_missing_sandbox:
        raise SystemExit(f"Falta {args.sandbox}: cargo build --release --manifest-path sandbox/Cargo.toml")

    release = json.loads(fetch(RELEASES))
    name, url = pick_asset(release, args.target)
    print(f"Descargando {name}")
    data = fetch(url)
    digest = hashlib.sha256(data).hexdigest()
    if digest != expected_sha(release, name):
        raise SystemExit("SHA256 no coincide: descarga corrupta o manipulada")

    shutil.rmtree(OUT_DIR, ignore_errors=True)
    OUT_DIR.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / name
        archive.write_bytes(data)
        with tarfile.open(archive) as tar:
            tar.extractall(tmp, filter="data")
        shutil.move(Path(tmp) / "python", OUT_DIR)

    python = OUT_DIR / ("python.exe" if sys.platform == "win32" else "bin/python3")
    uv = shutil.which("uv") or "uv"
    subprocess.run(  # noqa: S603
        [uv, "pip", "install", "--python", str(python), "--no-cache", "--compile-bytecode", f"{ENGINE_DIR}[browser,computer,voice]"],
        check=True,
    )
    # uv (para instalar las librerias del interprete) vive en Scripts/, que se poda: se saca antes.
    for scripts in ("Scripts", "bin"):
        uv_bin = OUT_DIR / scripts / ("uv.exe" if sys.platform == "win32" else "uv")
        if uv_bin.is_file() and scripts == "Scripts":
            shutil.copy2(uv_bin, OUT_DIR / uv_bin.name)
    for rel in PRUNE:
        target = OUT_DIR / rel
        if target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()
    windows_site = OUT_DIR / "Lib" / "site-packages"
    posix_site = OUT_DIR / "lib" / f"python{PYTHON_MINOR}" / "site-packages"
    for site in (windows_site, posix_site):
        for pip_meta in site.glob("pip-*.dist-info"):
            shutil.rmtree(pip_meta)
    if args.sandbox.is_file():
        sandbox = OUT_DIR / args.sandbox.name
        shutil.copy2(args.sandbox, sandbox)
        probe = subprocess.run([str(sandbox), "--probe"], check=True, capture_output=True, text=True)  # noqa: S603
        print(f"Sandbox de la forja: {probe.stdout.strip()}")
    # Interfaz web para el acceso movil (yarbis serve la sirve desde <python>/ui).
    dist = APP_DIR / "dist"
    if (dist / "index.html").is_file():
        shutil.copytree(dist, OUT_DIR / "ui", dirs_exist_ok=True)
    else:
        print("Aviso: sin app/dist; el motor no servira la interfaz web (ejecuta pnpm build antes)")
    version = subprocess.run(  # noqa: S603
        [str(python), "-I", "-m", "yarbis", "version"], check=True, capture_output=True, text=True
    ).stdout.strip()
    print(f"Motor empaquetado en {OUT_DIR}: {version}")


if __name__ == "__main__":
    main()
