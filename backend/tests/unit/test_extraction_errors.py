from __future__ import annotations

from pathlib import Path

import pytest
from docx import Document as DocxDocument
from pypdf import PdfWriter

from app.modules.documents.extraction import (
    NoTextExtractedError,
    UnsupportedDocumentError,
    extract_pages,
)


def test_text_file_must_be_utf8(tmp_path: Path) -> None:
    path = tmp_path / "latin1.txt"
    path.write_bytes("año".encode("latin-1"))

    with pytest.raises(NoTextExtractedError):
        extract_pages(path, "text/plain", max_pages=10)


def test_corrupt_pdf_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "corrupto.pdf"
    path.write_bytes(b"%PDF-1.4 basura sin estructura")

    with pytest.raises(UnsupportedDocumentError):
        extract_pages(path, "application/pdf", max_pages=10)


def test_encrypted_pdf_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "cifrado.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.encrypt("secreto")
    with path.open("wb") as handle:
        writer.write(handle)

    with pytest.raises(UnsupportedDocumentError):
        extract_pages(path, "application/pdf", max_pages=10)


def test_corrupt_docx_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "corrupto.docx"
    path.write_bytes(b"no es un zip valido")

    with pytest.raises(UnsupportedDocumentError):
        extract_pages(
            path,
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            max_pages=10,
        )


def test_empty_docx_has_no_text(tmp_path: Path) -> None:
    path = tmp_path / "vacio.docx"
    DocxDocument().save(path)

    with pytest.raises(NoTextExtractedError):
        extract_pages(
            path,
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            max_pages=10,
        )
