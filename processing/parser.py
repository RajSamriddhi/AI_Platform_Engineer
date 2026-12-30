"""Robust multi-format document parser handling PDF, DOCX, TXT, and edge cases."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from docx import Document as DocxDocument
from pypdf import PdfReader
from pypdf.errors import FileNotDecryptedError, PdfReadError

logger = logging.getLogger(__name__)

TEXT_EXTENSIONS = {".txt", ".md", ".csv", ".log"}
SUPPORTED_PDF_MIMES = {"application/pdf"}
SUPPORTED_DOCX_MIMES = {
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
GOOGLE_DOC_MIME = "application/vnd.google-apps.document"


@dataclass
class ParseResult:
    """Outcome of extracting text from a single downloaded document."""

    status: str  # "ok" | "skipped" | "failed"
    text: str = ""
    reason: str = ""
    page_count: int = 0
    encoding: str = ""


def _read_text_with_fallback(path: Path) -> tuple[str, str]:
    raw = path.read_bytes()
    if not raw:
        return "", "empty"
    for enc in ("utf-8", "utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace"), "latin-1-replace"


def _parse_pdf(path: Path) -> ParseResult:
    try:
        reader = PdfReader(str(path))
    except PdfReadError as exc:
        return ParseResult(status="failed", reason=f"corrupt_pdf: {exc}")
    except Exception as exc:  # noqa: BLE001
        return ParseResult(status="failed", reason=f"corrupt_pdf: {exc}")

    if reader.is_encrypted:
        # Try empty password just in case it's only permission-restricted.
        try:
            unlocked = reader.decrypt("")
            if unlocked == 0:
                return ParseResult(status="skipped", reason="encrypted_pdf")
        except Exception:  # noqa: BLE001
            return ParseResult(status="skipped", reason="encrypted_pdf")

    pages_text: list[str] = []
    try:
        for page in reader.pages:
            extracted = page.extract_text() or ""
            if extracted.strip():
                pages_text.append(extracted)
    except FileNotDecryptedError:
        return ParseResult(status="skipped", reason="encrypted_pdf")
    except Exception as exc:  # noqa: BLE001
        return ParseResult(status="failed", reason=f"pdf_extraction_error: {exc}")

    full_text = "\n\n".join(pages_text).strip()
    if not full_text:
        return ParseResult(
            status="skipped",
            reason="scanned_or_no_text",
            page_count=len(reader.pages),
        )

    return ParseResult(status="ok", text=full_text, page_count=len(reader.pages))


def _parse_docx(path: Path) -> ParseResult:
    try:
        doc = DocxDocument(str(path))
    except Exception as exc:  # noqa: BLE001
        return ParseResult(status="failed", reason=f"corrupt_docx: {exc}")

    parts: list[str] = []
    for para in doc.paragraphs:
        if para.text and para.text.strip():
            parts.append(para.text.strip())

    # Preserve table rows as pipe-delimited lines so structured policies remain searchable.
    for table in doc.tables:
        for row in table.rows:
            cells = [cell.text.replace("\n", " ").strip() for cell in row.cells]
            if any(cells):
                parts.append(" | ".join(cells))

    full_text = "\n\n".join(parts).strip()
    if not full_text:
        return ParseResult(status="skipped", reason="empty_file")

    return ParseResult(status="ok", text=full_text)


def _parse_txt(path: Path) -> ParseResult:
    text, encoding = _read_text_with_fallback(path)
    if not text.strip():
        return ParseResult(status="skipped", reason="empty_file", encoding=encoding)
    return ParseResult(status="ok", text=text, encoding=encoding)


def parse_document(file_path: str, mime_type: str = "", file_name: str = "") -> ParseResult:
    """Extract plain text from PDF, DOCX, TXT, or exported Google Docs."""
    path = Path(file_path)
    if not path.exists():
        return ParseResult(status="failed", reason="file_not_found")

    if path.stat().st_size == 0:
        return ParseResult(status="skipped", reason="empty_file")

    ext = path.suffix.lower() or Path(file_name).suffix.lower()

    if mime_type in SUPPORTED_PDF_MIMES or ext == ".pdf":
        return _parse_pdf(path)

    if mime_type in SUPPORTED_DOCX_MIMES or ext == ".docx":
        return _parse_docx(path)

    if mime_type.startswith("text/") or mime_type == GOOGLE_DOC_MIME or ext in TEXT_EXTENSIONS:
        return _parse_txt(path)

    return ParseResult(status="skipped", reason=f"unsupported_mime_type: {mime_type or ext or 'unknown'}")
