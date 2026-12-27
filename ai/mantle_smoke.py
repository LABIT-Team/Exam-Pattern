"""Run one explicitly authorized synthetic Method C classification via Mantle."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from ai.classifier import classify_exam
from ai.mantle_client import MantleClient, AVAILABILITY_MODEL_ID, REGION
from ai.prompting import METHOD_C
from ai.segmentation import segment_exam

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SMOKE_OUTPUT_TOKENS = 128


def run_method_c(client):
    document = segment_exam({
        "paper_id": "SYNTH-MANTLE-SMOKE",
        "course_id": "SYNTH-DSA",
        "is_mock": True,
        "pages": [{"page_number": 1,
                   "text": "1. Explain how binary search locates an item in a sorted array."}],
    })
    syllabus = json.loads((FIXTURES / "syllabus.json").read_text(encoding="utf-8"))
    result = classify_exam(document, syllabus, lambda _: client,
                           method=METHOD_C, guard_enabled=True, max_questions=1,
                           max_output_tokens=SMOKE_OUTPUT_TOKENS)
    question = result["questions"][0]
    return {
        "test": "mantle_method_c_synthetic_smoke",
        "expected_topic_id": "T02",
        "classification_correct": question["topic_id"] == "T02",
        "request_attempts": client.attempts,
        "output_token_limit_per_request": SMOKE_OUTPUT_TOKENS,
        "provider_diagnostics": client.last_diagnostics,
        "result": result,
    }


def verify_access(profile):
    """Developer-only read checks; never change the plan or create subscriptions."""
    import boto3
    session = boto3.Session(profile_name=profile, region_name=REGION)
    plan = session.client("freetier").get_account_plan_state()
    if plan.get("accountPlanType") != "FREE" or plan.get("accountPlanStatus") != "ACTIVE":
        raise RuntimeError("Active Free Plan not confirmed.")
    access = session.client("bedrock").get_foundation_model_availability(
        modelId=AVAILABILITY_MODEL_ID)
    if (access.get("authorizationStatus") != "AUTHORIZED"
            or access.get("entitlementAvailability") != "AVAILABLE"
            or access.get("regionAvailability") != "AVAILABLE"):
        raise RuntimeError("GPT-OSS-20B authorization or availability not confirmed.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--profile")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if not args.live or not args.profile:
        parser.error("Use explicit --live and --profile for the single inference test.")
    if args.output and args.output.exists():
        parser.error("Choose a fresh output file to preserve prior evidence.")
    try:
        verify_access(args.profile)
        client = MantleClient(profile=args.profile, max_calls=1)
        report = run_method_c(client)
        rendered = json.dumps(report, indent=2, ensure_ascii=True)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open("x", encoding="utf-8") as handle:
                handle.write(rendered + "\n")
        print(rendered)
        print("Account verification after inference:")
        verify_access(args.profile)
        print("Active Free Plan confirmed.")
        return 0 if report["classification_correct"] else 2
    except Exception as exc:
        # Do not expose credentials or provider response contents in logs.
        from ai.mantle_client import MantleInferenceError
        if isinstance(exc, (MantleInferenceError, RuntimeError)):
            print(f"Mantle smoke stopped: {exc}", file=sys.stderr)
        else:
            print(f"Mantle smoke stopped ({type(exc).__name__}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
