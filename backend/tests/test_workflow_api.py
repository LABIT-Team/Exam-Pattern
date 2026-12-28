"""End-to-end tests for Member 2 instructor workflow and API routes."""

from __future__ import annotations

import json
from copy import deepcopy

import pytest

from extraction_test_support import FakeTable
from handlers.api import lambda_handler
from seed.pilot_data import (
    INSTRUCTOR_ACTOR,
    QUESTION_TOPIC_ASSIGNMENTS,
    QUESTIONS,
    QUESTIONS_TO_PUBLISH,
    build_pilot_tables,
    get_pilot_summary,
    seed_pilot_data,
)
from services import extraction_ingestion_service, workflow_service


def _auth_context(user_id="U_INSTRUCTOR_001"):
    return {"subject": user_id}


def _event(method, path, *, body=None, path_params=None, authenticated=True):
    event = {
        "httpMethod": method,
        "rawPath": path,
        "pathParameters": path_params,
        "headers": {"Content-Type": "application/json"},
    }
    if body is not None:
        event["body"] = json.dumps(body)
    return event


@pytest.fixture
def tables(monkeypatch):
    monkeypatch.setattr("common.lambda_api.extract_auth_context", lambda event: _auth_context() if not event.get("__unauthenticated") else None)
    seeded_tables = build_pilot_tables()
    seed_pilot_data(seeded_tables)
    return seeded_tables


@pytest.fixture
def seeded(tables):
    return tables


def _invoke(tables, method, path, *, body=None, authenticated=True):
    event = _event(method, path, body=body)
    if not authenticated:
        event["__unauthenticated"] = True
    return lambda_handler(event, None, tables=tables)


def _json(response):
    return json.loads(response["body"])


def _extraction_result(job_id="P100-extraction", paper_id="P100", status="extracted"):
    text = "1. Explain test coverage."
    return {
        "schema_version": "1.0",
        "paper": {"paper_id": paper_id, "course_code": "SE", "source_type": "digital"},
        "status": status,
        "methods": ["pdfplumber"],
        "pages": [
            {
                "page_number": 1,
                "text": text,
                "method": "digital",
                "char_count": len(text),
                "line_count": 1,
                "quality_status": "ok",
                "quality_reasons": [],
                "question_numbers": [1],
            }
        ],
        "summary": {
            "page_count": 1,
            "ok_pages": 1,
            "needs_review_pages": 0,
            "rejected_pages": 0,
            "ocr_pages": 0,
        },
    }


# --- data model / seed verification ---

def test_pilot_seed_covers_all_seven_tables_and_states(seeded):
    summary = get_pilot_summary(seeded)
    assert summary["syllabus_status"] == "approved"
    assert set(summary["published_question_ids"]) == set(QUESTIONS_TO_PUBLISH)
    assert set(summary["draft_question_ids"]) == {q["id"] for q in QUESTIONS} - set(QUESTIONS_TO_PUBLISH)
    assert len(summary["processing_job_ids"]) == 3
    assert seeded["courses"].items
    assert seeded["memberships"].items
    assert seeded["syllabi"].items
    assert seeded["syllabus_topics"].items


def test_health_and_course_routes(seeded):
    health = _invoke(seeded, "GET", "/health", authenticated=False)
    assert health["statusCode"] == 200
    assert _json(health)["service"] == "ExamPattern-Backend-Lambda"

    courses = _invoke(seeded, "GET", "/courses")
    assert courses["statusCode"] == 200
    assert [c["id"] for c in _json(courses)["data"]] == ["C001"]

    course = _invoke(seeded, "GET", "/courses/C001")
    assert course["statusCode"] == 200
    assert _json(course)["data"]["name"] == "Software Engineering"

    assert _invoke(seeded, "GET", "/courses", authenticated=False)["statusCode"] == 403


# --- duplicate paper / job submissions ---

