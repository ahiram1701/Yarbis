"""Genera el `latest.json` del updater de Tauri con todas las plataformas.

Los builds de Windows, macOS y Linux corren en paralelo y suben sus artefactos
firmados (`*.sig`) al mismo release. Fusionar un `latest.json` desde cada job
tendria carreras, asi que el job final descarga todas las firmas y llama a este
script una sola vez.

Uso:
    python app/scripts/updater_manifest.py --sigs DIR --repo owner/name --tag v2.1.0 \
        --version 2.1.0 --notes "..." --out latest.json
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

# Sufijo del artefacto de actualizacion -> claves de plataforma del updater de Tauri
# (la generica y la que incluye el tipo de instalador).
PLATFORMS: dict[str, tuple[str, ...]] = {
    "-setup.exe": ("windows-x86_64", "windows-x86_64-nsis"),
    ".app.tar.gz": ("darwin-aarch64", "darwin-aarch64-app"),
    ".AppImage": ("linux-x86_64", "linux-x86_64-appimage"),
}


def build_manifest(sigs: Path, repo: str, tag: str, version: str, notes: str) -> dict:
    platforms: dict[str, dict[str, str]] = {}
    for sig in sorted(sigs.glob("*.sig")):
        artifact = sig.name.removesuffix(".sig")
        keys = next((k for suffix, k in PLATFORMS.items() if artifact.endswith(suffix)), None)
        if keys is None:
            continue
        entry = {
            "signature": sig.read_text(encoding="utf-8").strip(),
            "url": f"https://github.com/{repo}/releases/download/{tag}/{artifact}",
        }
        for key in keys:
            if key in platforms:
                raise SystemExit(f"Dos artefactos para {key}: revisa los assets del release")
            platforms[key] = entry
    if not platforms:
        raise SystemExit(f"No hay firmas de actualizacion en {sigs}")
    return {
        "version": version,
        "notes": notes,
        "pub_date": datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "platforms": platforms,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sigs", type=Path, required=True)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--notes", default="")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--require", nargs="*", default=[], help="plataformas que deben estar")
    args = parser.parse_args()

    manifest = build_manifest(args.sigs, args.repo, args.tag, args.version, args.notes)
    missing = [p for p in args.require if p not in manifest["platforms"]]
    if missing:
        raise SystemExit(f"Faltan plataformas en el manifiesto: {', '.join(missing)}")
    args.out.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{args.out}: {', '.join(sorted(manifest['platforms']))}")


if __name__ == "__main__":
    main()
