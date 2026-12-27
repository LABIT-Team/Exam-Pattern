"""End-to-end local PDF-to-JSON pipeline.

Flow: validate -> extract digital pages -> OCR scanned pages ->
quality gate -> status + JSON result. AWS S3 and Textract are intentionally
not called here; plug them in behind the same interfaces later.
"""

from __future__ import annotations

from dataclasses import replace

from contract import (
    MIN_DIGITAL_CHARS,
    QUALITY_OK,
    QUALITY_REJECTED,
    PaperDetails,
    PageText,
    build_result,
)
from extract import detect_mixed_content_pages, extract_pages, is_digital_page
from ocr import OCREngine, TesseractOCREngine, ocr_page
from quality import assess_quality
from status import (
    STATUS_EXTRACTED,
    STATUS_EXTRACTING,
    STATUS_FAILED,
    STATUS_NEEDS_REVIEW,
    STATUS_OCR,
    STATUS_QUALITY_CHECK,
    STATUS_QUEUED,
    STATUS_VALIDATING,
    StatusTracker,
)
from validate import validate_pdf_bytes


def process_pdf(
    data: bytes,
    paper: PaperDetails | None = None,
    ocr_engine: OCREngine | None = None,
    min_digital_chars: int = MIN_DIGITAL_CHARS,
) -> dict:
    """Turn authorized PDF bytes into page-numbered JSON with quality flags."""
    tracker = StatusTracker()
    validation = validate_pdf_bytes(data)
    tracker.transition(STATUS_VALIDATING)

    paper = paper or PaperDetails(
        paper_id="UNKNOWN", course_code="UNKNOWN", source_type="unknown"
    )
    tracker.transition(STATUS_QUEUED)
    tracker.transition(STATUS_EXTRACTING)

    pages = extract_pages(data)
    scanned_pages = [
        page for page in pages if not is_digital_page(page.text, min_digital_chars)
    ]
    extra_reasons: dict[int, list[str]] = {}
    mixed_pages = detect_mixed_content_pages(data, min_digital_chars=min_digital_chars)
    for page_number in mixed_pages:
        extra_reasons.setdefault(page_number, []).append("mixed_content_page")
    engine = ocr_engine or TesseractOCREngine()

    if scanned_pages:
        tracker.transition(STATUS_OCR)
        if not engine.is_available():
            for page in scanned_pages:
                extra_reasons[page.page_number] = ["ocr_unavailable"]
        else:
            for page in scanned_pages:
                try:
                    ocr_text = ocr_page(data, page.page_number, engine)
                except Exception:
                    extra_reasons[page.page_number] = ["ocr_failed"]
                    continue
                pages[page.page_number - 1] = PageText(
                    page_number=page.page_number, text=ocr_text, method=engine.name
                )

    if not scanned_pages and not mixed_pages:
        source_type = "digital"
    elif len(scanned_pages) == len(pages):
        source_type = "scanned"
    else:
        source_type = "mixed"
    paper = replace(paper, source_type=source_type)

    tracker.transition(STATUS_QUALITY_CHECK)
    qualities = assess_quality(pages, extra_reasons=extra_reasons)
    ocr_used = any(page.method != "pymupdf" for page in pages)

    if all(q.quality_status == QUALITY_REJECTED for q in qualities):
        final_status = STATUS_FAILED
    elif any(q.quality_status != QUALITY_OK for q in qualities):
        final_status = STATUS_NEEDS_REVIEW
    else:
        final_status = STATUS_EXTRACTED
    tracker.transition(final_status)

    methods = ["pymupdf"]
    if ocr_used:
        methods.append(engine.name)

    return build_result(paper, pages, qualities, tracker.current, methods)