def test_post_papers_creates_paper_and_job_and_rejects_duplicates(tables):
    body = {"id": "P100", "course_id": "C001", "filename": "exam_2026.pdf"}
    created = _invoke(tables, "POST", "/papers", body=body)
    assert created["statusCode"] == 201
    assert _json(created)["data"]["status"] == "uploaded"
    assert ("P100",) in tables["papers"].items
    assert ("P100-extraction",) in tables["processing_jobs"].items

    duplicate = _invoke(tables, "POST", "/papers", body=body)
    assert duplicate["statusCode"] == 409
    assert tables["papers"].items[("P100",)]["filename"] == "exam_2026.pdf"
    assert len(tables["processing_jobs"].items) == 4  # 3 pilot jobs + P100-extraction

    # Duplicate job ID also rejected before any writes.
    conflict = _invoke(tables, "POST", "/papers", body={"id": "P101", "course_id": "C001", "job_id": "P100-extraction"})
    assert conflict["statusCode"] == 409
    assert ("P101",) not in tables["papers"].items


def test_post_papers_validates_missing_and_invalid_fields(tables):
    for body in (
        {"course_id": "C001"},
        {"id": "P100"},
        {"id": "", "course_id": "C001"},
        {"id": "P100", "course_id": "C999"},
        {"id": "P100", "course_id": "C001", "status": ""},
        "not-an-object",
    ):
        response = _invoke(tables, "POST", "/papers", body=body)
        assert response["statusCode"] in (400, 404)
    assert ("P100",) not in tables["papers"].items


# --- authorization / cross-course ---

def test_unauthorized_roles_and_cross_course_access_denied(tables, monkeypatch):
    _invoke(tables, "POST", "/papers", body={"id": "P100", "course_id": "C001"})
    monkeypatch.setattr("common.lambda_api.extract_auth_context", lambda event: _auth_context("U_STUDENT_001"))

    assert _invoke(tables, "POST", "/papers", body={"id": "P101", "course_id": "C001"})["statusCode"] == 403
    assert _invoke(tables, "POST", "/papers/P100/publish", body={"approved": True})["statusCode"] == 403
    assert _invoke(tables, "PATCH", "/questions/Q001", body={"prompt": "Changed"})["statusCode"] == 403

    # Student can read course published questions and paper status (course member).
    assert _invoke(tables, "GET", "/courses/C001/published-questions")["statusCode"] == 200

    # Instructor of C001 cannot access a paper in another course.
    from services import papers_service
    papers_service.create_paper({"id": "P999", "course_id": "C999", "status": "uploaded"}, table=tables["papers"])
    monkeypatch.setattr("common.lambda_api.extract_auth_context", lambda event: _auth_context("U_INSTRUCTOR_001"))
    assert _invoke(tables, "GET", "/papers/P999/status")["statusCode"] == 403
    assert _invoke(tables, "POST", "/papers/P999/publish", body={"approved": True})["statusCode"] == 403


def test_unauthenticated_requests_fail_closed(tables, seeded):
    for method, path, body in (
        ("POST", "/papers", {"id": "P100", "course_id": "C001"}),
        ("GET", "/papers/P001/status", None),
        ("GET", "/papers/P001/questions", None),
        ("PATCH", "/questions/Q001", {"prompt": "Changed"}),
        ("POST", "/papers/P001/publish", {"approved": True}),
        ("GET", "/courses/C001/published-questions", None),
    ):
        response = _invoke(seeded, method, path, body=body, authenticated=False)
        assert response["statusCode"] == 403
        assert "data" not in _json(response)


# --- question retrieval / correction / publication ---

def test_question_retrieval_and_instructor_correction(seeded):
    questions = _invoke(seeded, "GET", "/papers/P001/questions")
    assert questions["statusCode"] == 200
    assert {q["id"] for q in _json(questions)["data"]} == {q["id"] for q in QUESTIONS}

    corrected = _invoke(seeded, "PATCH", "/questions/Q001", body={"prompt": "Corrected prompt", "topic_id": "T001"})
    assert corrected["statusCode"] == 200
    assert _json(corrected)["data"]["prompt"] == "Corrected prompt"
    assert _json(corrected)["data"]["topic_id"] == "T001"
    assert _json(corrected)["data"]["status"] == "draft"

    # Invalid topic or unapproved syllabus topic is rejected; prompt unchanged on failure.
    rejected = _invoke(seeded, "PATCH", "/questions/Q001", body={"prompt": "Should not save", "topic_id": "T999"})
    assert rejected["statusCode"] == 404
    assert seeded["questions"].items[("Q001",)]["prompt"] == "Corrected prompt"

    # Published question cannot be corrected.
    assert _invoke(seeded, "PATCH", "/questions/Q002", body={"prompt": "Change published"})["statusCode"] == 409


