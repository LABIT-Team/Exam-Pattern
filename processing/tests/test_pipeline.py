"""End-to-end pipeline tests: digital, scanned, mixed, invalid inputs."""

from __future__ import annotations

import json

import pytest

from conftest import FakeOCREngine, fixture_path
from contract import PaperDetails
from pipeline import process_pdf
from validate import ValidationError


def expected_pages() -> dict[int, str]:
    data = json.loads(fixture_path("sample_exam_expected.json").read_text())
    return {page["page_number"]: page["text"] for page in data["pages"]}


def test_digital_pdf_to_json():
    result = process_pdf(
        fixture_path("sample_exam_digital.pdf").read_bytes(),
        paper=PaperDetails(paper_id="P001", course_code="SYN101"),
    )
    assert result["status"] == "extracted"
    assert result["paper"]["source_type"] == "digital"
    assert result["methods"] == ["pymupdf"]
    assert result["summary"] == {
        "page_count": 3,
        "ok_pages": 3,
        "needs_review_pages": 0,
        "rejected_pages": 0,
        "ocr_pages": 0,
    }
    assert [page["page_number"] for page in result["pages"]] == [1, 2, 3]
    for page in result["pages"]:
        assert page["text"] == expected_pages()[page["page_number"]]
        assert page["quality_status"] == "ok"
        assert page["quality_reasons"] == []


def test_scanned_pdf_with_fake_ocr():
    engine = FakeOCREngine(pages=expected_pages())
    result = process_pdf(
        fixture_path("sample_exam_scanned.pdf").read_bytes(),
        paper=PaperDetails(paper_id="P001", course_code="SYN101"),
        ocr_engine=engine,
    )
    assert result["status"] == "extracted"
    assert result["paper"]["source_type"] == "scanned"
    assert result["methods"] == ["pymupdf", engine.name]
    assert result["summary"]["ocr_pages"] == 3
    assert engine.calls == [1, 2, 3]
    for page in result["pages"]:
        assert page["method"] == engine.name
        assert page["text"] == expected_pages()[page["page_number"]]
        assert page["quality_status"] == "ok"


def test_scanned_pdf_without_ocr_is_flagged():
    engine = FakeOCREngine(available=False)
    result = process_pdf(
        fixture_path("sample_exam_scanned.pdf").read_bytes(), ocr_engine=engine
    )
    assert result["status"] == "failed"
    assert result["summary"]["rejected_pages"] == 3
    assert all("ocr_unavailable" in p["quality_reasons"] for p in result["pages"])


def test_mixed_pdf_uses_ocr_only_for_scanned_page():
    engine = FakeOCREngine(pages=expected_pages())
    result = process_pdf(
        fixture_path("sample_exam_mixed.pdf").read_bytes(), ocr_engine=engine
    )
    assert result["status"] == "extracted"
    assert result["paper"]["source_type"] == "mixed"
    assert result["summary"]["ocr_pages"] == 1
    assert engine.calls == [2]
    assert [p["method"] for p in result["pages"]] == [
        "pymupdf",
        engine.name,
        "pymupdf",
    ]


def test_blank_page_pdf_is_rejected_by_quality_gate():
    result = process_pdf(fixture_path("sample_exam_empty.pdf").read_bytes())
    assert result["status"] == "failed"
    assert result["pages"][0]["quality_status"] == "rejected"
    assert "empty_page" in result["pages"][0]["quality_reasons"]


def test_broken_numbering_pdf_needs_review():
    result = process_pdf(fixture_path("sample_exam_broken_numbers.pdf").read_bytes())
    assert result["status"] == "needs_review"
    assert "missing_question_number" in result["pages"][0]["quality_reasons"]
    assert "duplicate_question_number" in result["pages"][0]["quality_reasons"]


def test_cross_page_numbering_pdf_needs_review():
    result = process_pdf(fixture_path("sample_exam_cross_page_numbers.pdf").read_bytes())
    assert result["status"] == "needs_review"
    assert result["pages"][0]["quality_status"] == "ok"
    assert "cross_page_duplicate_question_number" in result["pages"][1]["quality_reasons"]
    assert "cross_page_missing_question_number" in result["pages"][2]["quality_reasons"]
    assert result["pages"][1]["quality_status"] == "needs_review"
    assert result["pages"][2]["quality_status"] == "needs_review"


def test_mixed_content_page_is_held_back_from_classification():
    result = process_pdf(fixture_path("sample_exam_mixed_content.pdf").read_bytes())
    assert result["status"] == "needs_review"
    assert result["paper"]["source_type"] == "mixed"
    assert result["summary"]["ok_pages"] == 0
    assert result["summary"]["needs_review_pages"] == 1
    assert "mixed_content_page" in result["pages"][0]["quality_reasons"]
    assert [p["quality_status"] for p in result["pages"] if p["quality_status"] == "ok"] == []


def test_corrupt_pdf_raises_validation_error():
    with pytest.raises(ValidationError) as exc:
        process_pdf(fixture_path("sample_exam_corrupt.pdf").read_bytes())
    assert exc.value.code == "corrupt_pdf"


def test_real_tesseract_on_scanned_fixture():
    """Integration test; skipped until the tesseract binary is installed."""
    import shutil

    from ocr import ensure_local_tesseract_on_path

    ensure_local_tesseract_on_path()
    if shutil.which("tesseract") is None:
        pytest.skip("tesseract binary is not installed")
    result = process_pdf(fixture_path("sample_exam_scanned.pdf").read_bytes())
    assert result["summary"]["ocr_pages"] == 3
    assert result["status"] in ("extracted", "needs_review")
    assert all(page["char_count"] > 0 for page in result["pages"])
