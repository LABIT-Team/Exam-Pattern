"""Quality gate run before AI topic classification.

Only pages with quality_status == "ok" are safe to classify. Pages marked
"needs_review" or "rejected" are held back for human checking.
"""

from __future__ import annotations

import re

from contract import (
    MIN_TEXT_CHARS_PER_PAGE,
    QUALITY_NEEDS_REVIEW,
    QUALITY_OK,
    QUALITY_REJECTED,
    PageQuality,
    PageText,
)

# Anchored at line start so "Page 2 of 3" or "range(1, 5)" are not counted.
QUESTION_NUMBER_RE = re.compile(
    r"(?m)^\s*(?:Q\s*(\d+)|Question\s+(\d+)|(\d+))\s*[.):]\s+\S"
)
GARBLED_REPLACEMENT = "\ufffd"


def find_question_numbers(text: str) -> list[int]:
    """Return question numbers in reading order."""
    numbers = []
    for match in QUESTION_NUMBER_RE.finditer(text):
        value = next(group for group in match.groups() if group is not None)
        numbers.append(int(value))
    return numbers


def broken_number_reasons(numbers: list[int]) -> list[str]:
    """Detect gaps, duplicates and out-of-order numbering on one page."""
    reasons: list[str] = []
    if len(numbers) < 2:
        return reasons
    if len(set(numbers)) != len(numbers):
        reasons.append("duplicate_question_number")
    if any(current < previous for previous, current in zip(numbers, numbers[1:])):
        reasons.append("out_of_order_question_numbers")
    if any(current > previous + 1 for previous, current in zip(numbers, numbers[1:])):
        reasons.append("missing_question_number")
    return reasons


def cross_page_number_reasons(qualities: list[PageQuality]) -> dict[int, list[str]]:
    """Detect numbering breaks between consecutive pages.

    A question may legitimately continue onto the next page without repeating
    its number, so a page with no numbers is flagged conservatively instead of
    being assumed to continue the previous one. Gaps and repeats across page
    boundaries usually mean a lost page, failed OCR, or a repeated question.
    """
    reasons: dict[int, list[str]] = {}
    has_numbers = any(q.question_numbers for q in qualities)
    previous_last: int | None = None

    for quality in qualities:
        if not quality.question_numbers:
            if has_numbers and quality.quality_status != QUALITY_REJECTED:
                reasons.setdefault(quality.page_number, []).append("no_question_numbers")
            continue
        first = quality.question_numbers[0]
        if previous_last is not None:
            if first <= previous_last:
                reasons.setdefault(quality.page_number, []).append(
                    "cross_page_duplicate_question_number"
                )
            elif first > previous_last + 1:
                reasons.setdefault(quality.page_number, []).append(
                    "cross_page_missing_question_number"
                )
        previous_last = quality.question_numbers[-1]
    return reasons


def garbled_ratio(text: str) -> float:
    """Fraction of replacement characters or stray control characters."""
    if not text:
        return 0.0
    bad = sum(
        1
        for char in text
        if char == GARBLED_REPLACEMENT
        or (ord(char) < 32 and char not in "\n\t\r")
    )
    return bad / len(text)


def assess_page(
    page: PageText,
    extra_reasons: list[str] | None = None,
    min_chars: int = MIN_TEXT_CHARS_PER_PAGE,
) -> PageQuality:
    """Produce the quality verdict for one page."""
    text = page.text.strip()
    numbers = find_question_numbers(text)
    reasons: list[str] = list(extra_reasons or [])

    if not text:
        reasons.append("empty_page")
        return PageQuality(page.page_number, QUALITY_REJECTED, reasons, numbers)

    bad_ratio = garbled_ratio(text)
    if bad_ratio > 0.10:
        reasons.append("garbled_text")
        return PageQuality(page.page_number, QUALITY_REJECTED, reasons, numbers)

    if len(text) < min_chars:
        reasons.append("low_text")
    if bad_ratio > 0.02:
        reasons.append("some_garbled_chars")
    reasons.extend(broken_number_reasons(numbers))

    status = QUALITY_NEEDS_REVIEW if reasons else QUALITY_OK
    return PageQuality(page.page_number, status, list(dict.fromkeys(reasons)), numbers)


def assess_quality(
    pages: list[PageText],
    extra_reasons: dict[int, list[str]] | None = None,
    min_chars: int = MIN_TEXT_CHARS_PER_PAGE,
) -> list[PageQuality]:
    """Run the quality gate on every page, then check numbering across pages."""
    extra = extra_reasons or {}
    results = [
        assess_page(page, extra.get(page.page_number), min_chars=min_chars)
        for page in pages
    ]
    cross_reasons = cross_page_number_reasons(results)
    for quality in results:
        added = cross_reasons.get(quality.page_number)
        if not added:
            continue
        quality.quality_reasons = list(dict.fromkeys([*quality.quality_reasons, *added]))
        if quality.quality_status == QUALITY_OK:
            quality.quality_status = QUALITY_NEEDS_REVIEW
    return results
