"""Local upload store tests."""

from __future__ import annotations

import pytest

from conftest import fixture_path
from upload import LocalUploadStore
from validate import ValidationError


def test_save_valid_upload(tmp_path):
    data = fixture_path("sample_exam_digital.pdf").read_bytes()
    store = LocalUploadStore(tmp_path / "uploads")
    record = store.save("../../my exam.pdf", data)
    assert record.page_count == 3
    assert record.size_bytes == len(data)
    assert "/" not in record.filename and ".." not in record.filename
    assert record.path.exists()
    assert record.path.read_bytes() == data
    assert record.status == "uploaded"


def test_save_rejects_corrupt_upload(tmp_path):
    store = LocalUploadStore(tmp_path / "uploads")
    with pytest.raises(ValidationError) as exc:
        store.save("bad.pdf", fixture_path("sample_exam_corrupt.pdf").read_bytes())
    assert exc.value.code == "corrupt_pdf"
    assert list((tmp_path / "uploads").iterdir()) == []


def test_save_rejects_oversize_upload(tmp_path):
    store = LocalUploadStore(tmp_path / "uploads")
    data = fixture_path("sample_exam_digital.pdf").read_bytes()
    with pytest.raises(ValidationError) as exc:
        store.save("big.pdf", data, max_bytes=100)
    assert exc.value.code == "file_too_large"
