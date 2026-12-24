"""Adjuntos (F4): blobs por sha256 y extraccion de texto (PDF, DOCX, XLSX, texto).

Los ficheros viven en `<home>/blobs/<aa>/<sha256>`: el mismo contenido subido dos
veces ocupa una sola copia. El texto extraido se guarda al lado (`<sha256>.txt`)
para no volver a leer un PDF enorme en cada mensaje. La extraccion es local y sin
red; lo que no se puede leer (binarios, PDF escaneados) se adjunta sin texto.
"""

from __future__ import annotations

import codecs
import hashlib
import io
import logging
import mimetypes
import re
import uuid
import zipfile
from collections.abc import Iterator
from pathlib import Path
from xml.etree import ElementTree as ET

log = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 2 * 1024 * 1024 * 1024
MAX_TEXT_CHARS = 120_000  # por documento, en el mensaje; lo demas se busca con attachment_search
MAX_IMAGE_SIDE = 2048  # px del lado mayor de una imagen al mandarla al modelo
MAX_IMAGE_SEND_BYTES = 4 * 1024 * 1024
MAX_DECODE_PIXELS = 100_000_000  # mas que esto no se descomprime (RAM acotada)
# Tope del texto extraido de un adjunto: lo que pase se descarta con un aviso. Acota la
# memoria (texto, cache e indice) aunque el fichero pese GB.
MAX_EXTRACT_CHARS = 32_000_000
MAX_TEXT_READ_BYTES = 32 * 1024 * 1024
CUT_NOTE = "\n\n[... texto recortado: el documento es demasiado grande para leerlo entero]"
_CHUNK = 1024 * 1024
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

    def temp_path(self) -> Path:
        """Fichero temporal en el mismo disco que el almacen (para moverlo sin copiar)."""
        incoming = self.root / ".incoming"
        incoming.mkdir(parents=True, exist_ok=True)
        return incoming / uuid.uuid4().hex

    def put_path(self, src: Path) -> str:
        """Mueve `src` al almacen (calcula el hash por trozos: no lo carga en memoria)."""
        digest = hashlib.sha256()
        with src.open("rb") as handle:
            while block := handle.read(_CHUNK):
                digest.update(block)
        sha = digest.hexdigest()
        target = self.path(sha)
        if target.exists():
            src.unlink(missing_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            src.replace(target)
        return sha

    def remove(self, sha256: str) -> None:
        for path in (self.path(sha256), self.text_path(sha256)):
            try:
                path.unlink(missing_ok=True)
            except OSError as exc:  # en Windows, abierto por otro programa
                log.warning("No se pudo borrar un adjunto: %s", exc)

    def text_path(self, sha256: str) -> Path:
        return self.path(sha256).with_suffix(".txt")

    def put_text(self, sha256: str, content: str) -> None:
        target = self.text_path(sha256)
        tmp = target.with_suffix(".txt.tmp")
        tmp.write_text(content, encoding="utf-8")
        tmp.replace(target)

    def get_text(self, sha256: str) -> str | None:
        try:
            return self.text_path(sha256).read_text(encoding="utf-8")
        except FileNotFoundError:
            return None


def prepare_image(source: Source, media_type: str) -> tuple[str, bytes]:
    """Imagen lista para el modelo: si es muy grande, la reduce a JPEG (el original no cambia).

    Lee desde disco: solo carga entera la imagen si ya es pequena."""
    from PIL import Image, UnidentifiedImageError

    size = len(source) if isinstance(source, bytes) else source.stat().st_size
    if size <= MAX_IMAGE_SEND_BYTES:
        data = source if isinstance(source, bytes) else source.read_bytes()
        try:
            with Image.open(io.BytesIO(data)) as image:
                if max(image.size) <= MAX_IMAGE_SIDE:
                    return media_type, data
        except (UnidentifiedImageError, OSError):
            return media_type, data
    return "image/jpeg", _shrink(source)


def _shrink(source: Source) -> bytes:
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        with Image.open(_open(source)) as opened:
            # JPEG: se decodifica ya a escala reducida (1/2..1/8), sin el original en memoria.
            opened.draft("RGB", (MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
            if opened.size[0] * opened.size[1] > MAX_DECODE_PIXELS:
                raise AttachmentError("La imagen tiene demasiados pixeles para enviarla al modelo")
            image = ImageOps.exif_transpose(opened)  # las fotos del movil vienen giradas por EXIF
            if image.mode not in ("RGB", "L"):
                rgba = image.convert("RGBA")
                image = Image.new("RGB", rgba.size, "white")
                image.paste(rgba, mask=rgba.getchannel("A"))
            image.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
            for quality in (85, 75, 60, 45):
                out = io.BytesIO()
                image.save(out, "JPEG", quality=quality, optimize=True)
                if out.tell() <= MAX_IMAGE_SEND_BYTES:
                    break
            return out.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise AttachmentError(f"No pude leer la imagen: {exc}") from exc


def _decode(data: bytes, partial: bool = False) -> str:
    """`partial`: los bytes son el principio del fichero (un caracter puede quedar a medias)."""
    for encoding in ("utf-8-sig", "utf-16"):
        try:
            text = codecs.getincrementaldecoder(encoding)().decode(data, final=not partial)
        except UnicodeDecodeError:
            continue
        if "\x00" not in text:
            return text
    return data.decode("latin-1")


def _read_text(source: Source) -> str:
    if isinstance(source, bytes):
        data = source[: MAX_TEXT_READ_BYTES + 1]
    else:
        with source.open("rb") as handle:
            data = handle.read(MAX_TEXT_READ_BYTES + 1)
    if len(data) <= MAX_TEXT_READ_BYTES:
        return _decode(data)
    return _decode(data[:MAX_TEXT_READ_BYTES], partial=True) + CUT_NOTE


Source = bytes | Path


def _open(source: Source) -> io.BytesIO | Path:
    return io.BytesIO(source) if isinstance(source, bytes) else source


def _pdf_text(source: Source) -> str:
    from pypdf import PdfReader

    reader = PdfReader(_open(source))
    pages: list[str] = []
    total = 0
    for number, page in enumerate(reader.pages, start=1):
        content = (page.extract_text() or "").strip()
        if content:
            pages.append(f"[pagina {number}]\n{content}")
            total += len(pages[-1])
            if total > MAX_EXTRACT_CHARS:
                break
    return "\n\n".join(pages)


def _safe_xml(raw: bytes) -> ET.Element:
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:  # sin entidades: evita billion laughs / XXE
        raise AttachmentError("XML con DOCTYPE no admitido")
    return ET.fromstring(raw)  # noqa: S314


def _docx_text(source: Source) -> str:
    with zipfile.ZipFile(_open(source)) as archive:
        root = _safe_xml(archive.read("word/document.xml"))
    paragraphs = []
    for paragraph in root.iter(f"{_W}p"):
        text = "".join(node.text or "" for node in paragraph.iter(f"{_W}t"))
        if text.strip():
            paragraphs.append(text)
    return "\n".join(paragraphs)


def _xlsx_text(source: Source) -> str:
    with zipfile.ZipFile(_open(source)) as archive:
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


def extract_text(source: Source, name: str, media_type: str) -> str | None:
    """Texto del documento (bytes o ruta en disco), o None si no es un formato de texto conocido.

    Nunca pasa de MAX_EXTRACT_CHARS (con un aviso al final si se recorta)."""
    found = _extract(source, name, media_type)
    if found is not None and len(found) > MAX_EXTRACT_CHARS:
        return found[:MAX_EXTRACT_CHARS] + CUT_NOTE
    return found


def _extract(source: Source, name: str, media_type: str) -> str | None:
    suffix = Path(name).suffix.lower()
    try:
        if media_type == "application/pdf" or suffix == ".pdf":
            return _pdf_text(source)
        if suffix == ".docx":
            return _docx_text(source)
        if suffix == ".xlsx":
            return _xlsx_text(source)
    except (AttachmentError, zipfile.BadZipFile, KeyError, ET.ParseError, ValueError) as exc:
        raise AttachmentError(f"No pude leer {name}: {exc}") from exc
    except Exception as exc:  # pypdf lanza muchos tipos propios
        raise AttachmentError(f"No pude leer {name}: {type(exc).__name__}") from exc
    if media_type.startswith("text/") or suffix in TEXT_SUFFIXES or media_type in {"application/json"}:
        return _read_text(source)
    return None


def text_windows(text: str, size: int = 1500, overlap: int = 200) -> Iterator[tuple[int, str]]:
    """Trozos de ~size caracteres con su posicion exacta en el texto (para leer alrededor).

    Cortan en un espacio o salto de linea cuando lo hay en la segunda mitad del trozo."""
    pos, total = 0, len(text)
    while pos < total:
        end = min(total, pos + size)
        if end < total:
            cut = max(text.rfind(" ", pos + size // 2, end), text.rfind("\n", pos + size // 2, end))
            end = cut if cut > pos else end
        yield pos, text[pos:end]
        if end >= total:
            break
        pos = max(end - overlap, pos + 1)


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
