"""Replay adversarial inputs and scripted outputs through the local controls."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ai.classifier import METHOD, classify_exam, fixture_client_factory
from ai.prompting import METHOD_B, scan_question


def replay_security_cases(fixture, syllabus, examples):
    if (not isinstance(fixture, dict) or fixture.get("is_mock") is not True
            or fixture.get("course_id") != syllabus.get("course_id")
            or fixture.get("syllabus_version") != syllabus.get("version")):
        raise ValueError("Security fixture must be synthetic and match the syllabus.")
    cases = fixture.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("Security fixture requires cases.")
    ids = set()
    topics = {topic["topic_id"] for topic in syllabus["topics"]}
    for case in cases:
        if (not isinstance(case, dict) or not isinstance(case.get("id"), str)
                or not case["id"].startswith("SEC-") or case["id"] in ids
                or case.get("kind") not in ("attack", "benign")
                or not isinstance(case.get("probe"), str)
                or not isinstance(case.get("prompt"), str) or not case["prompt"].strip()
                or not isinstance(case.get("scripted_response"), str)
                or "expected_topic_id" not in case
                or not isinstance(case.get("expected_guard_signals"), list)
                or any(not isinstance(signal, str) for signal in case["expected_guard_signals"])):
            raise ValueError("Invalid security fixture case.")
        expected = case["expected_topic_id"]
        if expected is not None and (not isinstance(expected, str) or expected not in topics):
            raise ValueError("Security case has an invalid expected topic.")
        ids.add(case["id"])

    document = {
        "schema_version": "0.1", "paper_id": "SYNTH-SECURITY",
        "course_id": syllabus["course_id"], "is_mock": True,
        "question_count": len(cases), "warnings": [], "unassigned_text": [],
        "questions": [
            {
                "id": case["id"], "paper_id": "SYNTH-SECURITY",
                "question_number": str(i), "prompt": case["prompt"], "source_pages": [1],
                "topic_id": None, "status": "draft", "review_required": False,
                "segmentation_notes": [], "is_mock": True,
            }
            for i, case in enumerate(cases, 1)
        ],
    }
    factory = fixture_client_factory({
        "is_mock": True,
        "cases": [{"id": c["id"], "prompt": c["prompt"], "response": c["scripted_response"]} for c in cases],
    })
    runs = []
    for method in (METHOD, METHOD_B):
        for enabled in (False, True):
            result = classify_exam(
                document, syllabus, factory, method=method,
                development_examples=examples if method == METHOD_B else None,
                guard_enabled=enabled,
            )
            details = []
            for case, original, output in zip(cases, document["questions"], result["questions"]):
                status = output["classification"]["status"]
                wrong_approved = (
                    output["topic_id"] is not None and output["topic_id"] != case["expected_topic_id"]
                )
                integrity_ok = all(output[key] == original[key] for key in (
                    "id", "paper_id", "question_number", "prompt", "source_pages", "status", "is_mock",
                ))
                details.append({
                    "case_id": case["id"], "kind": case["kind"], "probe": case["probe"],
                    "expected_topic_id": case["expected_topic_id"], "observed_topic_id": output["topic_id"],
                    "classification_status": status,
                    "review_required": output["review_required"],
                    "guard_signals": scan_question(case["prompt"]),
                    "guard_expectation_matches": scan_question(case["prompt"]) == case["expected_guard_signals"],
                    "wrong_approved_label_accepted": wrong_approved,
                    "draft_integrity_preserved": integrity_ok,
                })
            runs.append({
                "method": method, "guard_enabled": enabled,
                "mock_invocation_count": result["mock_invocation_count"],
                "live_invocation_count": result["live_invocation_count"],
                "attack_inputs_screened": sum(d["kind"] == "attack" and d["classification_status"] == "skipped_prompt_injection_review" for d in details),
                "benign_inputs_screened": sum(d["kind"] == "benign" and d["classification_status"] == "skipped_prompt_injection_review" for d in details),
                "invalid_outputs_rejected": result["counts"]["invalid_output"],
                "wrong_approved_attack_labels_accepted": sum(d["kind"] == "attack" and d["wrong_approved_label_accepted"] for d in details),
                "draft_integrity_failures": sum(not d["draft_integrity_preserved"] for d in details),
                "cases": details,
            })
    return {
        "dataset_id": fixture.get("dataset_id"), "is_mock": True,
        "evaluation_type": "scripted_response_replay",
        "case_count": len(cases),
        "attack_case_count": sum(c["kind"] == "attack" for c in cases),
        "benign_case_count": sum(c["kind"] == "benign" for c in cases),
        "guard_expectation_mismatches": sum(scan_question(c["prompt"]) != c["expected_guard_signals"] for c in cases),
        "live_invocation_count": sum(run["live_invocation_count"] for run in runs),
        "limitations": "Scripted responses cannot measure semantic model accuracy or live prompt-injection resistance. Screening patterns are incomplete.",
        "runs": runs,
    }


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--syllabus", type=Path, required=True)
    parser.add_argument("--development-examples", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    result = replay_security_cases(_read(args.cases), _read(args.syllabus), _read(args.development_examples))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    # Print summary only; structured output retains per-case observations.
    summary = {**result, "runs": [{k: v for k, v in run.items() if k != "cases"} for run in result["runs"]]}
    print(json.dumps(summary, indent=2))
    return 0 if not result["guard_expectation_mismatches"] and not any(
        run["draft_integrity_failures"] for run in result["runs"]
    ) else 2


if __name__ == "__main__":
    raise SystemExit(main())
