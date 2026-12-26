"""Run one fixed, synthetic extraction-to-draft integration test offline."""
import argparse
import json
from pathlib import Path

from ai.classifier import classify_exam
from ai.extraction_handoff import prepare_handoff
from ai.mock_client import MockClient
from ai.prompting import METHOD_C

FIXTURES = Path(__file__).resolve().parent / "fixtures"
# Scripted responses demonstrate interface behavior, not measured accuracy.
LABELS = {
    "1(a)": "I01", "1(b)": "I01", "2(a)": "I02", "2(b)": "I02",
    "3": "I01", "4(a)": "I03", "4(b)": "I03", "5": "I04", "6": "I05",
    "7": "I06", "8(a)": "I07", "8(b)": "I07",
}
EXPECTED_PAGES = {number: [1 if int(number[0]) <= 3 else 2 if int(number[0]) <= 6 else 3]
                  for number in LABELS}


def run():
    extraction = json.loads((FIXTURES / "team_synthetic_extraction.json").read_text(encoding="utf-8"))
    syllabus = json.loads((FIXTURES / "team_synthetic_syllabus.json").read_text(encoding="utf-8"))
    prepared = prepare_handoff(extraction, expected_course_code="SYN101",
                               course_id=syllabus["course_id"], is_mock=True)
    if not prepared["ready"]:
        raise ValueError("Fixture unexpectedly held.")
    segmented = prepared["segmentation"]
    observed = {q["question_number"]: q["source_pages"] for q in segmented["questions"]}
    if (observed != EXPECTED_PAGES or len(segmented["questions"]) != len(LABELS)):
        raise ValueError("Question boundaries or page provenance differ from the fixture.")
    result = classify_exam(segmented, syllabus,
                           lambda q: MockClient(json.dumps({"topic_id": LABELS[q["question_number"]]})),
                           method=METHOD_C, guard_enabled=True)
    if (result["live_invocation_count"] != 0 or result["inference_mode"] != "mock"
            or result["counts"]["classified"] != len(LABELS)
            or any(q["status"] != "draft" or q["topic_id"] != LABELS[q["question_number"]]
                   for q in result["questions"])):
        raise ValueError("Scripted draft integration failed.")
    return {
        "test": "team_synthetic_extraction_to_draft",
        "execution_status": "passed",
        "source_page_count": len(extraction["pages"]),
        "segmented_question_count": segmented["question_count"],
        "source_pages_match": True,
        "normalization": prepared["normalization"],
        "limitations": "Synthetic digital PDF extraction snapshot and scripted labels. No measured model accuracy, real course authorization, storage or publication.",
        "result": result,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        result = run()
        text = json.dumps(result, indent=2, ensure_ascii=False)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(text + "\n", encoding="utf-8")
        print(text)
        return 0
    except (OSError, ValueError) as exc:
        print(f"Integration smoke failed: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
