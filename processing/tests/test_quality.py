"""Quality gate tests (run before AI classification)."""

from __future__ import annotations

from contract import PageText, QUALITY_NEEDS_REVIEW, QUALITY_OK, QUALITY_REJECTED
from quality import assess_quality, find_question_numbers
from status import InvalidStatusTransition, StatusTracker
from status import STATUS_EXTRACTED, STATUS_FAILED, STATUS_OCR, STATUS_UPLOADED


def test_good_page_is_ok():
    pages = [PageText(1, "1. Explain test coverage.\n2. Define branch coverage.", "pymupdf")]
    qualities = assess_quality(pages, min_chars=10)
    assert qualities[0].quality_status == QUALITY_OK
    assert qualities[0].question_numbers == [1, 2]
    assert qualities[0].quality_reasons == []


def test_empty_page_is_rejected():
    pages = [PageText(1, "", "pymupdf")]
    qualities = assess_quality(pages)
    assert qualities[0].quality_status == QUALITY_REJECTED
    assert "empty_page" in qualities[0].quality_reasons


def test_low_text_needs_review():
    pages = [PageText(1, "1. Short", "pymupdf")]
    qualities = assess_quality(pages)
    assert qualities[0].quality_status == QUALITY_NEEDS_REVIEW
    assert "low_text" in qualities[0].quality_reasons


def test_garbled_page_is_rejected():
    pages = [PageText(1, "\ufffd" * 40 + " unreadable scan output here", "tesseract")]
    qualities = assess_quality(pages)
    assert qualities[0].quality_status == QUALITY_REJECTED
    assert "garbled_text" in qualities[0].quality_reasons


def test_broken_question_numbers_flagged():
    pages = [PageText(1, "1. First.\n3. Third.\n3. Duplicate.", "pymupdf")]
    qualities = assess_quality(pages)
    assert qualities[0].quality_status == QUALITY_NEEDS_REVIEW
    assert set(qualities[0].quality_reasons) == {
        "missing_question_number",
        "duplicate_question_number",
    }


def test_question_regex_ignores_page_footers_and_code():
    text = "Page 1 of 3\ntotal = 0\nfor i in range(1, 5):\nQ7: Answer this."
    assert find_question_numbers(text) == [7]


def test_extra_reasons_propagate():
    pages = [PageText(1, "1. A full sentence about software testing.", "pymupdf")]
    qualities = assess_quality(pages, extra_reasons={1: ["ocr_unavailable"]})
    assert qualities[0].quality_status == QUALITY_NEEDS_REVIEW
    assert "ocr_unavailable" in qualities[0].quality_reasons


def test_status_transitions():
    tracker = StatusTracker()
    tracker.transition("validating")
    tracker.transition("queued")
    tracker.transition("extracting")
    tracker.transition(STATUS_OCR)
    tracker.transition("quality_check")
    tracker.transition(STATUS_EXTRACTED)
    assert tracker.history == [
        STATUS_UPLOADED,
        "validating",
        "queued",
        "extracting",
        STATUS_OCR,
        "quality_check",
        STATUS_EXTRACTED,
    ]
    try:
        tracker.transition(STATUS_FAILED)
    except InvalidStatusTransition:
        pass
    else:
        raise AssertionError("Terminal status should not allow further transitions")
