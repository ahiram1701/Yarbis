"""Auto-actualizacion de Yarbis a partir de los GitHub Releases.

Yarbis se instala como checkout de git. En vez de seguir la punta de `main`, se
actualiza solo a versiones publicadas (tags `vX.Y.Z`), que ya pasaron CI y el
workflow de release. Hay dos canales:

- ``stable``: solo releases normales.
- ``beta``: tambien prereleases (`vX.Y.Z-beta.N`, `-rc1`, ...).

Configuracion (el archivo gana sobre las variables de entorno):

- ``.yarbis_runtime/updates/config.json``: ``{"mode": "notify", "channel": "stable", "interval_hours": 6}``
- ``YARBIS_AUTO_UPDATE``: ``off`` | ``notify`` (por defecto) | ``on``
- ``YARBIS_UPDATE_CHANNEL``: ``stable`` (por defecto) | ``beta``
- ``YARBIS_UPDATE_REPO``: ``owner/repo`` (por defecto el repo oficial)

Con ``mode=on`` el servicio aplica la actualizacion cuando esta inactivo,
lanzando ``scripts/update.ps1`` (Windows) o ``scripts/update.sh`` (Linux/macOS)
como proceso independiente; el script detiene el servicio, actualiza al tag,
ejecuta los checks y lo reinicia (o revierte si algo falla). Nunca salta de
version mayor automaticamente: eso solo se notifica.

Solo usa la stdlib para poder ejecutarse antes de instalar dependencias.

CLI (lo usa ``update.ps1``/``update.sh``)::

    python updater.py latest-tag --channel beta   # tag mas nuevo (misma version mayor) o nada
    python updater.py check                       # JSON con el estado
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
UPDATES_DIR = REPO_ROOT / ".yarbis_runtime" / "updates"
CONFIG_FILE = UPDATES_DIR / "config.json"
STATUS_FILE = UPDATES_DIR / "status.json"
DEFAULT_REPO = "ahiram1701/Yarbis"
VALID_MODES = ("off", "notify", "on")
VALID_CHANNELS = ("stable", "beta")
DEFAULT_INTERVAL_HOURS = 6.0
MIN_INTERVAL_HOURS = 0.25
HTTP_TIMEOUT_SECONDS = 15

_VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.]+))?$")


@dataclass(frozen=True, order=False)
class Version:
    major: int
    minor: int
    patch: int
    prerelease: tuple = ()

    @property
    def is_prerelease(self) -> bool:
        return bool(self.prerelease)

    def sort_key(self) -> tuple:
        # SemVer: una version sin prerelease es MAYOR que sus prereleases.
        # Los identificadores numericos se comparan como numeros y van antes que
        # los alfanumericos.
        pre_key = tuple((0, int(part), "") if part.isdigit() else (1, 0, part) for part in self.prerelease)
        return (self.major, self.minor, self.patch, 0 if self.prerelease else 1, pre_key)

    def __lt__(self, other: Version) -> bool:
        return self.sort_key() < other.sort_key()

    def __le__(self, other: Version) -> bool:
        return self.sort_key() <= other.sort_key()

    def __gt__(self, other: Version) -> bool:
        return self.sort_key() > other.sort_key()

    def __ge__(self, other: Version) -> bool:
        return self.sort_key() >= other.sort_key()

    def __str__(self) -> str:
        base = f"{self.major}.{self.minor}.{self.patch}"
        return f"{base}-{'.'.join(self.prerelease)}" if self.prerelease else base


def parse_version(text: str) -> Version | None:
    match = _VERSION_RE.match(str(text or "").strip())
    if not match:
        return None
    major, minor, patch, pre = match.groups()
    prerelease = tuple(part for part in (pre or "").split(".") if part)
    return Version(int(major), int(minor), int(patch), prerelease)


@dataclass(frozen=True)
class ReleaseInfo:
    tag: str
    version: str
    prerelease: bool
    url: str
    notes: str
    published_at: str


@dataclass(frozen=True)
class UpdateCheck:
    current: str
    channel: str
    latest: ReleaseInfo | None
    update_available: bool
    major_jump: bool

    def to_dict(self) -> dict:
        data = asdict(self)
        return data


# --------------------------------------------------------------------------- config


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def get_update_settings(config_file: Path | None = None, environ: dict | None = None) -> dict:
    env = os.environ if environ is None else environ
    file_settings = _read_json(config_file or CONFIG_FILE)

    mode = str(file_settings.get("mode") or env.get("YARBIS_AUTO_UPDATE") or "notify").strip().lower()
    if mode not in VALID_MODES:
        mode = "notify"
    channel = str(file_settings.get("channel") or env.get("YARBIS_UPDATE_CHANNEL") or "stable").strip().lower()
    if channel not in VALID_CHANNELS:
        channel = "stable"
    try:
        interval = float(file_settings.get("interval_hours") or env.get("YARBIS_UPDATE_INTERVAL_HOURS") or 0)
    except (TypeError, ValueError):
        interval = 0
    if interval <= 0:
        interval = DEFAULT_INTERVAL_HOURS
    interval = max(MIN_INTERVAL_HOURS, interval)
    repo = str(file_settings.get("repo") or env.get("YARBIS_UPDATE_REPO") or DEFAULT_REPO).strip()
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        repo = DEFAULT_REPO
    return {
        "mode": mode,
        "channel": channel,
        "interval_hours": interval,
        "interval_seconds": int(interval * 3600),
        "repo": repo,
    }


# --------------------------------------------------------------------------- version local


def _git(*args: str, repo_root: Path = REPO_ROOT) -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(repo_root), *args],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def pyproject_version(repo_root: Path = REPO_ROOT) -> str:
    try:
        with (repo_root / "pyproject.toml").open("rb") as handle:
            return str(tomllib.load(handle)["project"]["version"]).strip()
    except (OSError, KeyError, tomllib.TOMLDecodeError):
        return "0.0.0"


def current_version(repo_root: Path = REPO_ROOT) -> str:
    """Version instalada: el tag de release mas reciente alcanzable desde HEAD.

    Se prefiere el tag de git porque un prerelease (v0.3.0-beta.1) no cambia la
    version de pyproject.toml; si no hay git/tags se usa pyproject.toml.
    """
    candidates = [pyproject_version(repo_root)]
    tag = _git("describe", "--tags", "--abbrev=0", "--match", "v[0-9]*", repo_root=repo_root)
    if tag:
        candidates.append(tag)
    parsed = [v for v in (parse_version(c) for c in candidates) if v is not None]
    return str(max(parsed, key=Version.sort_key)) if parsed else "0.0.0"


def is_git_checkout(repo_root: Path = REPO_ROOT) -> bool:
    return (repo_root / ".git").exists()


# --------------------------------------------------------------------------- GitHub


def fetch_releases(repo: str, opener=None, timeout: int = HTTP_TIMEOUT_SECONDS) -> list[dict]:
    url = f"https://api.github.com/repos/{repo}/releases?per_page=30"
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "yarbis-updater",
        },
    )
    open_url = opener or urllib.request.urlopen
    with open_url(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return payload if isinstance(payload, list) else []


def pick_latest_release(releases: list[dict], channel: str) -> ReleaseInfo | None:
    best: tuple[Version, dict] | None = None
    for release in releases:
        if not isinstance(release, dict) or release.get("draft"):
            continue
        version = parse_version(str(release.get("tag_name", "")))
        if version is None:
            continue
        prerelease = bool(release.get("prerelease")) or version.is_prerelease
        if prerelease and channel != "beta":
            continue
        if best is None or version > best[0]:
            best = (version, release)
    if best is None:
        return None
    version, release = best
    return ReleaseInfo(
        tag=str(release.get("tag_name", "")),
        version=str(version),
        prerelease=bool(release.get("prerelease")) or version.is_prerelease,
        url=str(release.get("html_url", "")),
        notes=str(release.get("body") or "")[:4000],
        published_at=str(release.get("published_at") or ""),
    )


def check_for_update(
    channel: str | None = None,
    repo: str | None = None,
    current: str | None = None,
    opener=None,
) -> UpdateCheck:
    settings = get_update_settings()
    channel = channel or settings["channel"]
    repo = repo or settings["repo"]
    current = current or current_version()
    latest = pick_latest_release(fetch_releases(repo, opener=opener), channel)
    current_v = parse_version(current) or Version(0, 0, 0)
    latest_v = parse_version(latest.tag) if latest else None
    newer = bool(latest_v and latest_v > current_v)
    return UpdateCheck(
        current=str(current_v),
        channel=channel,
        latest=latest,
        update_available=newer,
        major_jump=bool(newer and latest_v and latest_v.major != current_v.major),
    )


# --------------------------------------------------------------------------- estado


def load_status(status_file: Path | None = None) -> dict:
    return _read_json(status_file or STATUS_FILE)


def save_status(data: dict, status_file: Path | None = None) -> None:
    path = status_file or STATUS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def should_notify(check: UpdateCheck, status: dict) -> bool:
    """Notifica una sola vez por tag nuevo."""
    return bool(check.update_available and check.latest and status.get("notified_tag") != check.latest.tag)


def can_auto_apply(check: UpdateCheck, settings: dict, repo_root: Path = REPO_ROOT) -> tuple[bool, str]:
    if settings.get("mode") != "on":
        return False, "modo de auto-actualizacion distinto de 'on'"
    if not check.update_available or not check.latest:
        return False, "no hay version nueva"
    if check.major_jump:
        return False, "salto de version mayor: requiere actualizacion manual"
    if not is_git_checkout(repo_root):
        return False, "la instalacion no es un checkout de git"
    return True, ""


def describe_update(check: UpdateCheck) -> str:
    if not check.latest:
        return f"Yarbis {check.current}: sin releases en el canal {check.channel}."
    if not check.update_available:
        return f"Yarbis {check.current} esta al dia (canal {check.channel})."
    extra = " Es un salto de version mayor: actualiza manualmente." if check.major_jump else ""
    return f"Nueva version de Yarbis: {check.latest.tag} (instalada {check.current}).{extra} {check.latest.url}".strip()


# --------------------------------------------------------------------------- lanzamiento


def build_update_command(
    tag: str, channel: str, platform: str = sys.platform, repo_root: Path | None = None
) -> list[str]:
    # repo_root se resuelve al llamar (no al definir) para respetar REPO_ROOT actual.
    repo_root = REPO_ROOT if repo_root is None else repo_root
    if platform == "win32":
        script = repo_root / "scripts" / "update.ps1"
        return [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
            "-Channel",
            channel,
            "-Tag",
            tag,
        ]
    script = repo_root / "scripts" / "update.sh"
    return ["bash", str(script), "--channel", channel, "--tag", tag]


def launch_detached_update(tag: str, channel: str, log_file: Path | None = None) -> int:
    """Lanza el actualizador fuera del arbol de procesos del servicio.

    El script detiene el servicio que lo lanzo, asi que no puede ser hijo suyo:
    el host del servicio mata el arbol de procesos si el hijo no termina a tiempo.
    En Windows se usa un PowerShell intermedio que hace Start-Process y sale, de
    modo que el actualizador queda huerfano (sin padre vivo en el arbol).
    """
    if not parse_version(tag):
        raise ValueError(f"tag invalido: {tag!r}")
    if channel not in VALID_CHANNELS:
        raise ValueError(f"canal invalido: {channel!r}")
    log_path = log_file or (UPDATES_DIR / f"update-{time.strftime('%Y%m%d-%H%M%S')}.log")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    command = build_update_command(tag, channel)

    if sys.platform == "win32":
        launcher = build_windows_launcher(command, log_path)
        # Solo CREATE_NO_WINDOW: con DETACHED_PROCESS el PowerShell intermedio no
        # tiene consola y Start-Process no llega a lanzar el actualizador.
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", launcher],
            cwd=str(REPO_ROOT),
            creationflags=creationflags,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return proc.pid

    with log_path.open("ab") as log:
        proc = subprocess.Popen(
            command,
            cwd=str(REPO_ROOT),
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    return proc.pid


def _ps_quote(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def build_windows_launcher(command: list[str], log_path: Path, *, wait: bool = False) -> str:
    """Script de PowerShell que arranca `command` con Start-Process.

    Start-Process pasa -ArgumentList tal cual como linea de comandos del proceso
    nuevo, y el ejecutable la parte con las reglas de Windows (comillas dobles),
    no con las de PowerShell. Por eso los argumentos se unen con list2cmdline y
    solo la linea completa va entre comillas simples de PowerShell.
    """
    arguments = subprocess.list2cmdline(command[1:])
    return (
        f"Start-Process -FilePath {_ps_quote(command[0])} -WindowStyle Hidden "
        f"-ArgumentList {_ps_quote(arguments)} "
        f"-RedirectStandardOutput {_ps_quote(str(log_path))} "
        f"-RedirectStandardError {_ps_quote(str(log_path.with_suffix('.err.log')))}"
        + (" -Wait" if wait else "")
    )


# --------------------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Auto-actualizacion de Yarbis por GitHub Releases")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("latest-tag", "check"):
        p = sub.add_parser(name)
        p.add_argument("--channel", choices=VALID_CHANNELS, default=None)
        p.add_argument("--repo", default=None)
        p.add_argument("--allow-major", action="store_true", help="permite saltar de version mayor")
    args = parser.parse_args(argv)

    try:
        check = check_for_update(channel=args.channel, repo=args.repo)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        print(f"No pude consultar los releases: {exc}", file=sys.stderr)
        return 2

    if args.command == "latest-tag":
        if check.update_available and check.latest and (args.allow_major or not check.major_jump):
            print(check.latest.tag)
        return 0
    print(json.dumps(check.to_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
