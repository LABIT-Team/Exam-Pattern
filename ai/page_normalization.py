"""Conservative page-boundary preparation for extracted exam text.

The source document remains unchanged. Only identified layout boilerplate
is omitted from the segmentation copy, with a page/line audit trail.
"""
from copy import deepcopy
import re

from ai.segmentation import _validate_input, _MAIN, _EXPLICIT_MAIN, _COMPACT

_BANNER = "SYNTHETIC SAMPLE EXAM - NOT A REAL EXAM"
_FOOTER = "Synthetic fixture for ExamPattern AI development only"
_END = "END OF SYNTHETIC SAMPLE PAPER"
_PAGE = re.compile(r"Page\s+(\d+)\s*(?:(?:of|/)\s*(\d+))?", re.I)


def normalize_pages(document, *, expected_course_code):
    """Return the prepared copy and removed-line locations, preserving raw text.

    Only exact synthetic fixture markers and repeated, identity-matched
    headers are recognized. Repeated exam-wide instructions are excluded
    only when part of the same verified header immediately before a new
    numbered question. Unique or ambiguous content is retained.
    """
    _validate_input(document)
    if not isinstance(expected_course_code, str) or not expected_course_code.strip():
        raise ValueError("An explicit course code is required.")
    copy = deepcopy(document)
    if not copy["pages"]:
        return {"document": copy, "removed_lines": [], "version": "boundary-v1"}
    synthetic = document.get("is_mock") is True
    identity = re.compile(
        r"Course:\s*" + re.escape(expected_course_code)
        + r"\s+Paper:\s*" + re.escape(document["paper_id"]),
        re.I,
    )

    def header(lines):
        # Restrict recognition to a contiguous prefix. Never scan question body.
        indices = [i for i, line in enumerate(lines) if line.strip()]
        result = []
        if indices and synthetic and lines[indices[0]].strip() == _BANNER:
            result.append(indices.pop(0))
        if indices and identity.fullmatch(lines[indices[0]].strip()):
            result.append(indices.pop(0))
        else:
            return [], None
        instruction = None
        if len(indices) >= 2:
            line = lines[indices[0]].strip()
            following = lines[indices[1]].strip()
            if (line.startswith("Instructions:") and
                    (_MAIN.match(following) or _EXPLICIT_MAIN.match(following)
                     or _COMPACT.match(following))):
                instruction = indices[0]
        return result, instruction

    first_lines = document["pages"][0]["text"].splitlines(keepends=True)
    first_header, first_instruction = header(first_lines)
    first_values = [first_lines[i].strip() for i in first_header]
    first_instruction_value = (first_lines[first_instruction].strip()
                               if first_instruction is not None else None)
    removed = []
    total_pages = len(copy["pages"])
    for position, page in enumerate(copy["pages"]):
        lines = page["text"].splitlines(keepends=True)
        excluded = {}
        h, instruction = header(lines)
        if (position and h and first_values
                and [lines[i].strip() for i in h] == first_values):
            for i in h:
                excluded[i] = "repeated_verified_header"
            if instruction is not None and lines[instruction].strip() == first_instruction_value:
                excluded[instruction] = "repeated_exam_instruction"

        # Remove only recognized footer lines at the physical end of the page.
        # Synthetic markers are never recognized for real input.
        for i in range(len(lines) - 1, -1, -1):
            value = lines[i].strip()
            if not value:
                continue
            counter = _PAGE.fullmatch(value)
            if counter and int(counter.group(1)) == page["page_number"] and (
                    counter.group(2) is None or int(counter.group(2)) == total_pages):
                excluded[i] = "page_counter"
            elif synthetic and value == _FOOTER:
                excluded[i] = "synthetic_fixture_footer"
            elif synthetic and position == total_pages - 1 and value == _END:
                excluded[i] = "synthetic_end_marker"
            else:
                break

        for i, reason in sorted(excluded.items()):
            removed.append({"page_number": page["page_number"], "line_number": i + 1,
                            "reason": reason, "text": lines[i].rstrip("\r\n")})
        page["text"] = "".join(line for i, line in enumerate(lines) if i not in excluded)
    return {"document": copy, "removed_lines": removed, "version": "boundary-v1"}
