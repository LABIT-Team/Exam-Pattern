"""OCR adapter for scanned pages (local Tesseract).

Tesseract is an external binary; install it before running real OCR:
  Ubuntu/Debian: sudo apt install tesseract-ocr
  macOS:         brew install tesseract

An OCREngine can be injected into pipeline.process_pdf for offline tests.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Protocol

import pymupdf

# Local, non-root Tesseract install (see processing/README.md).
LOCAL_TESSERACT_BIN = Path.home() / ".local" / "opt" / "tesseract" / "usr" / "bin"


def ensure_local_tesseract_on_path() -> None:
    """Make a local Tesseract install visible to pytesseract's subprocess."""
    if (LOCAL_TESSERACT_BIN / "tesseract").is_file():
        path = os.environ.get("PATH", "")
        if str(LOCAL_TESSERACT_BIN) not in path.split(os.pathsep):
            os.environ["PATH"] = str(LOCAL_TESSERACT_BIN) + os.pathsep + path


class OCREngineUnavailable(RuntimeError):
    """Raised when the requested OCR engine is not installed."""


class OCREngine(Protocol):
    name: str

    def is_available(self) -> bool: ...

    def page_to_text(self, page: pymupdf.Page) -> str: ...


class TesseractOCREngine:
    """Render a PDF page to a grayscale image and read it with Tesseract."""

    name = "tesseract"

    def __init__(self, lang: str = "eng", dpi: int = 200) -> None:
        self.lang = lang
        self.dpi = dpi

    def is_available(self) -> bool:
        ensure_local_tesseract_on_path()
        return shutil.which("tesseract") is not None

    def page_to_text(self, page: pymupdf.Page) -> str:
        ensure_local_tesseract_on_path()
        if not self.is_available():
            raise OCREngineUnavailable(
                "Tesseract binary not found. Install it with "
                "'sudo apt install tesseract-ocr' (Linux) or 'brew install tesseract' (macOS)."
            )
        import pytesseract
        from PIL import Image

        pix = page.get_pixmap(dpi=self.dpi, colorspace=pymupdf.csGRAY)
        image = Image.frombytes("L", (pix.width, pix.height), pix.samples)
        return pytesseract.image_to_string(
            image, lang=self.lang, config="--psm 6"
        ).strip()


def ocr_page(data: bytes, page_number: int, engine: OCREngine) -> str:
    """OCR a single 1-based page from in-memory PDF bytes."""
    doc = pymupdf.open(stream=data, filetype="pdf")
    try:
        if not 1 <= page_number <= len(doc):
            raise ValueError(f"Page {page_number} is outside 1..{len(doc)}")
        return engine.page_to_text(doc[page_number - 1]).strip()
    finally:
        doc.close()
