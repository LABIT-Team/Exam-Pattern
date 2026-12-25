"""Upload type, size and PDF integrity checks."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pymupdf

from contract import MAX_FILE_BYTES, MAX_PAGES

PDF_MAGIC = b"%PDF-"


class ValidationError(ValueError):
    """Raised when an uploaded file fails validation."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class ValidationResult:
    size_bytes: int
    page_count: int


def validate_pdf_bytes(
    data: bytes,
    max_bytes: int = MAX_FILE_BYTES,
    max_pages: int = MAX_PAGES,
) -> ValidationResult:
    """Validate raw upload bytes before any extraction runs.

    Checks size, PDF magic header (within the first 1024 bytes), readability,
    password protection and page count.
    """
    if not data:
        raise ValidationError("empty_file", "Uploaded file is empty.")
    if len(data) > max_bytes:
        raise ValidationError(
            "file_too_large",
            f"File is {len(data)} bytes; maximum allowed is {max_bytes} bytes.",
        )
    if PDF_MAGIC not in data[:1024]:
        raise ValidationError("invalid_type", "File does not have a PDF header.")

    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise ValidationError("corrupt_pdf", f"PDF could not be opened: {exc}") from exc

    try:
        if doc.needs_pass:
            raise ValidationError("encrypted_pdf", "Password-protected PDFs are not supported.")
        page_count = len(doc)
        if page_count == 0:
            raise ValidationError("empty_pdf", "PDF contains no pages.")
        if page_count > max_pages:
            raise ValidationError(
                "too_many_pages",
                f"PDF has {page_count} pages; maximum allowed is {max_pages}.",
            )
        return ValidationResult(size_bytes=len(data), page_count=page_count)
    finally:
        doc.close()


def validate_pdf_file(path: Path | str, **kwargs: int) -> ValidationResult:
    """Read a local file and validate it."""
    return validate_pdf_bytes(Path(path).read_bytes(), **kwargs)
