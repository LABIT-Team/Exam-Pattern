"""Compare two extraction / OCR methods on the same pages.

Metrics against ground-truth text:
  - wrong characters: Levenshtein edit distance and character error rate (CER)
  - missing lines: ordered fuzzy line matching
  - broken question numbers: expected vs found numbering sequences

Low-quality pages are flagged here (or by processing/quality.py) before AI
topic classification runs.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

CER_FLAG_THRESHOLD = 0.10
MIN_LINE_SIMILARITY = 0.60
QUESTION_NUMBER_RE = re.compile(
    r"(?m)^\s*(?:Q\s*(\d+)|Question\s+(\d+)|(\d+))\s*[.):]\s+\S"
)
LINE_NUMBER_RE = re.compile(r"^\s*(?:Q\s*(\d+)|Question\s+(\d+)|(\d+))\s*[.):]\s*")
SUBPART_RE = re.compile(r"^\s*\(([A-Za-z0-9])\)\s*")


def _nonempty_lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def _line_label(line: str) -> str | None:
    """Leading question or sub-part label, used to prevent wrong line matches."""
    match = LINE_NUMBER_RE.match(line)
    if match:
        return "Q" + next(group for group in match.groups() if group is not None)
    match = SUBPART_RE.match(line)
    if match:
        return "P" + match.group(1).lower()
    return None


def _line_body(line: str) -> str:
    return SUBPART_RE.sub("", LINE_NUMBER_RE.sub("", line.strip())).lower()


def edit_distance(reference: str, candidate: str) -> int:
    """Levenshtein edit distance using two rows of dynamic programming."""
    if reference == candidate:
        return 0
    if not reference:
        return len(candidate)
    if not candidate:
        return len(reference)
    previous = list(range(len(candidate) + 1))
    for i, ref_char in enumerate(reference, start=1):
        current = [i]
        for j, cand_char in enumerate(candidate, start=1):
            cost = 0 if ref_char == cand_char else 1
            current.append(
                min(
                    previous[j] + 1,
                    current[j - 1] + 1,
                    previous[j - 1] + cost,
                )
            )
        previous = current
    return previous[-1]


def count_wrong_characters(reference: str, candidate: str) -> dict:
    """Absolute wrong-character count (edits) and CER."""
    edits = edit_distance(reference, candidate)
    ref_len = len(reference)
    return {
        "reference_chars": ref_len,
        "candidate_chars": len(candidate),
        "wrong_characters": edits,
        "cer": round(edits / ref_len, 4) if ref_len else (0.0 if not candidate else 1.0),
    }


def count_missing_lines(
    reference: str, candidate: str, threshold: float = MIN_LINE_SIMILARITY
) -> dict:
    """Count reference lines with no fuzzy match in the candidate, in order."""
    ref_lines = _nonempty_lines(reference)
    cand_lines = _nonempty_lines(candidate)
    used: set[int] = set()
    missing: list[str] = []

    for ref_line in ref_lines:
        ref_label = _line_label(ref_line)
        best_index = -1
        best_score = threshold
        for index, cand_line in enumerate(cand_lines):
            if index in used:
                continue
            cand_label = _line_label(cand_line)
            if ref_label and cand_label and ref_label != cand_label:
                continue
            score = SequenceMatcher(
                None, _line_body(ref_line), _line_body(cand_line)
            ).ratio()
            if score >= best_score:
                best_score = score
                best_index = index
        if best_index == -1:
            missing.append(ref_line)
        else:
            used.add(best_index)

    extra = [line for i, line in enumerate(cand_lines) if i not in used]
    return {
        "reference_lines": len(ref_lines),
        "matched_lines": len(ref_lines) - len(missing),
        "missing_count": len(missing),
        "missing_lines": missing,
        "extra_count": len(extra),
        "extra_lines": extra,
    }


def question_numbers(text: str) -> list[int]:
    """Extract question numbers in reading order."""
    return [
        int(next(group for group in match.groups() if group is not None))
        for match in QUESTION_NUMBER_RE.finditer(text)
    ]


def count_broken_question_numbers(reference: str, candidate: str) -> dict:
    """Compare expected and found question-number sequences."""
    expected = question_numbers(reference)
    found = question_numbers(candidate)
    missing = sorted(set(expected) - set(found))
    extra = sorted(set(found) - set(expected))
    out_of_order = found != sorted(found)
    return {
        "expected": expected,
        "found": found,
        "missing_numbers": missing,
        "extra_numbers": extra,
        "out_of_order": out_of_order,
        "broken": bool(missing or extra or out_of_order),
    }


def score_page(
    reference: str,
    candidate: str,
    cer_threshold: float = CER_FLAG_THRESHOLD,
    line_threshold: float = MIN_LINE_SIMILARITY,
) -> dict:
    """All error counts and flags for one page."""
    chars = count_wrong_characters(reference, candidate)
    lines = count_missing_lines(reference, candidate, threshold=line_threshold)
    numbers = count_broken_question_numbers(reference, candidate)
    flags: list[str] = []
    if not candidate.strip():
        flags.append("empty_output")
    if chars["cer"] > cer_threshold:
        flags.append("high_cer")
    if lines["missing_count"]:
        flags.append("missing_lines")
    if numbers["broken"]:
        flags.append("broken_question_numbers")
    return {
        "wrong_characters": chars,
        "missing_lines": lines,
        "question_numbers": numbers,
        "flags": flags,
        "low_quality": bool(flags),
    }


def compare_methods(
    reference_pages: dict[int, str],
    candidates: dict[str, dict[int, str]],
    cer_threshold: float = CER_FLAG_THRESHOLD,
    line_threshold: float = MIN_LINE_SIMILARITY,
) -> dict:
    """Score each candidate method against the same ground-truth pages."""
    methods_report: dict[str, dict] = {}
    for method, pages in candidates.items():
        per_page = {}
        total_edits = 0
        total_ref_chars = 0
        total_missing_lines = 0
        broken_number_pages = 0
        flagged_pages: list[int] = []

        for page_number in sorted(reference_pages):
            reference = reference_pages[page_number]
            candidate = pages.get(page_number, "")
            page_score = score_page(
                reference, candidate, cer_threshold, line_threshold
            )
            per_page[page_number] = page_score
            total_edits += page_score["wrong_characters"]["wrong_characters"]
            total_ref_chars += page_score["wrong_characters"]["reference_chars"]
            total_missing_lines += page_score["missing_lines"]["missing_count"]
            if page_score["question_numbers"]["broken"]:
                broken_number_pages += 1
            if page_score["low_quality"]:
                flagged_pages.append(page_number)

        methods_report[method] = {
            "pages": per_page,
            "totals": {
                "wrong_characters": total_edits,
                "reference_chars": total_ref_chars,
                "cer": round(total_edits / total_ref_chars, 4) if total_ref_chars else 0.0,
                "missing_lines": total_missing_lines,
                "broken_question_number_pages": broken_number_pages,
                "flagged_pages": flagged_pages,
            },
        }
    return {
        "page_numbers": sorted(reference_pages),
        "thresholds": {"cer": cer_threshold, "line_similarity": line_threshold},
        "methods": methods_report,
    }
