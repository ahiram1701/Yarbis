"""Adjuntos (F4): blobs por sha256 y extraccion de texto (PDF, DOCX, XLSX, texto).

Los ficheros viven en `<home>/blobs/<aa>/<sha256>`: el mismo contenido subido dos
veces ocupa una sola copia. La extraccion es local y sin red; lo que no se puede
leer (binarios, PDF escaneados) se adjunta sin texto.
"""

from __future__ import annotations

import hashlib
import io
import mimetypes
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

MAX_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_TEXT_CHARS = 120_000  # por documento, en el mensaje
IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}
TEXT_SUFFIXES = {
    ".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".yaml", ".yml", ".toml", ".ini", ".xml",
    ".html", ".htm", ".css", ".js", ".ts", ".tsx", ".jsx", ".py", ".rs", ".go", ".java", ".c", ".h",
    ".cpp", ".cs", ".rb", ".php", ".sh", ".ps1", ".sql", ".log", ".rst", ".tex", ".vue", ".svelte",
}  # fmt: skip
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


class AttachmentError(Exception):
    pass


def guess_media_type(name: str, declared: str | None = None) -> str:
    if declared and declared != "application/octet-stream":
        return declared
    guessed, _ = mimetypes.guess_type(name)
    if guessed:
        return guessed
    return "text/plain" if Path(name).suffix.lower() in TEXT_SUFFIXES else "application/octet-stream"


class BlobStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def path(self, sha256: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{64}", sha256):
            raise AttachmentError("Hash invalido")
        return self.root / sha256[:2] / sha256

    def put(self, data: bytes) -> str:
        digest = hashlib.sha256(data).hexdigest()
        target = self.path(digest)
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(".tmp")
            tmp.write_bytes(data)
            tmp.replace(target)
        return digest

    def get(self, sha256: str) -> bytes:
        return self.path(sha256).read_bytes()


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16"):
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        if "\x00" not in text:
            return text
    return data.decode("latin-1")


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    pages = []
    for number, page in enumerate(reader.pages, start=1):
        content = (page.extract_text() or "").strip()
        if content:
            pages.append(f"[pagina {number}]\n{content}")
    return "\n\n".join(pages)


def _safe_xml(raw: bytes) -> ET.Element:
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:  # sin entidades: evita billion laughs / XXE
        raise AttachmentError("XML con DOCTYPE no admitido")
    return ET.fromstring(raw)  # noqa: S314


def _docx_text(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        root = _safe_xml(archive.read("word/document.xml"))
    paragraphs = []
    for paragraph in root.iter(f"{_W}p"):
        text = "".join(node.text or "" for node in paragraph.iter(f"{_W}t"))
        if text.strip():
            paragraphs.append(text)
    return "\n".join(paragraphs)


def _xlsx_text(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = archive.namelist()
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            for item in _safe_xml(archive.read("xl/sharedStrings.xml")).iter(f"{_S}si"):
                shared.append("".join(t.text or "" for t in item.iter(f"{_S}t")))
        sheets = sorted(n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
        out = []
        for sheet in sheets:
            rows = []
            for row in _safe_xml(archive.read(sheet)).iter(f"{_S}row"):
                cells = []
                for cell in row.iter(f"{_S}c"):
                    value = cell.find(f"{_S}v")
                    inline = cell.find(f"{_S}is")
                    if cell.get("t") == "s" and value is not None and value.text is not None:
                        cells.append(shared[int(value.text)] if int(value.text) < len(shared) else "")
                    elif inline is not None:
                        cells.append("".join(t.text or "" for t in inline.iter(f"{_S}t")))
                    else:
                        cells.append(value.text if value is not None and value.text else "")
                rows.append("\t".join(cells))
            out.append(f"[hoja {Path(sheet).stem.removeprefix('sheet')}]\n" + "\n".join(rows))
        return "\n\n".join(out)


def extract_text(data: bytes, name: str, media_type: str) -> str | None:
    """Texto del documento, o None si no es un formato de texto conocido."""
    suffix = Path(name).suffix.lower()
    try:
        if media_type == "application/pdf" or suffix == ".pdf":
            return _pdf_text(data)
        if suffix == ".docx":
            return _docx_text(data)
        if suffix == ".xlsx":
            return _xlsx_text(data)
    except (AttachmentError, zipfile.BadZipFile, KeyError, ET.ParseError, ValueError) as exc:
        raise AttachmentError(f"No pude leer {name}: {exc}") from exc
    except Exception as exc:  # pypdf lanza muchos tipos propios
        raise AttachmentError(f"No pude leer {name}: {type(exc).__name__}") from exc
    if media_type.startswith("text/") or suffix in TEXT_SUFFIXES or media_type in {"application/json"}:
        return _decode(data)
    return None


def chunk_text(text: str, size: int = 1500, overlap: int = 200) -> list[str]:
    """Trozos por parrafos de ~size caracteres con algo de solapamiento (para FTS)."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        while len(paragraph) > size:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(paragraph[:size])
            paragraph = paragraph[size - overlap :]
        if len(current) + len(paragraph) + 2 > size and current:
            chunks.append(current)
            current = current[-overlap:] + "\n\n" + paragraph
        else:
            current = f"{current}\n\n{paragraph}" if current else paragraph
    if current:
        chunks.append(current)
    return chunks
