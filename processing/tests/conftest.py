"""Shared test fixtures for processing tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


def fixture_path(name: str) -> Path:
    return FIXTURES / name


class FakeOCREngine:
    """Deterministic OCR engine for offline pipeline tests."""

    name = "fake-tesseract"

    def __init__(self, pages: dict[int, str] | None = None, available: bool = True) -> None:
        self.pages = pages or {}
        self.available = available
        self.calls: list[int] = []

    def is_available(self) -> bool:
        return self.available

    def page_to_text(self, page) -> str:
        self.calls.append(page.number + 1)
        return self.pages.get(page.number + 1, "")
