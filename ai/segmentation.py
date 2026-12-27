"""Deterministic segmentation of extracted examination pages.

The adapter accepts provisional page-text fixtures and returns draft question
records. No model invocation or external service is required.
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import sys
from typing import Any

# A dot must be followed by whitespace or end-of-line so that a decimal
# value (for example, 3.14) is not treated as a question number.
_MAIN = re.compile(r"^\s*(\d{1,3})\s*(?:[.:](?=\s|$)|\))\s*(.*)$")
_EXPLICIT_MAIN = re.compile(
    r"^\s*(?:question|q)\s*\.?\s*(\d{1,3})(?:\s*[.:)]\s*|\s+|$)(.*)$",
    re.IGNORECASE,
)
_COMPACT = re.compile(
    r"^\s*(?:(?:question|q)\s*\.?\s*)?(\d{1,3})\s*"
    r"\(([a-z]|[ivx]{2,5})\)\s*(.*)$",
    re.IGNORECASE,
)
_SUB = re.compile(
    r"^\s*(?:\(([a-z]|[ivx]{2,5})\)|([a-z]|[ivx]{2,5})[.)](?=\s|$))\s*(.*)$",
    re.IGNORECASE,
)
_CONTINUED = re.compile(
    r"^\s*(?:(?:question|q)\s*\.?\s*)?(\d{1,3})\s*"
    r"[.:)]?\s*\(\s*continued\s*\)\s*(.*)$",
    re.IGNORECASE,
)
_PAGE_FOOTER = re.compile(
    r"^\s*page\s+\d+(?:\s*(?:of|/)\s*\d+)?\s*$", re.IGNORECASE
)
_INLINE_SUB = re.compile(r"(?<!\w)\(([a-z])\)\s+\S", re.IGNORECASE)
_ROMAN = frozenset(("i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x"))


@dataclass
class _Node:
    label: str
    lines: list[tuple[int, str]] = field(default_factory=list)
    marker_pages: set[int] = field(default_factory=set)
    children: list[_Node] = field(default_factory=list)
    notes: set[str] = field(default_factory=set)

    def append(self, page: int, text: str) -> None:
        """Retain visible question text and note possible inline subparts."""
        text = text.strip()
        if not text:
            return
        self.lines.append((page, text))
        markers = [match.group(1).lower() for match in _INLINE_SUB.finditer(text)]
        consecutive_pair = any(
            ord(right) == ord(left) + 1 for left, right in zip(markers, markers[1:])
        )
        next_sibling = (
            len(self.label) == 1
            and self.label.isalpha()
            and any(ord(marker) == ord(self.label) + 1 for marker in markers)
        )
        if consecutive_pair or next_sibling:
            self.notes.add("possible_inline_subquestions")

    @property
    def own_pages(self) -> set[int]:
        return self.marker_pages | {page for page, _ in self.lines}


def _validate_input(document: Any) -> None:
    if not isinstance(document, dict):
        raise ValueError("The examination document must be an object.")
    if not isinstance(document.get("paper_id"), str) or not document["paper_id"].strip():
        raise ValueError("paper_id must be a nonempty string.")
    if "course_id" in document and not isinstance(document["course_id"], str):
        raise ValueError("course_id must be a string when provided.")
    if "is_mock" in document and type(document["is_mock"]) is not bool:
        raise ValueError("is_mock must be a boolean.")
    pages = document.get("pages")
    if not isinstance(pages, list):
        raise ValueError("pages must be an array.")
    previous_page = 0
    for item in pages:
        if not isinstance(item, dict):
            raise ValueError("Each page must be an object.")
        page = item.get("page_number")
        if type(page) is not int or page <= previous_page:
            raise ValueError("Page numbers must be positive, unique, and increasing.")
        if not isinstance(item.get("text"), str):
            raise ValueError("Each page must contain text as a string.")
        previous_page = page


def _mark_duplicates(nodes: list[_Node]) -> None:
    counts = Counter(node.label for node in nodes)
    for node in nodes:
        if counts[node.label] > 1:
            node.notes.add("duplicate_numbering")
        _mark_duplicates(node.children)


def _leaves(
    node: _Node, ancestors: tuple[_Node, ...] = ()
):
    chain = (*ancestors, node)
    if node.children:
        for child in node.children:
            yield from _leaves(child, chain)
    else:
        yield chain


def segment_exam(document: dict[str, Any]) -> dict[str, Any]:
    """Split extracted page text into leaf questions and source-page references.

    Root-level prompts are inherited by their subquestions. When no reliable
    marker exists, text is retained in a review-required draft. This heuristic
    output is a provisional interface, not a production API schema.
    """
    _validate_input(document)
    roots: list[_Node] = []
    unassigned: list[tuple[int, str]] = []
    warnings: set[str] = set()
    root: _Node | None = None
    active: _Node | None = None
    alpha: _Node | None = None
    roman: _Node | None = None
    previous_main: int | None = None

    def start_main(number: str, page: int) -> None:
        nonlocal root, active, alpha, roman, previous_main
        cleaned = str(int(number))
        root = _Node(cleaned, marker_pages={page})
        if previous_main is not None and int(cleaned) != previous_main + 1:
            root.notes.add("nonconsecutive_question_number")
        previous_main = int(cleaned)
        roots.append(root)
        active = root
        alpha = roman = None

    def start_orphan(page: int) -> None:
        """Recover text whose first recognizable marker is a subquestion."""
        nonlocal root, active, alpha, roman
        root = _Node("unmarked", marker_pages={page}, notes={"missing_question_number"})
        for source_page, text in unassigned:
            root.append(source_page, text)
        unassigned.clear()
        roots.append(root)
        active = root
        alpha = roman = None
        warnings.add("orphan_subquestion")

    def start_sub(marker: str, page: int, text: str) -> None:
        nonlocal active, alpha, roman
        if root is None:
            start_orphan(page)
        assert root is not None
        label = marker.lower()
        # An alphabetical sequence h, i, j should stay alphabetical.
        expected_alpha = (
            alpha is not None
            and len(alpha.label) == 1
            and ord(label[0]) == ord(alpha.label) + 1
            and len(label) == 1
        )
        is_roman = label in _ROMAN and (
            len(label) > 1
            or (label == "i" and not expected_alpha and not (alpha is not None and alpha.label == "i"))
            or (roman is not None and not expected_alpha)
        )

        if is_roman:
            parent = alpha if alpha is not None else root
            roman = _Node(label, marker_pages={page})
            parent.children.append(roman)
            active = roman
        else:
            alpha = _Node(label, marker_pages={page})
            root.children.append(alpha)
            roman = None
            active = alpha
        # Support compact nested prefixes such as Q2(a)(i) Question text.
        nested = _SUB.match(text)
        if nested:
            next_marker = (nested.group(1) or nested.group(2)).lower()
            if not is_roman and next_marker in _ROMAN:
                start_sub(next_marker, page, nested.group(3))
                return
            active.notes.add("possible_inline_subquestions")
        active.append(page, text)

    for item in document["pages"]:
        page = item["page_number"]
        for raw_line in item["text"].splitlines():
            line = raw_line.strip()
            if not line or _PAGE_FOOTER.fullmatch(line):
                continue

            continued = _CONTINUED.match(line)
            if continued:
                number, remainder = continued.groups()
                if root is not None and root.label == str(int(number)):
                    assert active is not None
                    active.marker_pages.add(page)
                    active.append(page, remainder)
                    continue
                start_main(number, page)
                assert root is not None
                root.notes.add("unmatched_continuation")
                root.append(page, remainder)
                continue

            compact = _COMPACT.match(line)
            if compact:
                number, marker, remainder = compact.groups()
                if root is None or root.label != str(int(number)):
                    start_main(number, page)
                start_sub(marker, page, remainder)
                continue

            main = _MAIN.match(line) or _EXPLICIT_MAIN.match(line)
            if main:
                number, remainder = main.groups()
                start_main(number, page)
                child = _SUB.match(remainder)
                if child:
                    start_sub(child.group(1) or child.group(2), page, child.group(3))
                else:
                    assert root is not None
                    root.append(page, remainder)
                continue

            sub = _SUB.match(line)
            if sub:
                start_sub(sub.group(1) or sub.group(2), page, sub.group(3))
                continue

            if active is None:
                unassigned.append((page, line))
            else:
                active.append(page, line)

    if not roots and unassigned:
        start_orphan(unassigned[0][0])
        warnings.discard("orphan_subquestion")
        warnings.add("no_numbered_questions")
    elif unassigned:
        warnings.add("unassigned_preamble")

    _mark_duplicates(roots)
    seen_ids: Counter[str] = Counter()
    questions = []
    for root_node in roots:
        for chain in _leaves(root_node):
            labels = [node.label for node in chain]
            question_number = labels[0] + "".join(f"({x})" for x in labels[1:])
            source_pages = sorted(set().union(*(node.own_pages for node in chain)))
            prompt = "\n".join(text for node in chain for _, text in node.lines)
            notes = set().union(*(node.notes for node in chain))
            if not chain[-1].lines:
                notes.add("empty_question_text")
            base_id = f'{document["paper_id"]}-Q{".".join(labels)}'
            seen_ids[base_id] += 1
            qid = base_id if seen_ids[base_id] == 1 else f"{base_id}-{seen_ids[base_id]}"
            questions.append({
                "id": qid,
                "paper_id": document["paper_id"],
                "question_number": question_number,
                "prompt": prompt,
                "source_pages": source_pages,
                "topic_id": None,
                "status": "draft",
                "review_required": bool(notes),
                "segmentation_notes": sorted(notes),
                "is_mock": document.get("is_mock", False),
            })

    if not questions:
        warnings.add("empty_document")
    return {
        "schema_version": "0.1",
        "paper_id": document["paper_id"],
        "course_id": document.get("course_id"),
        "is_mock": document.get("is_mock", False),
        "question_count": len(questions),
        "questions": questions,
        "warnings": sorted(warnings),
        "unassigned_text": [
            {"page_number": page, "text": text} for page, text in unassigned
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="Extracted pages JSON.")
    parser.add_argument("--output", type=Path, help="Optional output JSON path.")
    args = parser.parse_args(argv)

    try:
        # utf-8-sig also accepts files saved with a UTF-8 BOM by some editors.
        document = json.loads(args.input.read_text(encoding="utf-8-sig"))
        response = segment_exam(document)
    except (OSError, ValueError) as exc:
        print(f"Segmentation failed: {exc}", file=sys.stderr)
        return 1

    rendered = json.dumps(response, indent=2, ensure_ascii=True)
    print(rendered)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
