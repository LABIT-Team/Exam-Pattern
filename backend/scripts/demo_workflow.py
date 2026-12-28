"""Local paper-to-publication demonstration (no AWS, in-memory tables only).

Usage (from backend/):
  python scripts/demo_workflow.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = BACKEND_DIR / "src"
TESTS_DIR = BACKEND_DIR / "tests"
for path in (str(SRC_DIR), str(TESTS_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

import common.lambda_api as lambda_api  # noqa: E402
from handlers.api import lambda_handler  # noqa: E402
from seed.pilot_data import build_pilot_tables, seed_pilot_data  # noqa: E402
from services import extraction_ingestion_service  # noqa: E402


def _event(method, path, body=None, user_id="U_INSTRUCTOR_001"):
    lambda_api.extract_auth_context = lambda event: {"subject": user_id}
    event = {"httpMethod": method, "rawPath": path, "pathParameters": None, "headers": {}}
    if body is not None:
        event["body"] = json.dumps(body)
    return event


def _call(tables, method, path, body=None, user_id="U_INSTRUCTOR_001"):
    response = lambda_handler(_event(method, path, body, user_id), None, tables=tables)
    return response["statusCode"], json.loads(response["body"])


def main():
    tables = build_pilot_tables()
    seed_pilot_data(tables)

    steps = []

    body = {"id": "P100", "course_id": "C001", "course_code": "SE", "filename": "SE_final_2026.pdf"}
    steps.append(("POST /papers", _call(tables, "POST", "/papers", body)))
    steps.append(("POST /papers (duplicate)", _call(tables, "POST", "/papers", body)))
    steps.append(("GET /papers/P100/status", _call(tables, "GET", "/papers/P100/status")))

    text = "1. Explain test coverage."
    extraction_result = {
        "schema_version": "1.0",
        "paper": {"paper_id": "P100", "course_code": "SE", "source_type": "digital"},
        "status": "extracted",
        "methods": ["pdfplumber"],
        "pages": [{
            "page_number": 1,
            "text": text,
            "method": "digital",
            "char_count": len(text),
            "line_count": 1,
            "quality_status": "ok",
            "quality_reasons": [],
            "question_numbers": [1],
        }],
        "summary": {
            "page_count": 1,
            "ok_pages": 1,
            "needs_review_pages": 0,
            "rejected_pages": 0,
            "ocr_pages": 0,
        },
    }
    extraction_body = {"job_id": "P100-extraction", "extraction_result": extraction_result}
    steps.append(("POST /papers/P100/extraction", _call(tables, "POST", "/papers/P100/extraction", extraction_body)))
    steps.append(("POST /papers/P100/extraction (idempotent)", _call(tables, "POST", "/papers/P100/extraction", extraction_body)))
    eligibility = extraction_ingestion_service.select_ai_eligible_pages(extraction_result)
    steps.append(("AI eligibility (ok pages only)", (200, {"ok": True, "data": {
        "eligible_page_count": eligibility["eligible_page_count"],
        "ready_for_ai": eligibility["ready_for_ai"],
        "blocked": eligibility["blocked"],
    }})))

    # Structured draft questions supplied by instructor/external review component (not invented from page text).
    steps.append(("POST /papers/P100/questions", _call(tables, "POST", "/papers/P100/questions", {
        "questions": [{"id": "Q100", "paper_id": "P100", "prompt": "Explain test coverage.", "question_number": 1}]
    })))
    steps.append(("GET /courses/C001/syllabi", _call(tables, "GET", "/courses/C001/syllabi")))
    steps.append(("GET /syllabi/SYL001/topics", _call(tables, "GET", "/syllabi/SYL001/topics")))
    steps.append(("PATCH /questions/Q100", _call(tables, "PATCH", "/questions/Q100", {
        "prompt": "Define test coverage.", "topic_id": "T001"
    })))
    steps.append(("POST /papers/P100/publish (missing approval)", _call(tables, "POST", "/papers/P100/publish", {})))
    steps.append(("POST /papers/P100/publish", _call(tables, "POST", "/papers/P100/publish", {"approved": True})))
    steps.append(("GET /courses/C001/published-questions (student)", _call(
        tables, "GET", "/courses/C001/published-questions", user_id="U_STUDENT_001"
    )))
    steps.append(("PATCH /questions/Q001 (student blocked)", _call(
        tables, "PATCH", "/questions/Q001", {"prompt": "Unauthorized"}, user_id="U_STUDENT_001"
    )))

    for name, (status_code, payload) in steps:
        print(f"{name} -> {status_code} {json.dumps(payload)}")


if __name__ == "__main__":
    main()
