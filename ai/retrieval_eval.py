"""Measure lexical retrieval on the separate synthetic development examples."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ai.prompting import prepare_examples
from ai.retrieval import DEFAULT_TOP_K, SyllabusIndex


def evaluate_development(fixture, syllabus, *, top_k=DEFAULT_TOP_K):
    index = SyllabusIndex(syllabus)
    ids = {topic["topic_id"] for topic in syllabus["topics"]}
    examples = prepare_examples(fixture, syllabus, ids)
    if not examples:
        raise ValueError("Development examples are required.")
    cases = []
    for row, example in zip(fixture["questions"], examples):
        # The known label is compared only after independent retrieval.
        result = index.retrieve(example["question_text"], top_k=top_k)
        retrieved_ids = [candidate["topic_id"] for candidate in result["candidates"]]
        expected = example["topic_id"]
        rank = retrieved_ids.index(expected) + 1 if expected in retrieved_ids else None
        cases.append({
            "id": row["id"], "expected_topic_id": expected,
            "retrieved_topic_ids": retrieved_ids, "expected_rank": rank,
            "no_positive_match": not retrieved_ids,
        })

    labeled = [case for case in cases if case["expected_topic_id"] is not None]
    nulls = [case for case in cases if case["expected_topic_id"] is None]
    top_1_hits = sum(case["expected_rank"] == 1 for case in labeled)
    top_k_hits = sum(case["expected_rank"] is not None for case in labeled)
    return {
        "dataset_id": fixture.get("dataset_id"),
        "evaluation_type": "development_retrieval_diagnostic",
        "is_mock": True,
        "retrieval_method": "bm25_v1",
        "top_k": top_k,
        "case_count": len(cases),
        "labeled_case_count": len(labeled),
        "null_label_case_count": len(nulls),
        "top_1_hits": top_1_hits,
        "top_k_hits": top_k_hits,
        "recall_at_1": top_1_hits / len(labeled) if labeled else None,
        "recall_at_k": top_k_hits / len(labeled) if labeled else None,
        "null_label_no_match_count": sum(case["no_positive_match"] for case in nulls),
        "null_label_positive_match_count": sum(not case["no_positive_match"] for case in nulls),
        "live_invocation_count": 0,
        "cases": cases,
        "limitations": (
            "Small synthetic development diagnostic, not held-out classification accuracy. "
            "No model invocation. A lexical miss does not establish that a question is out of syllabus."
        ),
    }


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development-examples", type=Path, required=True)
    parser.add_argument("--syllabus", type=Path, required=True)
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        result = evaluate_development(_read(args.development_examples), _read(args.syllabus), top_k=args.top_k)
        rendered = json.dumps(result, indent=2, ensure_ascii=True)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(rendered + "\n", encoding="utf-8")
        print(rendered)
        return 0
    except (OSError, ValueError) as exc:
        print(f"Retrieval diagnostic failed: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
