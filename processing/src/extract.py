"""Page-by-page digital PDF extraction with PyMuPDF 2."""

from __future__ import annotations

import pymupdf

from contract import MIN_DIGITAL_CHARS, PageText

# Fraction of a page covered by image blocks before a digital page is treated
# as mixed content (digital text + unreadable image text).
MIXED_CONTENT_IMAGE_RATIO = 0.10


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


def image_coverage_ratio(page: pymupdf.Page) -> float:
    """Fraction of the page area occupied by embedded image blocks."""
    page_area = page.rect.width * page.rect.height
    if page_area <= 0:
        return 0.0
    covered = 0.0
    for block in page.get_text("dict")["blocks"]:
        if block["type"] != 1:  # 1 == image block
            continue
        rect = pymupdf.Rect(block["bbox"]) & page.rect
        if not rect.is_empty:
            covered += rect.get_area()
    return min(covered / page_area, 1.0)


def has_mixed_content(
    page: pymupdf.Page,
    text: str,
    *,
    min_image_ratio: float = MIXED_CONTENT_IMAGE_RATIO,
    min_digital_chars: int = MIN_DIGITAL_CHARS,
) -> bool:
    """True when a page takes the digital path but also embeds substantial images.

    A digital text layer plus image content (e.g. a scanned insert or a
    screenshot of a question) means the extracted text is likely incomplete.
    Such pages must be held back from AI classification.
    """
    if not is_digital_page(text, min_digital_chars):
        return False  # Pure image pages are handled by the OCR path instead.
    return image_coverage_ratio(page) >= min_image_ratio


def detect_mixed_content_pages(
    data: bytes,
    *,
    min_digital_chars: int = MIN_DIGITAL_CHARS,
    min_image_ratio: float = MIXED_CONTENT_IMAGE_RATIO,
) -> list[int]:
    """Return 1-based page numbers with digital text plus significant images."""
    doc = pymupdf.open(stream=data, filetype="pdf")
    try:
        return [
            index + 1
            for index, page in enumerate(doc)
            if has_mixed_content(
                page,
                page.get_text("text").strip(),
                min_image_ratio=min_image_ratio,
                min_digital_chars=min_digital_chars,
            )
        ]
    finally:
        doc.close()
