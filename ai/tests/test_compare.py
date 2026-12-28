"""Tests for method comparison and error counting."""

from __future__ import annotations

from compare import (
    compare_methods,
    count_broken_question_numbers,
    count_missing_lines,
    count_wrong_characters,
    score_page,
)


def test_perfect_match_has_zero_errors():
    text = "1. Explain test coverage.\n2. Define branch coverage."
    chars = count_wrong_characters(text, text)
    lines = count_missing_lines(text, text)
    numbers = count_broken_question_numbers(text, text)
    assert chars["wrong_characters"] == 0
    assert chars["cer"] == 0.0
    assert lines["missing_count"] == 0
    assert not numbers["broken"]


def test_wrong_characters_and_cer():
    metrics = count_wrong_characters("abcdef", "abXdef")
    assert metrics["wrong_characters"] == 1
    assert metrics["cer"] == round(1 / 6, 4)


def test_missing_lines_detected():
    reference = "1. First line.\n2. Second line.\n3. Third line."
    candidate = "1. First line.\n3. Third line."
    result = count_missing_lines(reference, candidate)
    assert result["missing_count"] == 1
    assert result["missing_lines"] == ["2. Second line."]
    assert result["matched_lines"] == 2


def test_broken_question_numbers_detected():
    reference = "1. A.\n2. B.\n3. C."
    candidate = "1. A.\n3. B.\n3. C."
    result = count_broken_question_numbers(reference, candidate)
    assert result["broken"] is True
    assert result["missing_numbers"] == [2]
    assert result["extra_numbers"] == []


def test_out_of_order_question_numbers_detected():
    result = count_broken_question_numbers("1. A.\n2. B.", "2. B.\n1. A.")
    assert result["out_of_order"] is True
    assert result["broken"] is True


def test_compare_methods_flags_bad_page():
    reference = {1: "1. Explain test coverage.\n2. Define branch coverage."}
    candidates = {
        "pymupdf": reference,
        "weak_ocr": {1: "1. Expla1n test coverage."},
    }
    report = compare_methods(reference, candidates, cer_threshold=0.10)
    assert report["methods"]["pymupdf"]["totals"]["flagged_pages"] == []
    assert report["methods"]["weak_ocr"]["totals"]["wrong_characters"] > 0
    assert report["methods"]["weak_ocr"]["totals"]["missing_lines"] == 1
    assert report["methods"]["weak_ocr"]["totals"]["flagged_pages"] == [1]
    flags = report["methods"]["weak_ocr"]["pages"][1]["flags"]
    assert "high_cer" in flags
    assert "missing_lines" in flags


def test_score_page_empty_output_flagged():
    scored = score_page("1. Some question text here.", "")
    assert "empty_output" in scored["flags"]
    assert scored["low_quality"] is True
