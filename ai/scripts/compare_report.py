"""CLI: compare extraction results against ground-truth page text.

Example:
  python ai/scripts/compare_report.py \
      --expected processing/fixtures/sample_exam_expected.json \
      --result processing/output/digital.json --method pymupdf
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from compare import compare_methods


def load_expected(path: Path) -> dict[int, str]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return {page["page_number"]: page["text"] for page in data["pages"]}


def load_result(path: Path, method: str | None = None) -> tuple[str, dict[int, str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    pages = {page["page_number"]: page["text"] for page in data["pages"]}
    label = method or "+".join(data.get("methods", [])) or path.stem
    return label, pages


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected", type=Path, required=True)
    parser.add_argument("--result", type=Path, action="append", required=True)
    parser.add_argument("--method", action="append", default=[])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    reference = load_expected(args.expected)
    candidates: dict[str, dict[int, str]] = {}
    for index, result_path in enumerate(args.result):
        label, pages = load_result(result_path, args.method[index] if index < len(args.method) else None)
        candidates[label] = pages

    report = compare_methods(reference, candidates)
    rendered = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")


if __name__ == "__main__":
    main()
