"""Internal Lambda entry point: segmentation, synthetic smoke test, and gated inference."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys

from ai.bedrock_client import BedrockClient
from ai.classifier import METHOD, classify_exam, _validate_syllabus
from ai.prompting import METHOD_B, METHOD_C
from ai.segmentation import segment_exam
from ai.veritas import classify_veritas, scripted_client_factory

FIXTURES = Path(__file__).resolve().parent / "fixtures"
CONTRACT_VERSION = "0.1"
MAX_EVENT_BYTES = 256_000
MAX_PAGES = 20
MAX_TEXT_CHARS = 64_000
MAX_QUESTIONS = 100
LIVE_MAX_CALLS = 3
# One call may consume the adapter's 5s connect and 30s read timeouts.
LIVE_MIN_MS_PER_CALL = 36_000
LIVE_BUFFER_MS = 4_000


def _read(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _error(code, message, *, service_error=None):
    error = {"code": code, "message": message}
    if service_error is not None:
        error["service_error"] = service_error
    return {"ok": False, "schema_version": CONTRACT_VERSION, "error": error}


def _ok(operation, result):
    return {"ok": True, "schema_version": CONTRACT_VERSION,
            "operation": operation, "result": result}


def _validate_document(document):
    if not isinstance(document, dict):
        raise ValueError("document must be an object")
    for field in ("paper_id", "course_id"):
        if not isinstance(document.get(field), str) or not document[field].strip():
            raise ValueError(f"{field} is required")
    if type(document.get("is_mock")) is not bool:
        raise ValueError("is_mock must be explicit")
    pages = document.get("pages")
    if not isinstance(pages, list) or not 1 <= len(pages) <= MAX_PAGES:
        raise ValueError("document must contain one to twenty extracted pages")
    if any(not isinstance(page, dict) or not isinstance(page.get("text"), str) for page in pages):
        raise ValueError("page text must be a string")
    if sum(len(page["text"]) for page in pages) > MAX_TEXT_CHARS:
        raise ValueError("extracted text exceeds the local limit")


def _segment(document):
    _validate_document(document)
    result = segment_exam(document)
    if result["question_count"] > MAX_QUESTIONS:
        raise ValueError("segmented record count exceeds the local limit")
    return result


def _smoke():
    # Fixed synthetic input and exact question/stage response fixture. Neither
    # caller text nor caller-provided mock labels are accepted for this operation.
    document = _segment(_read("veritas_demo_exam.json"))
    result = classify_veritas(
        document, _read("syllabus.json"),
        scripted_client_factory(_read("veritas_demo_responses.json")),
        development_examples=_read("prompt_dev_examples.json"),
        alias_fixture=_read("veritas_aliases.json"),
        guard_enabled=True,
    )
    return result


def process_event(event, context=None, *, live_enabled=False, client=None):
    """Handle trusted internal direct invocation; this is not an HTTP API."""
    if not isinstance(event, dict):
        return _error("INVALID_EVENT", "Expected an internal JSON object.")
    try:
        # Bound the serialized event before processing untrusted text.
        if len(json.dumps(event, ensure_ascii=True, allow_nan=False).encode("utf-8")) > MAX_EVENT_BYTES:
            return _error("EVENT_TOO_LARGE", "Event exceeds the configured size limit.")
    except (TypeError, ValueError, RecursionError):
        return _error("INVALID_EVENT", "Event must contain valid JSON.")
    operation = event.get("operation")
    if event.get("schema_version") != CONTRACT_VERSION:
        return _error("INVALID_EVENT", "Expected event schema version 0.1.")
    if operation == "smoke_test":
        if set(event) != {"schema_version", "operation"}:
            return _error("INVALID_EVENT", "Smoke test accepts no additional fields.")
        try:
            return _ok(operation, _smoke())
        except (ValueError, OSError, RuntimeError):
            return _error("SMOKE_FAILED", "Synthetic controller smoke test failed.")
    if operation not in ("segment", "classify"):
        return _error("INVALID_EVENT", "Unknown operation.")
    expected_keys = {"schema_version", "operation", "document"}
    if operation == "classify":
        expected_keys |= {"syllabus","method","max_calls","question_id"}
    if set(event) != expected_keys:
        return _error("INVALID_EVENT", "Event fields do not match the selected operation.")
    # Deployment configuration is trusted; the event cannot enable real inference.
    if operation == "classify" and live_enabled is not True:
        return _error("LIVE_DISABLED", "Live inference is disabled in this deployment.")
    try:
        segmented = _segment(event["document"])
    except (ValueError, TypeError, KeyError, RecursionError):
        return _error("INVALID_DOCUMENT", "Extracted pages or document metadata are invalid.")
    if operation == "segment":
        return _ok(operation, {**segmented, "inference_mode":"not_invoked", "live_invocation_count":0})

    syllabus, method, max_calls = event["syllabus"], event["method"], event["max_calls"]
    if not isinstance(method, str) or method not in ("A","B","C","D"):
        return _error("INVALID_EVENT", "Method must be A, B, C or D.")
    if type(max_calls) is not int or not 1 <= max_calls <= LIVE_MAX_CALLS:
        return _error("INVALID_EVENT", "Explicit max_calls must be one to three.")
    try:
        _validate_syllabus(syllabus)
        if (syllabus["course_id"] != segmented["course_id"]
                or syllabus["is_mock"] != segmented["is_mock"]):
            raise ValueError("mismatched source")
    except (ValueError, TypeError, KeyError):
        return _error("INVALID_SYLLABUS", "Expected matching, versioned syllabus data.")
    # Require a specific ID from a previous segmentation response. Preserve
    # the original identifier, hierarchy context and source-page references.
    question_id = event["question_id"]
    selected = [q for q in segmented["questions"] if q["id"] == question_id]
    if not isinstance(question_id,str) or len(selected) != 1:
        return _error("QUESTION_NOT_FOUND", "Select an exact question ID from the segmented document.")
    selection = {**segmented, "questions":selected, "question_count":1}
    # One selected question per live invocation. The backend schedules other
    # records explicitly after the production contract is agreed.
    # Prevent model calls if the configured Lambda timeout cannot accommodate
    # the reserved call budget. The mock deployment runs with a short timeout.
    if context is None or not callable(getattr(context,"get_remaining_time_in_millis",None)):
        return _error("INSUFFICIENT_TIME", "Live invocation requires Lambda deadline information.")
    required_time = (max_calls if method == "D" else 1) * LIVE_MIN_MS_PER_CALL + LIVE_BUFFER_MS
    if context.get_remaining_time_in_millis() < required_time:
        return _error("INSUFFICIENT_TIME", "Remaining execution time is below the reserved request budget.")

    try:
        runtime_client = client if client is not None else BedrockClient()
        if method == "D":
            result = classify_veritas(selection, syllabus, lambda _q,_stage: runtime_client,
                                      max_questions=1, max_calls=max_calls, guard_enabled=True)
        else:
            result = classify_exam(selection, syllabus, lambda _q: runtime_client,
                                   method={"A":METHOD,"B":METHOD_B,"C":METHOD_C}[method],
                                   max_questions=1, guard_enabled=True)
        if (result["mock_invocation_count"] != 0
                or result["live_invocation_count"] != result["generation_call_count"]):
            return _error("INFERENCE_PROVENANCE_ERROR", "Live mode cannot return mock generations.")
        result["selected_question_id"] = question_id
        result["source_question_count"] = segmented["question_count"]
        result["unprocessed_question_count"] = segmented["question_count"] - result["processed_question_count"]
        return _ok(operation, result)
    except Exception as exc:
        # Do not expose provider response text, request payloads, credentials
        # or exception messages. No retry or automatic mock substitution.
        response = getattr(exc, "response", None)
        service_code = response.get("Error", {}).get("Code") if isinstance(response,dict) else None
        if not isinstance(service_code,str) or not re.fullmatch(r"[A-Za-z0-9_]{1,80}",service_code):
            service_code = None
        return _error("INFERENCE_FAILED", "Classification could not complete; no draft labels were returned.",
                      service_error=service_code)


def lambda_handler(event, context):
    """AWS Lambda handler; live disabled unless deployment explicitly enables it."""
    return process_event(event, context, live_enabled=os.getenv("AI_ENABLE_LIVE","false").lower() == "true")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        event = json.loads(args.event.read_text(encoding="utf-8-sig"))
        # Local CLI is deliberately non-live, regardless of ambient environment.
        result = process_event(event)
        rendered = json.dumps(result,indent=2,ensure_ascii=True)
        if args.output:
            args.output.parent.mkdir(parents=True,exist_ok=True)
            args.output.write_text(rendered+"\n",encoding="utf-8")
        print(rendered)
        return 0 if result["ok"] else 2
    except (OSError,ValueError) as exc:
        print(f"Handler test failed: {exc}",file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