def test_explicit_approval_required_for_publication(seeded):
    assert _invoke(seeded, "POST", "/papers/P001/publish", body={})["statusCode"] == 400
    assert _invoke(seeded, "POST", "/papers/P001/publish", body={"approved": False})["statusCode"] == 400
    assert seeded["papers"].items[("P001",)]["status"] == "uploaded"


def test_student_published_only_and_drafts_hidden(seeded):
    from common.lambda_api import extract_auth_context  # noqa: F401
    import common.lambda_api as lambda_api

    original = lambda_api.extract_auth_context
    lambda_api.extract_auth_context = lambda event: _auth_context("U_STUDENT_001")
    try:
        visible = _invoke(seeded, "GET", "/courses/C001/published-questions")
        assert visible["statusCode"] == 200
        data = _json(visible)["data"]
        assert {q["id"] for q in data} == set(QUESTIONS_TO_PUBLISH)
        assert all(q["status"] == "published" for q in data)
        assert "Q001" not in {q["id"] for q in data}
    finally:
        lambda_api.extract_auth_context = original


# --- full paper-to-publication workflow ---

def test_full_paper_to_publication_workflow(tables):
    # 1. Instructor creates paper + job.
    created = _invoke(tables, "POST", "/papers", body={"id": "P100", "course_id": "C001", "filename": "exam.pdf"})
    assert created["statusCode"] == 201

    # 2. Extraction result ingested as draft job data (published-questions still empty).
    status_before = _invoke(tables, "GET", "/papers/P100/status")
    assert status_before["statusCode"] == 200
    assert _json(status_before)["data"]["publication_status"] == "uploaded"

    extraction = _invoke(
        tables,
        "POST",
        "/papers/P100/extraction",
        body={"job_id": "P100-extraction", "extraction_result": _extraction_result()},
    )
    assert extraction["statusCode"] == 200
    assert _json(extraction)["data"]["extraction_status"] == "extracted"

    # Identical duplicate is idempotent; stale overwrite blocked.
    duplicate = _invoke(
        tables,
        "POST",
        "/papers/P100/extraction",
        body={"job_id": "P100-extraction", "extraction_result": _extraction_result()},
    )
    assert _json(duplicate)["data"]["idempotent"] is True
    stale = _invoke(
        tables,
        "POST",
        "/papers/P100/extraction",
        body={"job_id": "P100-extraction", "extraction_result": _extraction_result(status="failed")},
    )
    assert stale["statusCode"] == 409

    # 3. AI/instructor supplied draft question enters review (not created from page text).
    from services import questions_service
    questions_service.create_question(
        {"id": "Q100", "paper_id": "P100", "prompt": "Explain test coverage.", "status": "draft"},
        table=tables["questions"],
    )
    assert _invoke(tables, "GET", "/courses/C001/published-questions")["statusCode"] == 200
    assert "Q100" not in {q["id"] for q in _json(_invoke(tables, "GET", "/courses/C001/published-questions"))["data"]}

    # 4. Instructor corrects and explicitly approves publication.
    assert _invoke(tables, "PATCH", "/questions/Q100", body={"prompt": "Define test coverage.", "topic_id": "T001"})["statusCode"] == 200
    published = _invoke(tables, "POST", "/papers/P100/publish", body={"approved": True})
    assert published["statusCode"] == 200
    assert _json(published)["data"]["published_question_ids"] == ["Q100"]
    assert tables["papers"].items[("P100",)]["status"] == "published"

    # 5. Student sees only published question.
    import common.lambda_api as lambda_api
    original = lambda_api.extract_auth_context
    lambda_api.extract_auth_context = lambda event: _auth_context("U_STUDENT_001")
    try:
        visible = _json(_invoke(tables, "GET", "/courses/C001/published-questions"))["data"]
        assert "Q100" in {q["id"] for q in visible}
        assert all(q["status"] == "published" for q in visible)
        assert "Q001" not in {q["id"] for q in visible}
        assert next(q for q in visible if q["id"] == "Q100")["prompt"] == "Define test coverage."
    finally:
        lambda_api.extract_auth_context = original

    # Publication is idempotency-guarded (second publish rejected).
    assert _invoke(tables, "POST", "/papers/P100/publish", body={"approved": True})["statusCode"] == 409
