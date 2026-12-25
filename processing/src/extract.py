"""Page-by-page digital PDF extraction with PyMuPDF 2."""

from __future__ import annotations

import pymupdf

from contract import MIN_DIGITAL_CHARS, PageText


def extract_pages(data: bytes) -> list[PageText]:
    """Extract one text entry per page, with 1-based page numbers."""
    doc = pymupdf.open(stream=data, filetype="pdf")
    try:
        return [
            PageText(
                page_number=index + 1,
                text=page.get_text("text").strip(),
                method="pymupdf",
            )
            for index, page in enumerate(doc)
        ]
    finally:
        doc.close()


def is_digital_page(text: str, min_chars: int = MIN_DIGITAL_CHARS) -> bool:
    """True when a page has enough readable text to skip OCR."""
    stripped = text.strip()
    if len(stripped) < min_chars:
        return False
    usable = sum(char.isalnum() for char in stripped)
    return usable / len(stripped) >= 0.5
