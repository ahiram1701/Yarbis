"""Empaqueta el motor para Tauri (ADR 0002).

Descarga python-build-standalone 3.13 ("install_only") de astral-sh, verifica su
SHA256 contra el SHA256SUMS del release, lo extrae en
src-tauri/resources/engine e instala alli el motor (`engine/`) con uv.

Uso: python app/scripts/bundle_engine.py [--target x86_64-pc-windows-msvc]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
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
    request = urllib.request.Request(url, headers={"User-Agent": "yarbis-bundler"})  # noqa: S310
    with urllib.request.urlopen(request, timeout=120) as response:  # noqa: S310
        return response.read()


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


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", default=default_target())
    args = parser.parse_args()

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
        [uv, "pip", "install", "--python", str(python), "--no-cache", "--compile-bytecode", f"{ENGINE_DIR}[browser,computer]"],
        check=True,
    )
    for rel in PRUNE:
        target = OUT_DIR / rel
        if target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()
    for pip_meta in (OUT_DIR / "Lib" / "site-packages").glob("pip-*.dist-info"):
        shutil.rmtree(pip_meta)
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
