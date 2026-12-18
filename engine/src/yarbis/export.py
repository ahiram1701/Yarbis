"""Exportar artefactos a Office: Markdown -> DOCX y tablas (Markdown o CSV) -> XLSX.

Conversion sencilla y local (sin red): titulos, parrafos, listas, citas, bloques de
codigo, tablas y enfasis en linea. Lo que no entiende lo deja como texto.
"""

from __future__ import annotations

import csv
import io
import re

from docx import Document
from docx.shared import Pt
from openpyxl import Workbook
from openpyxl.styles import Font

_INLINE = re.compile(r"(\*\*[^*]+\*\*|__[^_]+__|\*[^*\s][^*]*\*|_[^_\s][^_]*_|`[^`]+`|\[[^\]]+\]\([^)]+\))")
_TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


class ExportError(ValueError):
    pass


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def markdown_tables(markdown: str) -> list[list[list[str]]]:
    """Tablas GFM del texto, cada una como filas de celdas (sin la fila separadora)."""
    tables: list[list[list[str]]] = []
    lines = markdown.splitlines()
    i = 0
    while i < len(lines):
        if _TABLE_ROW.match(lines[i]) and i + 1 < len(lines) and _TABLE_SEP.match(lines[i + 1]):
            rows = [_cells(lines[i])]
            i += 2
            while i < len(lines) and _TABLE_ROW.match(lines[i]):
                rows.append(_cells(lines[i]))
                i += 1
            tables.append(rows)
        else:
            i += 1
    return tables


def _add_inline(paragraph, text: str) -> None:  # type: ignore[no-untyped-def]
    for part in _INLINE.split(text):
        if not part:
            continue
        if (part.startswith("**") and part.endswith("**")) or (part.startswith("__") and part.endswith("__")):
            paragraph.add_run(part[2:-2]).bold = True
        elif part.startswith("`") and part.endswith("`"):
            run = paragraph.add_run(part[1:-1])
            run.font.name = "Consolas"
        elif part.startswith("[") and "](" in part:
            label, url = part[1:-1].split("](", 1)
            paragraph.add_run(f"{label} ({url})")
        elif len(part) > 2 and part[0] in "*_" and part[-1] == part[0]:
            paragraph.add_run(part[1:-1]).italic = True
        else:
            paragraph.add_run(part)


def markdown_to_docx(markdown: str, title: str = "") -> bytes:
    document = Document()
    style = document.styles["Normal"]
    style.font.name = "Calibri"  # type: ignore[union-attr]
    style.font.size = Pt(11)  # type: ignore[union-attr]
    lines = markdown.splitlines()
    if title and not (lines and lines[0].startswith("# ")):
        document.add_heading(title, level=0)
    i = 0
    paragraph_lines: list[str] = []

    def flush() -> None:
        if paragraph_lines:
            _add_inline(document.add_paragraph(), " ".join(line.strip() for line in paragraph_lines))
            paragraph_lines.clear()

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("```"):
            flush()
            code: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            run = document.add_paragraph().add_run("\n".join(code))
            run.font.name = "Consolas"
            run.font.size = Pt(9.5)
        elif heading := re.match(r"^(#{1,6})\s+(.*)$", stripped):
            flush()
            document.add_heading(heading.group(2).strip(), level=min(len(heading.group(1)), 4))
        elif _TABLE_ROW.match(line) and i + 1 < len(lines) and _TABLE_SEP.match(lines[i + 1]):
            flush()
            rows = [_cells(line)]
            i += 2
            while i < len(lines) and _TABLE_ROW.match(lines[i]):
                rows.append(_cells(lines[i]))
                i += 1
            width = max(len(r) for r in rows)
            table = document.add_table(rows=len(rows), cols=width)
            table.style = "Table Grid"
            for r, row in enumerate(rows):
                for c in range(width):
                    cell = table.cell(r, c)
                    cell.text = ""
                    _add_inline(cell.paragraphs[0], row[c] if c < len(row) else "")
                    if r == 0:
                        for run in cell.paragraphs[0].runs:
                            run.bold = True
            continue
        elif item := re.match(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$", line):
            flush()
            ordered = item.group(2)[0].isdigit()
            level = min(len(item.group(1).replace("\t", "  ")) // 2, 2)
            name = ("List Number" if ordered else "List Bullet") + (f" {level + 1}" if level else "")
            _add_inline(document.add_paragraph(style=name), item.group(3))
        elif stripped.startswith(">"):
            flush()
            _add_inline(document.add_paragraph(style="Quote"), stripped.lstrip("> "))
        elif re.fullmatch(r"(-{3,}|\*{3,}|_{3,})", stripped) or not stripped:
            flush()
        else:
            paragraph_lines.append(line)
        i += 1
    flush()
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def rows_to_xlsx(sheets: list[tuple[str, list[list[str]]]]) -> bytes:
    if not sheets:
        raise ExportError("No hay tablas que exportar")
    book = Workbook()
    book.remove(book.active)  # type: ignore[arg-type]
    for index, (name, rows) in enumerate(sheets, start=1):
        sheet = book.create_sheet(re.sub(r"[\[\]:*?/\\]", "_", name)[:31] or f"Hoja{index}")
        for row in rows:
            sheet.append([_number(c) for c in row])
        for cell in sheet[1]:
            cell.font = Font(bold=True)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _number(value: str) -> str | int | float:
    text = value.strip()
    if re.fullmatch(r"-?\d{1,15}", text):
        return int(text)
    if re.fullmatch(r"-?\d+[.,]\d+", text):
        return float(text.replace(",", "."))
    return value


def artifact_to_xlsx(kind: str, content: str, title: str) -> bytes:
    """CSV/TSV (artefacto de codigo) o las tablas de un Markdown, una hoja por tabla."""
    language = kind.split(":", 1)[1] if ":" in kind else ""
    if language in {"csv", "tsv"}:
        rows = list(csv.reader(io.StringIO(content), delimiter="\t" if language == "tsv" else ","))
        return rows_to_xlsx([(title, rows)])
    tables = markdown_tables(content)
    if not tables:
        raise ExportError("El artefacto no tiene tablas que exportar a Excel")
    return rows_to_xlsx([(f"Tabla {n}", rows) for n, rows in enumerate(tables, start=1)])


def export_formats(kind: str, content: str) -> list[str]:
    """Formatos de Office que tienen sentido para este artefacto."""
    base, _, language = kind.partition(":")
    formats: list[str] = []
    if base == "markdown":
        formats.append("docx")
    if language in {"csv", "tsv"} or (base == "markdown" and markdown_tables(content)):
        formats.append("xlsx")
    return formats
