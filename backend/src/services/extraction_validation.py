"""Validation for extraction_result.v1 contract (Member 3 -> Backend).

This module validates the authoritative extraction contract without adding
external dependencies. It is intentionally strict about required fields and
known invariants, and preserves unknown fields by returning a deep-copied
normalized payload.

Contract source of truth:
- contracts/schemas/extraction_result.v1.schema.json (origin/data-processing)
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from common.errors import ValidationError


ALLOWED_EXTRACTION_STATUSES = {"extracted", "needs_review", "failed"}
ALLOWED_SOURCE_TYPES = {"digital", "scanned", "mixed", "unknown"}
ALLOWED_PAGE_QUALITY_STATUSES = {"ok", "needs_review", "rejected"}
REQUIRED_TOP_LEVEL_FIELDS = ("schema_version", "paper", "status", "methods", "pages", "summary")
REQUIRED_PAPER_FIELDS = ("paper_id", "course_code", "source_type")
REQUIRED_PAGE_FIELDS = (
    "page_number",
    "text",
    "method",
    "char_count",
    "line_count",
    "quality_status",
    "quality_reasons",
    "question_numbers",
)
REQUIRED_SUMMARY_FIELDS = (
    "page_count",
    "ok_pages",
    "needs_review_pages",
    "rejected_pages",
    "ocr_pages",
)


def _err(message: str) -> ValidationError:
    return ValidationError(message)


def _require_dict(value: Any, field_name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _err(f"{field_name} must be an object")
    return value


def _require_list(value: Any, field_name: str) -> list[Any]:
    if not isinstance(value, list):
        raise _err(f"{field_name} must be a list")
    return value


def _require_string(value: Any, field_name: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise _err(f"{field_name} must be a string")
    if not allow_empty and not value.strip():
        raise _err(f"{field_name} must be a non-empty string")
    return value


def _require_int(value: Any, field_name: str, *, minimum: int | None = None) -> int:
    # bool is a subclass of int; reject it to avoid silent schema drift.
    if isinstance(value, bool) or not isinstance(value, int):
        raise _err(f"{field_name} must be an integer")
    if minimum is not None and value < minimum:
        raise _err(f"{field_name} must be >= {minimum}")
    return value


def _validate_paper(paper: Any) -> dict[str, Any]:
    paper_obj = _require_dict(paper, "paper")
    for field in REQUIRED_PAPER_FIELDS:
        if field not in paper_obj:
            raise _err(f"paper.{field} is required")

    _require_string(paper_obj.get("paper_id"), "paper.paper_id")
    _require_string(paper_obj.get("course_code"), "paper.course_code")
    source_type = _require_string(paper_obj.get("source_type"), "paper.source_type")
    if source_type not in ALLOWED_SOURCE_TYPES:
        raise _err("paper.source_type must be one of: digital, scanned, mixed, unknown")

    # Optional nullable string fields.
    for field in ("term", "exam_type", "authorized_by"):
        if field in paper_obj and paper_obj[field] is not None:
            _require_string(paper_obj[field], f"paper.{field}")
    if "language" in paper_obj and paper_obj["language"] is not None:
        # Schema states string; empty language is not useful but schema allows string.
        _require_string(paper_obj["language"], "paper.language", allow_empty=False)
    return paper_obj


def _validate_page(page: Any, index: int) -> dict[str, Any]:
    page_obj = _require_dict(page, f"pages[{index}]")
    for field in REQUIRED_PAGE_FIELDS:
        if field not in page_obj:
            raise _err(f"pages[{index}].{field} is required")

    page_number = _require_int(page_obj.get("page_number"), f"pages[{index}].page_number", minimum=1)
    text = _require_string(page_obj.get("text"), f"pages[{index}].text", allow_empty=True)
    _require_string(page_obj.get("method"), f"pages[{index}].method")
    char_count = _require_int(page_obj.get("char_count"), f"pages[{index}].char_count", minimum=0)
    line_count = _require_int(page_obj.get("line_count"), f"pages[{index}].line_count", minimum=0)

    quality_status = _require_string(page_obj.get("quality_status"), f"pages[{index}].quality_status")
    if quality_status not in ALLOWED_PAGE_QUALITY_STATUSES:
        raise _err("page.quality_status must be one of: ok, needs_review, rejected")

    quality_reasons = _require_list(page_obj.get("quality_reasons"), f"pages[{index}].quality_reasons")
    for i, reason in enumerate(quality_reasons):
        _require_string(reason, f"pages[{index}].quality_reasons[{i}]")

    question_numbers = _require_list(page_obj.get("question_numbers"), f"pages[{index}].question_numbers")
    for i, qn in enumerate(question_numbers):
        _require_int(qn, f"pages[{index}].question_numbers[{i}]")

    # Invariants stated by contract README/CI.
    if char_count != len(text):
        raise _err(f"pages[{index}].char_count must match text length")
    expected_line_count = 0 if text == "" else len(text.splitlines())
    if line_count != expected_line_count:
        raise _err(f"pages[{index}].line_count must match text line count")

    # Keep page_number local for sequence validation by caller.
    _ = page_number
    return page_obj


def _validate_summary(summary: Any) -> dict[str, Any]:
    summary_obj = _require_dict(summary, "summary")
    for field in REQUIRED_SUMMARY_FIELDS:
        if field not in summary_obj:
            raise _err(f"summary.{field} is required")
    for field in REQUIRED_SUMMARY_FIELDS:
        _require_int(summary_obj.get(field), f"summary.{field}", minimum=0)
    return summary_obj


def validate_extraction_result(payload: Any) -> dict[str, Any]:
    """Validate an extraction_result.v1 payload and return a normalized deep copy.

    Raises ValidationError when the payload does not conform to the contract.
    """
    result = _require_dict(payload, "Extraction result")
    for field in REQUIRED_TOP_LEVEL_FIELDS:
        if field not in result:
            raise _err(f"{field} is required")

    schema_version = result.get("schema_version")
    if schema_version != "1.0":
        raise _err("schema_version must be '1.0'")

    _validate_paper(result.get("paper"))

    status = _require_string(result.get("status"), "status")
    if status not in ALLOWED_EXTRACTION_STATUSES:
        raise _err("status must be one of: extracted, needs_review, failed")

    methods = _require_list(result.get("methods"), "methods")
    for i, method in enumerate(methods):
        _require_string(method, f"methods[{i}]")

    pages = _require_list(result.get("pages"), "pages")
    seen_page_numbers: set[int] = set()
    for index, page in enumerate(pages):
        page_obj = _validate_page(page, index)
        page_number = page_obj["page_number"]
        expected = index + 1
        if page_number != expected:
            raise _err("pages must be sequential 1-based by page_number")
        if page_number in seen_page_numbers:
            raise _err("pages must not contain duplicate page_number values")
        seen_page_numbers.add(page_number)

    summary = _validate_summary(result.get("summary"))
    page_count = len(pages)
    ok_pages = sum(1 for p in pages if p.get("quality_status") == "ok")
    needs_review_pages = sum(1 for p in pages if p.get("quality_status") == "needs_review")
    rejected_pages = sum(1 for p in pages if p.get("quality_status") == "rejected")

    if summary["page_count"] != page_count:
        raise _err("summary.page_count must match pages length")
    if summary["ok_pages"] != ok_pages:
        raise _err("summary.ok_pages must match page quality_status counts")
    if summary["needs_review_pages"] != needs_review_pages:
        raise _err("summary.needs_review_pages must match page quality_status counts")
    if summary["rejected_pages"] != rejected_pages:
        raise _err("summary.rejected_pages must match page quality_status counts")
    if summary["ok_pages"] + summary["needs_review_pages"] + summary["rejected_pages"] != page_count:
        raise _err("summary page status counts must equal page_count")
    if summary["ocr_pages"] > page_count:
        raise _err("summary.ocr_pages must not exceed page_count")

    # Preserve original payload (including unknown fields) as draft data.
    return deepcopy(result)
