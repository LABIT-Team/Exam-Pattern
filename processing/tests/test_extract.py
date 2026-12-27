"""Page-by-page extraction and scan detection tests."""

from __future__ import annotations

import json

from conftest import fixture_path
from extract import detect_mixed_content_pages, extract_pages, image_coverage_ratio, is_digital_page


def test_digital_extraction_matches_ground_truth_page_by_page():
    expected = json.loads(fixture_path("sample_exam_expected.json").read_text())
    pages = extract_pages(fixture_path("sample_exam_digital.pdf").read_bytes())
    assert [page.page_number for page in pages] == [1, 2, 3]
    for page, truth in zip(pages, expected["pages"]):
        assert page.method == "pymupdf"
        assert page.text == truth["text"]
        assert page.char_count == len(truth["text"])
        assert is_digital_page(page.text)


def test_scanned_pdf_has_no_text_layer():
    pages = extract_pages(fixture_path("sample_exam_scanned.pdf").read_bytes())
    assert [page.page_number for page in pages] == [1, 2, 3]
    assert all(page.text == "" for page in pages)
    assert all(not is_digital_page(page.text) for page in pages)


def test_mixed_pdf_detects_scanned_page():
    pages = extract_pages(fixture_path("sample_exam_mixed.pdf").read_bytes())
    assert [is_digital_page(page.text) for page in pages] == [True, False, True]


def test_mixed_content_page_detected_only_for_digital_pages_with_images():
    assert detect_mixed_content_pages(fixture_path("sample_exam_digital.pdf").read_bytes()) == []
    # Page 2 of the mixed fixture is an image-only scan, handled by OCR, not mixed content.
    assert detect_mixed_content_pages(fixture_path("sample_exam_mixed.pdf").read_bytes()) == []
    assert detect_mixed_content_pages(
        fixture_path("sample_exam_mixed_content.pdf").read_bytes()
    ) == [1]


def test_image_coverage_ratio_measures_embedded_images():
    import pymupdf

    doc = pymupdf.open(fixture_path("sample_exam_mixed_content.pdf"))
    try:
        assert image_coverage_ratio(doc[0]) > 0.10
    finally:
        doc.close()
