"""Provisional bridge from Role 3 extraction v1 to Role 4 document v0.1.

The backend supplies the authorized course mapping and synthetic provenance.
The source extraction remains with its owner. This bridge performs no
classification, publication, database writes, network calls or OCR repair.
"""
from __future__ import annotations

VALID_STATUSES = {"extracted", "needs_review", "failed"}
VALID_QUALITY = {"ok", "needs_review", "rejected"}
VALID_SOURCE_TYPES = {"digital", "scanned", "mixed", "unknown"}
# Match the current AI Lambda event limits. Do not silently truncate a paper.
AI_MAX_PAGES = 20
AI_MAX_TEXT_CHARS = 64_000


def _nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def _strings(value):
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def prepare_document(extraction, *, expected_course_code, course_id, is_mock):
    """Return a document only when the complete extraction is ready.

    A paper requiring quality review stays intact upstream. Deferring it
    avoids joining questions across removed or corrupted pages. Partial-page
    classification can be evaluated after team agreement.
    """
    if not _nonempty(expected_course_code) or not _nonempty(course_id):
        raise ValueError("An explicit authorized course mapping is required.")
    if type(is_mock) is not bool:
        raise ValueError("Synthetic provenance must be explicit.")
    if not isinstance(extraction, dict) or extraction.get("schema_version") != "1.0":
        raise ValueError("Expected extraction schema version 1.0.")
    paper = extraction.get("paper")
    if not isinstance(paper, dict) or not _nonempty(paper.get("paper_id")):
        raise ValueError("Expected a valid paper identity.")
    if paper.get("course_code") != expected_course_code:
        raise ValueError("Extraction course differs from the authorized mapping.")
    if not isinstance(paper.get("source_type"), str) or paper["source_type"] not in VALID_SOURCE_TYPES:
        raise ValueError("Unexpected extraction source type.")
    status = extraction.get("status")
    if not isinstance(status, str) or status not in VALID_STATUSES or not _strings(extraction.get("methods")):
        raise ValueError("Invalid extraction status or methods.")
    pages = extraction.get("pages")
    summary = extraction.get("summary")
    if not isinstance(pages, list) or not isinstance(summary, dict):
        raise ValueError("Extraction pages and summary are required.")
    numbers, blocked, normalized = [], [], []
    counts = dict(ok_pages=0, needs_review_pages=0, rejected_pages=0, ocr_pages=0)
    for page in pages:
        if not isinstance(page, dict):
            raise ValueError("Invalid extraction page.")
        number = page.get("page_number")
        if type(number) is not int or number < 1 or number in numbers:
            raise ValueError("Page identifiers must be unique positive integers.")
        numbers.append(number)
        text, method, quality = page.get("text"), page.get("method"), page.get("quality_status")
        if (not isinstance(text, str) or not _nonempty(method)
                or not isinstance(quality, str) or quality not in VALID_QUALITY):
            raise ValueError("Page text, method and quality status are required.")
        reasons = page.get("quality_reasons")
        q_numbers = page.get("question_numbers")
        if (not _strings(reasons) or not isinstance(q_numbers, list)
                or any(type(n) is not int for n in q_numbers)):
            raise ValueError("Page quality metadata is invalid.")
        for field in ("char_count", "line_count"):
            if type(page.get(field)) is not int or page[field] < 0:
                raise ValueError("Page text counts must be nonnegative integers.")
        counts[quality + "_pages"] += 1
        counts["ocr_pages"] += method != "pymupdf"
        if quality != "ok":
            blocked.append({"page_number": number, "quality_status": quality,
                            "quality_reasons": list(reasons)})
        normalized.append({"page_number": number, "text": text})
    expected_summary = {"page_count": len(pages), **counts}
    if any(type(summary.get(k)) is not int or summary[k] != v for k, v in expected_summary.items()):
        raise ValueError("Extraction summary does not match its page records.")

    reasons = []
    if status != "extracted":
        reasons.append("upstream_" + status)
    if blocked:
        reasons.append("page_quality_review")
    if any(not p["text"].strip() for p in normalized):
        reasons.append("empty_page_text")
    if not pages:
        reasons.append("no_extracted_pages")
    if numbers != list(range(1, len(pages) + 1)):
        reasons.append("missing_or_unordered_pages")
    if len(pages) > AI_MAX_PAGES:
        reasons.append("exceeds_current_ai_page_limit")
    if sum(len(p["text"]) for p in normalized) > AI_MAX_TEXT_CHARS:
        reasons.append("exceeds_current_ai_text_limit")

    ready = not reasons
    return {
        "ready": ready,
        "extraction_status": status,
        "paper_id": paper["paper_id"],
        "course_id": course_id,
        "source_page_count": len(pages),
        "blocked_pages": blocked,
        "reasons": reasons,
        "document": {
            "paper_id": paper["paper_id"], "course_id": course_id,
            "is_mock": is_mock, "pages": normalized,
        } if ready else None,
    }
