"""Generate synthetic, safe-to-commit sample exam fixtures.

Everything in these PDFs is invented for ExamPattern AI development.
No real exam paper, answer key, or personal information is used.

Requires PyMuPDF 2.x (see processing/requirements.txt):
    python processing/scripts/make_sample_exam.py
"""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"

COURSE = "SYN101"
PAPER_ID = "P001"
HEADER = "SYNTHETIC SAMPLE EXAM - NOT A REAL EXAM"
FOOTER = "Synthetic fixture for ExamPattern AI development only"

# Page -> body lines. Written in plain ASCII so base-14 fonts render reliably.
PAGES: list[list[str]] = [
    [
        "1. Explain the role of test coverage in software testing.",
        "(a) Define statement coverage and branch coverage.",
        "(b) Give one limitation of coverage as a quality measure.",
        "",
        "2. List two differences between unit tests and integration tests.",
        "(a) Where does each test type usually run in the build pipeline?",
        "(b) Which one detects interface mismatches earlier?",
        "",
        "3. A function has three independent if statements. How many",
        "branch paths exist in the worst case? Show your reasoning.",
    ],
    [
        "4. Describe how a hash table handles a collision.",
        "(a) Compare separate chaining with open addressing.",
        "(b) What happens to lookup cost when the load factor grows?",
        "",
        "5. Trace the output of this pseudocode:",
        "total = 0",
        "for i in range(1, 5):",
        "    total = total + i",
        "print(total)",
        "",
        "6. State one advantage and one disadvantage of recursion.",
    ],
    [
        "7. Given the list [5, 1, 4, 2, 8], write the order after one",
        "pass of insertion sort from left to right.",
        "",
        "8. Explain why a database index speeds up reads but slows down writes.",
        "(a) Name two situations where adding an index is a poor choice.",
        "(b) How does a composite index differ from a single-column index?",
        "",
        "END OF SYNTHETIC SAMPLE PAPER",
    ],
]


def build_digital_pdf(path: Path) -> None:
    doc = pymupdf.open()
    for index, lines in enumerate(PAGES, start=1):
        page = doc.new_page(width=595, height=842)  # A4
        page.insert_text((48, 52), HEADER, fontsize=10, fontname="hebo")
        page.insert_text((48, 70), f"Course: {COURSE}   Paper: {PAPER_ID}", fontsize=10)
        page.insert_text((48, 88), "Instructions: Answer all questions. Short explanations.", fontsize=10)

        y = 132
        for line in lines:
            if line:
                page.insert_text((48, y), line, fontsize=11, fontname="helv")
            y += 18

        page.insert_text((48, 808), FOOTER, fontsize=9)
        page.insert_text((490, 808), f"Page {index} of {len(PAGES)}", fontsize=9)
    doc.save(path)
    doc.close()


def build_scanned_pdf(source: Path, target: Path) -> None:
    """Create an image-only PDF (no text layer) from the digital pages."""
    src = pymupdf.open(source)
    out = pymupdf.open()
    for page in src:
        pix = page.get_pixmap(dpi=100, colorspace=pymupdf.csGRAY)
        img_page = out.new_page(width=page.rect.width, height=page.rect.height)
        img_page.insert_image(img_page.rect, pixmap=pix)
    out.save(target)
    out.close()
    src.close()


def build_empty_pdf(path: Path) -> None:
    """A valid PDF with one completely blank page."""
    doc = pymupdf.open()
    doc.new_page(width=595, height=842)
    doc.save(path)
    doc.close()


def build_zero_page_pdf(path: Path) -> None:
    """A minimal valid PDF with zero pages (tests upload rejection)."""
    path.write_bytes(
        b"%PDF-1.4\n"
        b"1 0 obj\n<</Type /Catalog /Pages 2 0 R>>\nendobj\n"
        b"2 0 obj\n<</Type /Pages /Kids [] /Count 0>>\nendobj\n"
        b"trailer\n<</Root 1 0 R>>\n%%EOF\n"
    )


def build_corrupt_pdf(path: Path) -> None:
    """Has a PDF header but a broken body (tests magic-byte + integrity checks)."""
    path.write_bytes(b"%PDF-1.4\nthis is not a valid pdf body\n")


def build_mixed_pdf(digital: Path, scanned: Path, target: Path) -> None:
    """Digital page 1, image-only page 2, digital page 3."""
    src = pymupdf.open(digital)
    img = pymupdf.open(scanned)
    out = pymupdf.open()
    out.insert_pdf(src, from_page=0, to_page=0)
    out.insert_pdf(img, from_page=1, to_page=1)
    out.insert_pdf(src, from_page=2, to_page=2)
    out.save(target)
    out.close()
    src.close()
    img.close()


