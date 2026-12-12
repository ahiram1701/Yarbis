"""Checkpoints por ejecucion: el estado original de cada archivo que se toca.

Antes de la primera escritura de un archivo en una ejecucion se guarda su
contenido (o que no existia). Con eso se puede ver el diff de la ejecucion y
revertirla entera. Se guarda en disco, fuera del workspace:

    <home>/checkpoints/<run_id>/index.json   {ruta absoluta: sha256 | null}
    <home>/checkpoints/<run_id>/blobs/<sha256>
"""

from __future__ import annotations

import contextlib
import difflib
import hashlib
import json
import re
import threading
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

_RUN_ID = re.compile(r"^[0-9a-f]{32}$")
MAX_DIFF_BYTES = 400_000


class FileChange(BaseModel):
    path: str
    status: Literal["created", "modified", "deleted"]
    diff: str


class CheckpointError(Exception):
    pass


class CheckpointStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self._lock = threading.Lock()

    def _run_dir(self, run_id: str) -> Path:
        # El run_id llega de la API: validarlo evita salir de la carpeta.
        if not _RUN_ID.match(run_id):
            raise CheckpointError("run_id invalido")
        return self.root / run_id

    def _index(self, run_id: str) -> dict[str, str | None]:
        path = self._run_dir(run_id) / "index.json"
        if not path.exists():
            return {}
        return json.loads(path.read_text(encoding="utf-8"))

    def record(self, run_id: str, path: Path) -> None:
        """Guarda el estado previo de `path` si es la primera vez en esta ejecucion."""
        if not run_id:
            return
        key = str(path.resolve())
        with self._lock:
            run_dir = self._run_dir(run_id)
            index = self._index(run_id)
            if key in index:
                return
            sha: str | None = None
            if path.is_file():
                data = path.read_bytes()
                sha = hashlib.sha256(data).hexdigest()
                blob = run_dir / "blobs" / sha
                blob.parent.mkdir(parents=True, exist_ok=True)
                if not blob.exists():
                    blob.write_bytes(data)
            index[key] = sha
            run_dir.mkdir(parents=True, exist_ok=True)
            (run_dir / "index.json").write_text(json.dumps(index, indent=1), encoding="utf-8")

    def _original(self, run_id: str, sha: str | None) -> bytes | None:
        if sha is None:
            return None
        return (self._run_dir(run_id) / "blobs" / sha).read_bytes()

    def changes(self, run_id: str, *, relative_to: Path | None = None) -> list[FileChange]:
        out: list[FileChange] = []
        for key, sha in sorted(self._index(run_id).items()):
            path = Path(key)
            before = self._original(run_id, sha)
            after = path.read_bytes() if path.is_file() else None
            if before == after:
                continue
            status: Literal["created", "modified", "deleted"] = (
                "created" if before is None else "deleted" if after is None else "modified"
            )
            label = key
            if relative_to is not None:
                with contextlib.suppress(ValueError):
                    label = path.relative_to(relative_to).as_posix()
            out.append(FileChange(path=label, status=status, diff=_diff(label, before, after)))
        return out

    def revert(self, run_id: str) -> list[str]:
        """Deja cada archivo como estaba antes de la ejecucion."""
        reverted: list[str] = []
        with self._lock:
            for key, sha in self._index(run_id).items():
                path = Path(key)
                before = self._original(run_id, sha)
                if before is None:
                    if path.exists():
                        path.unlink()
                        reverted.append(key)
                    continue
                if not path.is_file() or path.read_bytes() != before:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(before)
                    reverted.append(key)
        return reverted


def _decode(data: bytes | None) -> list[str] | None:
    if data is None:
        return []
    if b"\x00" in data[:8192] or len(data) > MAX_DIFF_BYTES:
        return None
    return data.decode("utf-8", errors="replace").splitlines(keepends=True)


def _diff(label: str, before: bytes | None, after: bytes | None) -> str:
    a, b = _decode(before), _decode(after)
    if a is None or b is None:
        return "(binario o demasiado grande: sin diff)"
    lines = difflib.unified_diff(
        a,
        b,
        fromfile=f"a/{label}" if before is not None else "/dev/null",
        tofile=f"b/{label}" if after is not None else "/dev/null",
    )
    return "".join(line if line.endswith("\n") else line + "\n" for line in lines)
