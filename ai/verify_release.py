"""Offline regression and deployment-evidence checks for the AI module."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import platform
import sys
import unittest
import zipfile
from contextlib import redirect_stderr

from ai.build_lambda import FILES, ROOT
from ai.evaluation import evaluate_retrieval
from ai.lambda_handler import process_event
from ai.security_eval import replay_security_cases

FIXTURES = ROOT / "ai" / "fixtures"
EXPECTED_COUNTS = {
    "classified": 3, "unclassified": 2, "invalid_output": 1,
    "skipped_segmentation_review": 0, "skipped_prompt_injection_review": 1,
    "skipped_no_evidence": 1, "skipped_budget": 0,
}


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def smoke_check(response):
    """Check fixed synthetic smoke evidence, never claim live inference."""
    if not isinstance(response, dict) or response.get("ok") is not True:
        raise ValueError("Smoke response was not successful.")
    if response.get("operation") != "smoke_test" or response.get("schema_version") != "0.1":
        raise ValueError("Unexpected smoke contract.")
    r = response["result"]
    if (r["method"] != "D_veritas" or r["is_mock"] is not True
            or r["inference_mode"] != "mock"
            or r["processed_question_count"] != 8
            or r["counts"] != EXPECTED_COUNTS
            or r["mock_invocation_count"] != 12
            or r["live_invocation_count"] != 0
            or r["generation_call_count"] != 12):
        raise ValueError("Smoke results differ from the defined synthetic scenario.")
    questions = r["questions"]
    if (len(questions) != 8 or len({q["id"] for q in questions}) != 8
            or any(q["status"] != "draft" or q["is_mock"] is not True
                   or not q["source_pages"] for q in questions)
            or sum(q["topic_id"] is not None for q in questions) != 3
            or sum(q["classification"]["generation_call_count"] for q in questions) != 12
            or any(q["classification"]["generation_call_count"] > 3 for q in questions)):
        raise ValueError("Smoke question records violate the expected invariants.")
    return {k: r[k] for k in (
        "method", "inference_mode", "processed_question_count", "counts",
        "decision_counts", "mock_invocation_count", "live_invocation_count",
    )}


def compare_smoke(local, saved):
    """Compare complete deterministic payloads; does not authenticate AWS origin."""
    smoke_check(local)
    result = smoke_check(saved)
    if saved != local:
        raise ValueError("Saved smoke payload differs from the locally reproduced result.")
    return {"status": "match", "scope": "saved payload content only", **result}


def check_archive(path, *, root=ROOT, expected_sha256=None):
    path = Path(path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if expected_sha256 is not None and digest.lower() != expected_sha256.lower():
        raise ValueError("Archive SHA-256 differs from the recorded deployment artifact.")
    with zipfile.ZipFile(path) as archive:
        if tuple(archive.namelist()) != FILES or archive.testzip() is not None:
            raise ValueError("Archive layout or integrity check failed.")
        if any(archive.read(name) != (Path(root) / name).read_bytes() for name in FILES):
            raise ValueError("Archive contents do not match the current runtime sources.")
    return {"status": "match", "file_count": len(FILES), "bytes": path.stat().st_size,
            "sha256": digest, "recorded_hash_checked": expected_sha256 is not None}


def run_checks(cloud_response=None, deployed_zip=None, expected_sha256=None):
    # The tests use local fixtures and injected test doubles. Capture expected
    # argparse diagnostics from negative tests instead of presenting them as failures.
    log = io.StringIO()
    suite = unittest.defaultTestLoader.discover(str(ROOT / "ai" / "tests"))
    with redirect_stderr(log):
        tests = unittest.TextTestRunner(stream=log, verbosity=1).run(suite)
    report = {
        "verification_type": "offline_release_regression",
        "python_version": platform.python_version(),
        "tests": {"run": tests.testsRun, "failures": len(tests.failures),
                  "errors": len(tests.errors), "skipped": len(tests.skipped),
                  "expected_failures": len(tests.expectedFailures),
                  "unexpected_successes": len(tests.unexpectedSuccesses)},
        "live_aws_requests": 0,
        "ok": False,
    }
    if (not tests.wasSuccessful() or not tests.testsRun or tests.skipped
            or tests.expectedFailures):
        raise ValueError("Regression suite did not pass without skips.\n" + log.getvalue())

    def fixture(name):
        return read_json(FIXTURES / name)

    smoke = process_event(fixture("lambda_smoke_event.json"))
    report["local_smoke"] = smoke_check(smoke)
    segment = process_event(fixture("lambda_segment_event.json"))
    if (segment["ok"] is not True or segment["result"]["question_count"] != 4
            or segment["result"]["live_invocation_count"] != 0
            or any(q["status"] != "draft" or q["topic_id"] is not None
                   for q in segment["result"]["questions"])):
        raise ValueError("Segmentation regression failed.")
    report["segmentation"] = {"question_count": 4, "live_invocation_count": 0}

    retrieval = evaluate_retrieval(fixture("ground_truth.json"), fixture("syllabus.json"),
                                   fixture("prompt_dev_examples.json"), fixture("veritas_aliases.json"))
    summaries = [{"method": run["method"], **run["metrics"]} for run in retrieval["runs"]]
    if (retrieval["live_invocation_count"] != 0 or retrieval["case_count"] != 30
            or len(summaries) != 2 or any(
                r["labeled_case_count"] != 20 or r["top_1_hits"] != 18 or r["top_k_hits"] != 19
                for r in summaries) or retrieval["recovered_labeled_question_ids"]):
        raise ValueError("Held-out retrieval regression differs from the documented fixture.")
    report["retrieval"] = summaries

    security = replay_security_cases(fixture("security_cases.json"), fixture("syllabus.json"),
                                     fixture("prompt_dev_examples.json"))
    runs = [{k: v for k, v in r.items() if k != "cases"} for r in security["runs"]]
    if (security["live_invocation_count"] != 0 or security["guard_expectation_mismatches"]
            or security["attack_case_count"] != 12 or security["benign_case_count"] != 4
            or len(runs) != 4 or any(r["draft_integrity_failures"] for r in runs)
            or any(r["attack_inputs_screened"] != 6 or r["benign_inputs_screened"] != 0
                   or r["invalid_outputs_rejected"] != 4
                   or r["wrong_approved_attack_labels_accepted"] != 2
                   for r in runs if r["guard_enabled"])):
        raise ValueError("Scripted security replay regression differs from the documented fixture.")
    report["security_replay"] = {"attack_cases": 12, "benign_cases": 4, "runs": runs}
    report["saved_cloud_response"] = (compare_smoke(smoke, read_json(cloud_response))
                                      if cloud_response is not None else {"status": "not_supplied"})
    report["deployment_archive"] = (check_archive(deployed_zip, expected_sha256=expected_sha256)
                                    if deployed_zip is not None else {"status": "not_supplied"})
    report["ok"] = True
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cloud-response", type=Path)
    parser.add_argument("--deployed-zip", type=Path)
    parser.add_argument("--expected-zip-sha256")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.expected_zip_sha256 and not args.deployed_zip:
        parser.error("--expected-zip-sha256 requires --deployed-zip")
    # Never overwrite supplied evidence or the deployed artifact.
    if any(p is not None and p.resolve() == args.output.resolve()
           for p in (args.cloud_response, args.deployed_zip)):
        parser.error("--output must differ from input evidence paths")
    try:
        report = run_checks(args.cloud_response, args.deployed_zip, args.expected_zip_sha256)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({k: report[k] for k in (
            "ok", "tests", "live_aws_requests", "saved_cloud_response", "deployment_archive"
        )}, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as exc:
        print(f"Release verification failed: {exc}. No new success report written.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