def build_broken_numbers_pdf(path: Path) -> None:
    """Digital page with a missing and a duplicated question number."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((48, 52), HEADER, fontsize=10, fontname="hebo")
    y = 132
    for line in [
        "1. Define branch coverage.",
        "3. Explain why question 2 is missing from this page.",
        "3. Repeat the number 3 to create a duplicate.",
        "4. State one limitation of line coverage.",
    ]:
        page.insert_text((48, y), line, fontsize=11, fontname="helv")
        y += 20
    doc.save(path)
    doc.close()


def build_cross_page_numbers_pdf(path: Path) -> None:
    """Question numbers that repeat or skip across page boundaries."""
    pages = [
        [
            "1. Define statement coverage.",
            "2. Define branch coverage.",
            "3. Give one limitation of line coverage.",
        ],
        [
            "3. This question continues from page 1 with a repeated number.",
            "4. Explain why coverage is not a quality guarantee.",
        ],
        [
            "6. Name two differences between unit and integration tests.",
            "7. Where does each test type usually run?",
        ],
    ]
    doc = pymupdf.open()
    for lines in pages:
        page = doc.new_page(width=595, height=842)
        page.insert_text((48, 52), HEADER, fontsize=10, fontname="hebo")
        y = 132
        for line in lines:
            page.insert_text((48, y), line, fontsize=11, fontname="helv")
            y += 20
    doc.save(path)
    doc.close()


def build_mixed_content_pdf(path: Path) -> None:
    """A digital page that also embeds an image containing unreadable text."""
    snippet = pymupdf.open()
    image_page = snippet.new_page(width=472, height=220)
    image_page.insert_text((12, 40), "9. Describe the image-based question.", fontsize=12)
    image_page.insert_text(
        (12, 70), "(a) This line exists only inside the embedded image.", fontsize=12
    )
    pix = image_page.get_pixmap(dpi=150, colorspace=pymupdf.csGRAY)
    image_bytes = pix.tobytes("png")
    snippet.close()

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((48, 52), HEADER, fontsize=10, fontname="hebo")
    page.insert_text((48, 88), "Instructions: Answer all questions.", fontsize=10)
    page.insert_text((48, 132), "1. Explain branch coverage in one sentence.", fontsize=11, fontname="helv")
    page.insert_text((48, 160), "2. Name one benefit of unit testing.", fontsize=11, fontname="helv")
    page.insert_image(pymupdf.Rect(48, 210, 520, 430), stream=image_bytes)
    doc.save(path)
    doc.close()


def page_lines(number: int, lines: list[str]) -> list[str]:
    """Full expected text of one page, including header and footer."""
    result = [
        HEADER,
        f"Course: {COURSE}   Paper: {PAPER_ID}",
        "Instructions: Answer all questions. Short explanations.",
    ]
    result.extend(line for line in lines if line)
    result.append(FOOTER)
    result.append(f"Page {number} of {len(PAGES)}")
    return result


def build_ground_truth(path: Path) -> None:
    """Expected full page-by-page text (for exact CER and line comparisons)."""
    data = {
        "paper_id": PAPER_ID,
        "course_code": COURSE,
        "source_type": "synthetic",
        "disclaimer": HEADER,
        "pages": [
            {"page_number": number, "text": "\n".join(page_lines(number, lines))}
            for number, lines in enumerate(PAGES, start=1)
        ],
    }
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    FIXTURES.mkdir(parents=True, exist_ok=True)
    digital = FIXTURES / "sample_exam_digital.pdf"
    scanned = FIXTURES / "sample_exam_scanned.pdf"
    empty = FIXTURES / "sample_exam_empty.pdf"
    zero_pages = FIXTURES / "sample_exam_zero_pages.pdf"
    corrupt = FIXTURES / "sample_exam_corrupt.pdf"
    mixed = FIXTURES / "sample_exam_mixed.pdf"
    broken = FIXTURES / "sample_exam_broken_numbers.pdf"
    cross_page = FIXTURES / "sample_exam_cross_page_numbers.pdf"
    mixed_content = FIXTURES / "sample_exam_mixed_content.pdf"
    expected = FIXTURES / "sample_exam_expected.json"

    build_digital_pdf(digital)
    build_scanned_pdf(digital, scanned)
    build_empty_pdf(empty)
    build_zero_page_pdf(zero_pages)
    build_corrupt_pdf(corrupt)
    build_mixed_pdf(digital, scanned, mixed)
    build_broken_numbers_pdf(broken)
    build_cross_page_numbers_pdf(cross_page)
    build_mixed_content_pdf(mixed_content)
    build_ground_truth(expected)

    root = Path(__file__).resolve().parent.parent.parent
    outputs = (
        digital, scanned, empty, zero_pages, corrupt, mixed, broken,
        cross_page, mixed_content, expected,
    )
    for path in outputs:
        print(f"wrote {path.relative_to(root)}")


if __name__ == "__main__":
    main()
