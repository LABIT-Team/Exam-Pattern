"""Shared data contract for PDF extraction (version 1).

The result dictionary returned by pipeline.process_pdf matches
contracts/schemas/extraction_result.v1.schema.json.

Only pages with quality_status == "ok" should be sent to AI topic
classification. Pages marked "needs_review" or "rejected" are held back.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

SCHEMA_VERSION = "1.0"
MAX_FILE_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_PAGES = 50
MIN_TEXT_CHARS_PER_PAGE = 30
MIN_DIGITAL_CHARS = 20  # below this a page is treated as scanned

QUALITY_OK = "ok"
QUALITY_NEEDS_REVIEW = "needs_review"
QUALITY_REJECTED = "rejected"


@dataclass
class PaperDetails:
    """Metadata agreed for an authorized exam paper."""

    paper_id: str
    course_code: str
    term: str | None = None
    exam_type: str | None = None
    language: str = "en"
    authorized_by: str | None = None
    source_type: str = "unknown"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PageText:
    """Text of one PDF page with its 1-based page number."""

    page_number: int
    text: str
    method: str

    @property
    def char_count(self) -> int:
        return len(self.text.strip())

    @property
    def line_count(self) -> int:
        return len([line for line in self.text.splitlines() if line.strip()])

    def to_dict(self) -> dict[str, Any]:
        return {
            "page_number": self.page_number,
            "text": self.text,
            "method": self.method,
            "char_count": self.char_count,
            "line_count": self.line_count,
        }


@dataclass
class PageQuality:
    """Quality gate verdict for one page, produced before classification."""

    page_number: int
    quality_status: str
    quality_reasons: list[str] = field(default_factory=list)
    question_numbers: list[int] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_result(
    paper: PaperDetails,
    pages: list[PageText],
    qualities: list[PageQuality],
    status: str,
    methods: list[str],
) -> dict[str, Any]:
    """Assemble the final JSON-serializable extraction result."""
    quality_by_page = {q.page_number: q for q in qualities}
    page_dicts = []
    for page in pages:
        quality = quality_by_page[page.page_number]
        entry = page.to_dict()
        entry.update(quality.to_dict())
        page_dicts.append(entry)

    return {
        "schema_version": SCHEMA_VERSION,
        "paper": paper.to_dict(),
        "status": status,
        "methods": methods,
        "pages": page_dicts,
        "summary": {
            "page_count": len(pages),
            "ok_pages": sum(q.quality_status == QUALITY_OK for q in qualities),
            "needs_review_pages": sum(
                q.quality_status == QUALITY_NEEDS_REVIEW for q in qualities
            ),
            "rejected_pages": sum(q.quality_status == QUALITY_REJECTED for q in qualities),
            "ocr_pages": sum(p.method != "pymupdf" for p in pages),
        },
    }
