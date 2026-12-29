"""CLI demo: PDF -> page-numbered JSON.

Example:
  python processing/scripts/run_demo.py \
      --input processing/fixtures/sample_exam_digital.pdf \
      --output processing/output/digital.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from contract import PaperDetails
from pipeline import process_pdf


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--paper-id", default="P001")
    parser.add_argument("--course-code", default="SYN101")
    parser.add_argument("--authorized-by", default=None)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    paper = PaperDetails(
        paper_id=args.paper_id,
        course_code=args.course_code,
        authorized_by=args.authorized_by,
    )
    result = process_pdf(args.input.read_bytes(), paper=paper)
    rendered = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
        print(f"wrote {args.output}")
    else:
        print(rendered, end="")


if __name__ == "__main__":
    main()
