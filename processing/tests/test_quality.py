"""Quality gate tests (run before AI classification)."""

from __future__ import annotations

from contract import PageText, QUALITY_NEEDS_REVIEW, QUALITY_OK, QUALITY_REJECTED
from quality import assess_quality, cross_page_number_reasons, find_question_numbers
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


def test_continuous_numbering_across_pages_is_ok():
    pages = [
        PageText(1, "1. First question with enough words.\n2. Second question.", "pymupdf"),
        PageText(2, "3. Third question with enough words.\n4. Fourth question.", "pymupdf"),
    ]
    qualities = assess_quality(pages, min_chars=10)
    assert [q.quality_status for q in qualities] == [QUALITY_OK, QUALITY_OK]
    assert cross_page_number_reasons(qualities) == {}


def test_cross_page_duplicate_number_needs_review():
    pages = [
        PageText(1, "1. First question with enough words.\n2. Second question.", "pymupdf"),
        PageText(2, "2. Question two repeated from page one.", "pymupdf"),
    ]
    qualities = assess_quality(pages, min_chars=10)
    assert qualities[1].quality_status == QUALITY_NEEDS_REVIEW
    assert "cross_page_duplicate_question_number" in qualities[1].quality_reasons


def test_cross_page_missing_number_needs_review():
    pages = [
        PageText(1, "1. First question with enough words.\n2. Second question.", "pymupdf"),
        PageText(2, "5. Fifth question skips three and four.", "pymupdf"),
    ]
    qualities = assess_quality(pages, min_chars=10)
    assert qualities[1].quality_status == QUALITY_NEEDS_REVIEW
    assert "cross_page_missing_question_number" in qualities[1].quality_reasons


def test_page_with_no_question_numbers_is_flagged():
    pages = [
        PageText(1, "1. First question with enough words.", "pymupdf"),
        PageText(2, "Continuation of the previous question on this page.", "pymupdf"),
        PageText(3, "2. Second question with enough words.", "pymupdf"),
    ]
    qualities = assess_quality(pages, min_chars=10)
    assert "no_question_numbers" in qualities[1].quality_reasons
    assert qualities[1].quality_status == QUALITY_NEEDS_REVIEW
    assert qualities[2].quality_status == QUALITY_OK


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
