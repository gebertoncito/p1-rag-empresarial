from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pytest
from docx import Document as DocxDocument
from pypdf import PdfWriter

from app.modules.documents.extraction import (
    ExtractedPage,
    NoTextExtractedError,
    TooManyPagesError,
    UnsupportedDocumentError,
    extract_pages,
    normalize_for_search,
)


def test_normalize_for_search_removes_case_and_accents() -> None:
    assert normalize_for_search("  Política de DEVOLUCIÓN  ") == "politica de devolucion"


def test_extract_text_file(tmp_path: Path) -> None:
    path = tmp_path / "doc.txt"
    path.write_text("Hola mundo.\n\nSegunda línea.", encoding="utf-8")

    pages = extract_pages(path, "text/plain", max_pages=10)

    assert len(pages) == 1
    assert pages[0].page_number == 1
    assert "Hola mundo" in pages[0].text


def test_extract_markdown_file(tmp_path: Path) -> None:
    path = tmp_path / "doc.md"
    path.write_text("# Título\n\nContenido útil.", encoding="utf-8")

    pages = extract_pages(path, "text/markdown", max_pages=10)

    assert "Título" in pages[0].text


def test_extract_docx_includes_paragraphs_and_tables(tmp_path: Path) -> None:
    path = tmp_path / "doc.docx"
    document = DocxDocument()
    document.add_paragraph("Párrafo de prueba")
    table = document.add_table(rows=1, cols=1)
    table.cell(0, 0).text = "Celda de prueba"
    document.save(str(path))

    pages = extract_pages(
        path,
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        max_pages=10,
    )

    assert "Párrafo de prueba" in pages[0].text
    assert "Celda de prueba" in pages[0].text


def test_pdf_without_text_raises_no_text(tmp_path: Path) -> None:
    path = tmp_path / "blank.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    with path.open("wb") as handle:
        writer.write(handle)

    with pytest.raises(NoTextExtractedError):
        extract_pages(path, "application/pdf", max_pages=10)


def test_pdf_over_page_limit_raises(tmp_path: Path) -> None:
    path = tmp_path / "many.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.add_blank_page(width=200, height=200)
    with path.open("wb") as handle:
        writer.write(handle)

    with pytest.raises(TooManyPagesError):
        extract_pages(path, "application/pdf", max_pages=1)


def test_unsupported_mime_type_raises(tmp_path: Path) -> None:
    path = tmp_path / "doc.bin"
    path.write_bytes(b"\x00\x01")

    with pytest.raises(UnsupportedDocumentError):
        extract_pages(path, "application/octet-stream", max_pages=10)


def test_empty_text_file_raises_no_text(tmp_path: Path) -> None:
    path = tmp_path / "empty.txt"
    path.write_text("   \n\n", encoding="utf-8")

    with pytest.raises(NoTextExtractedError):
        extract_pages(path, "text/plain", max_pages=10)


def test_extracted_page_dataclass() -> None:
    page = ExtractedPage(page_number=3, text="texto")

    assert page.page_number == 3
    assert page.text == "texto"


def test_extract_pdf_from_bytes(tmp_path: Path) -> None:
    path = tmp_path / "blank.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    buffer = BytesIO()
    writer.write(buffer)
    path.write_bytes(buffer.getvalue())

    with pytest.raises(NoTextExtractedError):
        extract_pages(path, "application/pdf", max_pages=5)
