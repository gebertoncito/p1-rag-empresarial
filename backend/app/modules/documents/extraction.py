from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from docx import Document as DocxDocument
from pypdf import PdfReader


class ExtractionError(Exception):
    """Error de extracción con un código estable para la ingesta."""

    code = "EXTRACTION_ERROR"


class UnsupportedDocumentError(ExtractionError):
    code = "UNSUPPORTED_DOCUMENT"


class NoTextExtractedError(ExtractionError):
    code = "NO_EXTRACTABLE_TEXT"


class TooManyPagesError(ExtractionError):
    code = "TOO_MANY_PAGES"


@dataclass(frozen=True, slots=True)
class ExtractedPage:
    page_number: int
    text: str


def _clean(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def normalize_for_search(text: str) -> str:
    """Minúsculas y sin acentos; equivale a lower(unaccent(...)) para el FTS."""
    decomposed = unicodedata.normalize("NFKD", text)
    without_marks = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", without_marks).strip().lower()


def extract_pages(path: Path, mime_type: str, max_pages: int) -> list[ExtractedPage]:
    if mime_type == "application/pdf":
        return _extract_pdf(path, max_pages)
    if mime_type in {"text/plain", "text/markdown"}:
        return _extract_text_file(path)
    if mime_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
        return _extract_docx(path)
    raise UnsupportedDocumentError("Formato no soportado para extracción.")


def _extract_text_file(path: Path) -> list[ExtractedPage]:
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise NoTextExtractedError("El archivo de texto no está en UTF-8.") from exc
    cleaned = _clean(text)
    if not cleaned:
        raise NoTextExtractedError("El archivo no contiene texto.")
    return [ExtractedPage(1, cleaned)]


def _extract_pdf(path: Path, max_pages: int) -> list[ExtractedPage]:
    try:
        reader = PdfReader(str(path))
    except Exception as exc:
        raise UnsupportedDocumentError("El PDF está corrupto o no se puede abrir.") from exc

    if reader.is_encrypted:
        raise UnsupportedDocumentError("Los PDF cifrados no están soportados.")
    if len(reader.pages) > max_pages:
        raise TooManyPagesError(f"El PDF supera el máximo de {max_pages} páginas.")

    pages: list[ExtractedPage] = []
    for index, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        cleaned = _clean(text)
        if cleaned:
            pages.append(ExtractedPage(index, cleaned))

    if not pages:
        raise NoTextExtractedError("El PDF no contiene texto extraíble; no se aplica OCR.")
    return pages


def _extract_docx(path: Path) -> list[ExtractedPage]:
    try:
        document = DocxDocument(str(path))
    except Exception as exc:
        raise UnsupportedDocumentError("El DOCX está corrupto o no se puede abrir.") from exc

    parts = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                parts.append(" | ".join(cells))

    cleaned = _clean("\n\n".join(parts))
    if not cleaned:
        raise NoTextExtractedError("El DOCX no contiene texto.")
    return [ExtractedPage(1, cleaned)]
