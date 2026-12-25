"""Upload validation tests: valid, empty, corrupt, wrong type, oversize, too many pages."""

from __future__ import annotations

import pytest

from validate import ValidationError, validate_pdf_bytes, validate_pdf_file
from conftest import fixture_path


def test_valid_digital_pdf():
    result = validate_pdf_file(fixture_path("sample_exam_digital.pdf"))
    assert result.page_count == 3
    assert result.size_bytes > 0


def test_empty_upload():
    with pytest.raises(ValidationError) as exc:
        validate_pdf_bytes(b"")
    assert exc.value.code == "empty_file"


def test_wrong_file_type():
    with pytest.raises(ValidationError) as exc:
        validate_pdf_bytes(b"Hello, this is plain text, not a PDF.")
    assert exc.value.code == "invalid_type"


def test_corrupt_pdf():
    with pytest.raises(ValidationError) as exc:
        validate_pdf_file(fixture_path("sample_exam_corrupt.pdf"))
    assert exc.value.code == "corrupt_pdf"


def test_blank_page_pdf_passes_validation():
    # A blank page is a valid PDF; the quality gate rejects it later.
    result = validate_pdf_file(fixture_path("sample_exam_empty.pdf"))
    assert result.page_count == 1


def test_zero_page_pdf():
    with pytest.raises(ValidationError) as exc:
        validate_pdf_file(fixture_path("sample_exam_zero_pages.pdf"))
    assert exc.value.code == "empty_pdf"


def test_file_too_large():
    data = fixture_path("sample_exam_digital.pdf").read_bytes()
    with pytest.raises(ValidationError) as exc:
        validate_pdf_bytes(data, max_bytes=len(data) - 1)
    assert exc.value.code == "file_too_large"


def test_too_many_pages():
    data = fixture_path("sample_exam_digital.pdf").read_bytes()
    with pytest.raises(ValidationError) as exc:
        validate_pdf_bytes(data, max_pages=2)
    assert exc.value.code == "too_many_pages"
