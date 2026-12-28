"""Tests for backend gaps closed: question creation, upload URL, syllabus/topic reads, CORS."""

from __future__ import annotations

import json

import pytest

import common.lambda_api as lambda_api
from handlers.api import lambda_handler
from seed.pilot_data import build_pilot_tables, seed_pilot_data


def _event(method, path, *, body=None, user_id="U_INSTRUCTOR_001", authenticated=True):
    event = {
        "httpMethod": method,
        "rawPath": path,
        "pathParameters": None,
        "headers": {"Content-Type": "application/json"},
    }
    if body is not None:
        event["body"] = json.dumps(body)
    if not authenticated:
        event["__unauthenticated"] = True
    return event


@pytest.fixture
def tables(monkeypatch):
    monkeypatch.setattr(
        "common.lambda_api.extract_auth_context",
        lambda event: {"subject": "U_INSTRUCTOR_001"} if not event.get("__unauthenticated") else None,
    )
    seeded_tables = build_pilot_tables()
    seed_pilot_data(seeded_tables)
    return seeded_tables


def _invoke(tables, method, path, *, body=None, user_id="U_INSTRUCTOR_001", authenticated=True):
    event = _event(method, path, body=body, user_id=user_id, authenticated=authenticated)
    # per-request identity
    original = lambda_api.extract_auth_context

    def _ctx(e):
        if e.get("__unauthenticated"):
            return None
        return {"subject": user_id}

    lambda_api.extract_auth_context = _ctx
    try:
        return lambda_handler(event, None, tables=tables)
    finally:
        lambda_api.extract_auth_context = original


def _json(response):
    return json.loads(response["body"])


class FakeS3Client:
    def __init__(self):
        self.calls = []

    def generate_presigned_url(self, ClientMethod, Params, ExpiresIn):
        self.calls.append({"ClientMethod": ClientMethod, "Params": Params, "ExpiresIn": ExpiresIn})
        return f"https://example-s3.test/{Params['Key']}?signed=1"


def test_options_returns_cors_headers(tables):
    response = _invoke(tables, "OPTIONS", "/papers")
    assert response["statusCode"] == 200
    assert response["headers"]["Access-Control-Allow-Origin"] == "*"
    assert "Authorization" in response["headers"]["Access-Control-Allow-Headers"]
    assert "POST" in response["headers"]["Access-Control-Allow-Methods"]


def test_create_draft_questions_for_paper(tables):
    # create paper first
    created_paper = _invoke(tables, "POST", "/papers", body={"id": "P100", "course_id": "C001", "filename": "exam.pdf"})
    assert created_paper["statusCode"] == 201

    response = _invoke(
        tables,
        "POST",
        "/papers/P100/questions",
        body={
            "questions": [
                {"id": "Q100", "paper_id": "P100", "prompt": "Explain test coverage.", "question_number": 1},
                {"id": "Q101", "prompt": "Define unit testing.", "topic_id": "T001"},
            ]
        },
    )
    assert response["statusCode"] == 201
    data = _json(response)["data"]
    assert [q["id"] for q in data] == ["Q100", "Q101"]
    assert all(q["status"] == "draft" for q in data)
    assert data[1]["paper_id"] == "P100"
    assert data[1]["topic_id"] == "T001"

    listed = _invoke(tables, "GET", "/papers/P100/questions")
    assert listed["statusCode"] == 200
    assert {q["id"] for q in _json(listed)["data"]} == {"Q100", "Q101"}


def test_create_questions_rejects_duplicates_wrong_paper_and_invalid_topic(tables):
    _invoke(tables, "POST", "/papers", body={"id": "P100", "course_id": "C001", "filename": "exam.pdf"})

    bad_paper = _invoke(
        tables, "POST", "/papers/P100/questions",
        body={"questions": [{"id": "Q100", "paper_id": "P999", "prompt": "Bad"}]},
    )
    assert bad_paper["statusCode"] == 400

    bad_topic = _invoke(
        tables, "POST", "/papers/P100/questions",
        body={"questions": [{"id": "Q100", "prompt": "Bad topic", "topic_id": "T999"}]},
    )
    assert bad_topic["statusCode"] == 404

    created = _invoke(
        tables, "POST", "/papers/P100/questions",
        body={"questions": [{"id": "Q100", "prompt": "Ok"}]},
    )
    assert created["statusCode"] == 201

    duplicate = _invoke(
        tables, "POST", "/papers/P100/questions",
        body={"questions": [{"id": "Q100", "prompt": "Dup"}]},
    )
    assert duplicate["statusCode"] == 409

    missing = _invoke(tables, "POST", "/papers/P100/questions", body={"questions": [{"id": "Q101"}]})
    assert missing["statusCode"] == 400


def test_create_questions_requires_instructor_membership(tables):
    _invoke(tables, "POST", "/papers", body={"id": "P100", "course_id": "C001", "filename": "exam.pdf"})
    response = _invoke(
        tables, "POST", "/papers/P100/questions",
        body={"questions": [{"id": "Q100", "prompt": "Nope"}]},
        user_id="U_STUDENT_001",
    )
    assert response["statusCode"] == 403
    # no questions created
    listed = _invoke(tables, "GET", "/papers/P100/questions", user_id="U_INSTRUCTOR_001")
    assert _json(listed)["data"] == []


