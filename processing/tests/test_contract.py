"""Extraction JSON v1 contract conformance for Backend and AI Engineering.

Validates pipeline output against contracts/schemas/extraction_result.v1.schema.json
and checks the invariants relied on by the AI extraction adapter: sequential
page numbers, consistent summary counts, and rich per-page quality metadata.
"""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from conftest import FakeOCREngine, fixture_path
from contract import PaperDetails
from pipeline import process_pdf

SCHEMA_PATH = (
    Path(__file__).resolve().parent.parent.parent
    / "contracts"
    / "schemas"
    / "extraction_result.v1.schema.json"
)
VALIDATOR = jsonschema.Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8")))


def assert_conforms(result: dict) -> None:
    errors = sorted(VALIDATOR.iter_errors(result), key=lambda error: list(error.path))
    assert not errors, [error.message for error in errors]

    assert result["schema_version"] == "1.0"
    assert result["paper"]["source_type"] in {"digital", "scanned", "mixed", "unknown"}
    assert result["status"] in {"extracted", "needs_review", "failed"}
    assert isinstance(result["methods"], list)
    assert all(isinstance(method, str) for method in result["methods"])

    pages = result["pages"]
    assert [page["page_number"] for page in pages] == list(range(1, len(pages) + 1))
    counts = {"ok": 0, "needs_review": 0, "rejected": 0}
    ocr_pages = 0
    for page in pages:
        assert page["char_count"] == len(page["text"].strip())
        assert page["line_count"] == len(
            [line for line in page["text"].splitlines() if line.strip()]
        )
        assert isinstance(page["quality_reasons"], list)
        assert all(isinstance(reason, str) for reason in page["quality_reasons"])
        assert all(
            type(number) is int for number in page["question_numbers"]
        )
        counts[page["quality_status"]] += 1
        ocr_pages += page["method"] != "pymupdf"

    assert result["summary"] == {
        "page_count": len(pages),
        "ok_pages": counts["ok"],
        "needs_review_pages": counts["needs_review"],
        "rejected_pages": counts["rejected"],
        "ocr_pages": ocr_pages,
    }


def expected_pages() -> dict[int, str]:
    data = json.loads(fixture_path("sample_exam_expected.json").read_text(encoding="utf-8"))
    return {page["page_number"]: page["text"] for page in data["pages"]}


@pytest.mark.parametrize(
    "filename,use_ocr",
    [
        ("sample_exam_digital.pdf", False),
        ("sample_exam_scanned.pdf", True),
        ("sample_exam_mixed.pdf", True),
        ("sample_exam_empty.pdf", False),
        ("sample_exam_broken_numbers.pdf", False),
        ("sample_exam_cross_page_numbers.pdf", False),
        ("sample_exam_mixed_content.pdf", False),
    ],
)
def test_all_fixture_results_match_extraction_v1_contract(filename: str, use_ocr: bool):
    kwargs = {"ocr_engine": FakeOCREngine(pages=expected_pages())} if use_ocr else {}
    result = process_pdf(
        fixture_path(filename).read_bytes(),
        paper=PaperDetails(paper_id="P001", course_code="SYN101"),
        **kwargs,
    )
    assert_conforms(result)


def test_paper_status_gates_what_ai_may_classify():
    """Held-back papers must not contain ok pages with incomplete text."""
    for filename in (
        "sample_exam_cross_page_numbers.pdf",
        "sample_exam_mixed_content.pdf",
        "sample_exam_empty.pdf",
    ):
        result = process_pdf(fixture_path(filename).read_bytes())
        assert_conforms(result)
        assert result["status"] in ("needs_review", "failed")
        assert any(
            page["quality_status"] != "ok" for page in result["pages"]
        )
