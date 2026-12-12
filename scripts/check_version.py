"""Valida que el tag de release coincide con la version de pyproject.toml.

Uso (lo llama .github/workflows/release.yml):
    python scripts/check_version.py v0.2.0

Sale con 0 si coinciden y con 1 (mensaje en stderr) si no.
"""

import sys
import tomllib
from pathlib import Path

PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"


def project_version() -> str:
    with PYPROJECT.open("rb") as handle:
        return str(tomllib.load(handle)["project"]["version"]).strip()


def check(tag: str, version: str) -> str:
    """Devuelve "" si el tag corresponde a la version; si no, el motivo del rechazo."""
    if not tag.startswith("v"):
        return f"'{tag}' debe empezar con 'v' (ej. v{version})"
    base, sep, suffix = tag[1:].partition("-")
    base_key = _version_key(base)
    if base_key is None:
        return f"'{tag}' no es una version X.Y.Z valida"
    if sep:
        # Pre-release del canal beta: v0.3.0-beta.1 / v0.3.0-rc1. Adelanta la
        # siguiente version, asi que basta con que no sea anterior a pyproject
        # (release-please sube pyproject cuando sale la estable).
        if not suffix or not all(part.isalnum() for part in suffix.split(".")):
            return f"sufijo de pre-release invalido en '{tag}' (usa algo como -rc1 o -beta.2)"
        version_key = _version_key(version)
        if version_key is not None and base_key < version_key:
            return f"prerelease {base} es anterior a pyproject {version}"
        return ""
    if base != version:
        return f"tag {base} != pyproject {version}; sube la version en pyproject.toml o corrige el tag"
    return ""


def _version_key(text: str) -> tuple[int, int, int] | None:
    parts = text.split(".")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        return None
    return int(parts[0]), int(parts[1]), int(parts[2])


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("uso: check_version.py <tag>", file=sys.stderr)
        return 2
    error = check(argv[1].strip(), project_version())
    if error:
        print(f"Tag invalido: {error}", file=sys.stderr)
        return 1
    print(f"OK: {argv[1]} coincide con pyproject.toml")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