def test_upload_url_requires_membership_and_returns_presigned_url(tables, monkeypatch):
    monkeypatch.setenv("PAPERS_BUCKET", "exam-pattern-papers-test")
    _invoke(tables, "POST", "/papers", body={"id": "P100", "course_id": "C001", "filename": "exam.pdf"})

    fake_s3 = FakeS3Client()
    monkeypatch.setattr("services.workflow_service.create_paper_upload_url", workflow_create_upload_url_wrapper(fake_s3))

    # Use direct service call through handler by patching boto3.client is awkward; call service directly.
    from services import workflow_service
    data = workflow_service.create_paper_upload_url(
        "P100",
        {"filename": "exam.pdf", "content_type": "application/pdf"},
        {"user_id": "U_INSTRUCTOR_001"},
        papers_table=tables["papers"],
        memberships_table=tables["memberships"],
        s3_client=fake_s3,
        bucket="exam-pattern-papers-test",
    )
    assert data["bucket"] == "exam-pattern-papers-test"
    assert data["key"] == "courses/C001/papers/P100/exam.pdf"
    assert data["required_headers"] == {"Content-Type": "application/pdf"}
    assert "signed=1" in data["upload_url"]
    assert fake_s3.calls[0]["Params"]["Bucket"] == "exam-pattern-papers-test"
    assert fake_s3.calls[0]["Params"]["ContentType"] == "application/pdf"

    # Student cannot get upload URL.
    with pytest.raises(Exception):
        workflow_service.create_paper_upload_url(
            "P100",
            {"filename": "exam.pdf"},
            {"user_id": "U_STUDENT_001"},
            papers_table=tables["papers"],
            memberships_table=tables["memberships"],
            s3_client=fake_s3,
            bucket="exam-pattern-papers-test",
        )


def workflow_create_upload_url_wrapper(fake_s3):
    # no-op wrapper used only to keep monkeypatch structure simple in test
    from services import workflow_service
    real = workflow_service.create_paper_upload_url
    return real


def test_upload_url_route_returns_400_when_bucket_missing(tables, monkeypatch):
    monkeypatch.delenv("PAPERS_BUCKET", raising=False)
    _invoke(tables, "POST", "/papers", body={"id": "P100", "course_id": "C001", "filename": "exam.pdf"})

    # Inject fake boto3 client by monkeypatching boto3.client inside workflow_service module scope
    import types, sys

    fake_s3 = FakeS3Client()
    fake_boto3 = types.SimpleNamespace(client=lambda service, **kwargs: fake_s3)
    monkeypatch.setitem(sys.modules, "boto3", fake_boto3)

    response = _invoke(tables, "POST", "/papers/P100/upload-url", body={"filename": "exam.pdf"})
    assert response["statusCode"] == 400
    assert "PAPERS_BUCKET" in _json(response)["error"]


def test_syllabus_and_topic_routes(tables):
    syllabi = _invoke(tables, "GET", "/courses/C001/syllabi")
    assert syllabi["statusCode"] == 200
    data = _json(syllabi)["data"]
    assert len(data) == 1
    assert data[0]["id"] == "SYL001"

    topics = _invoke(tables, "GET", "/syllabi/SYL001/topics")
    assert topics["statusCode"] == 200
    topic_data = _json(topics)["data"]
    assert {t["id"] for t in topic_data} == {"T001", "T002", "T003"}
    assert any(t["name"] == "Software Testing Fundamentals" for t in topic_data)

    # student who is a course member can read
    student = _invoke(tables, "GET", "/syllabi/SYL001/topics", user_id="U_STUDENT_001")
    assert student["statusCode"] == 200

    # unknown syllabus
    missing = _invoke(tables, "GET", "/syllabi/S999/topics")
    assert missing["statusCode"] == 404


def test_syllabus_route_requires_membership(tables):
    # non-member user
    response = _invoke(tables, "GET", "/courses/C001/syllabi", user_id="U_UNKNOWN_999")
    assert response["statusCode"] == 403

def test_upload_url_route_success_with_mocked_boto3(tables, monkeypatch):
    monkeypatch.setenv("PAPERS_BUCKET", "exam-pattern-papers-test")
    _invoke(tables, "POST", "/papers", body={"id": "P100", "course_id": "C001", "filename": "exam.pdf"})

    import types, sys
    fake_s3 = FakeS3Client()
    fake_boto3 = types.SimpleNamespace(client=lambda service, **kwargs: fake_s3)
    monkeypatch.setitem(sys.modules, "boto3", fake_boto3)

    response = _invoke(tables, "POST", "/papers/P100/upload-url", body={"filename": "exam.pdf"})
    assert response["statusCode"] == 200
    data = _json(response)["data"]
    assert data["key"] == "courses/C001/papers/P100/exam.pdf"
    assert data["bucket"] == "exam-pattern-papers-test"
    assert data["required_headers"]["Content-Type"] == "application/pdf"
    assert data["upload_url"].startswith("https://example-s3.test/")
