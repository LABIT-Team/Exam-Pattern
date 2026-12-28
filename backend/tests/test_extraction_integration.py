"""Integration tests for Member 3's extraction_result.v1 contract."""

from __future__ import annotations

from copy import deepcopy

import pytest

from common.errors import AccessDeniedError, InvalidStateError, NotFoundError, ValidationError
from extraction_test_support import FakeTable
from services import courses_service, memberships_service, papers_service, processing_jobs_service, questions_service
from services.extraction_ingestion_service import (
    EXTRACTION_STATUS_TO_JOB_STATUS,
    check_processing_limits,
    get_extraction_result_for_job,
    map_extraction_status_to_job_status,
    record_extraction_result,
    select_ai_eligible_pages,
)
from services.extraction_validation import validate_extraction_result
from services.publishing import student_visible_questions


def _page(page_number=1, *, text="1. Define a limit.", quality_status="ok", reasons=None, question_numbers=None):
    reasons = reasons if reasons is not None else []
    question_numbers = question_numbers if question_numbers is not None else [1]
    return {
        "page_number": page_number,
        "text": text,
        "method": "digital" if quality_status == "ok" else "ocr",
        "char_count": len(text),
        "line_count": 0 if text == "" else len(text.splitlines()),
        "quality_status": quality_status,
        "quality_reasons": list(reasons),
        "question_numbers": list(question_numbers),
    }


def _result(*, status="extracted", pages=None, paper_id="P001", course_code="MATH101"):
    pages = pages if pages is not None else [_page(1)]
    return {
        "schema_version": "1.0",
        "paper": {
            "paper_id": paper_id,
            "course_code": course_code,
            "source_type": "digital",
            "term": "2026-1",
            "exam_type": "midterm",
            "language": "en",
            "authorized_by": None,
        },
        "status": status,
        "methods": ["pdfplumber"],
        "pages": pages,
        "summary": {
            "page_count": len(pages),
            "ok_pages": sum(1 for p in pages if p["quality_status"] == "ok"),
            "needs_review_pages": sum(1 for p in pages if p["quality_status"] == "needs_review"),
            "rejected_pages": sum(1 for p in pages if p["quality_status"] == "rejected"),
            "ocr_pages": 0,
        },
    }


@pytest.fixture
def tables():
    return {
        "courses": FakeTable(["id"]),
        "papers": FakeTable(["id"]),
        "jobs": FakeTable(["id"]),
        "memberships": FakeTable(["course_id", "user_id"]),
        "questions": FakeTable(["id"]),
    }


@pytest.fixture
def setup(tables):
    courses_service.create_course(
        {"id": "C001", "code": "MATH101", "name": "Calculus"}, table=tables["courses"]
    )
    papers_service.create_paper(
        {"id": "P001", "course_id": "C001", "course_code": "MATH101", "status": "uploaded"},
        table=tables["papers"],
    )
    processing_jobs_service.create_processing_job(
        {"id": "J001", "paper_id": "P001", "status": "queued"}, table=tables["jobs"]
    )
    memberships_service.create_membership(
        {"course_id": "C001", "user_id": "U001", "role": "instructor"},
        table=tables["memberships"],
    )
    return {
        "actor": {"user_id": "U001"},
        "kwargs": {
            "job_table": tables["jobs"],
            "papers_table": tables["papers"],
            "courses_table": tables["courses"],
            "memberships_table": tables["memberships"],
        },
    }


def test_valid_extraction_result_preserved_as_draft(tables, setup):
    payload = _result(pages=[_page(1), _page(2, text="2. Compute the derivative.")])
    original = deepcopy(payload)

    outcome = record_extraction_result("J001", "P001", payload, actor=setup["actor"], **setup["kwargs"])

    assert outcome["ok"] is True
    assert outcome["idempotent"] is False
    assert outcome["extraction_status"] == "extracted"
    assert outcome["job_status"] == EXTRACTION_STATUS_TO_JOB_STATUS["extracted"]
    assert outcome["attempt"] == 1
    assert get_extraction_result_for_job("J001", job_table=tables["jobs"])["extraction_result"] == original

    stored_job = processing_jobs_service.get_processing_job("J001", table=tables["jobs"])
    assert stored_job["extraction_result"] == original
    assert stored_job["extraction_summary"] == original["summary"]
    assert stored_job["extraction_recorded_at"]
    assert stored_job["extraction_error"] is None
    # Publication status on paper is untouched.
    assert papers_service.get_paper("P001", table=tables["papers"])["status"] == "uploaded"
    # No question records auto-created.
    assert questions_service.list_questions_for_paper("P001", table=tables["questions"]) == []


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: r.update({"schema_version": "2.0"}),
        lambda r: r.update({"status": "unknown"}),
        lambda r: r.update({"methods": "pdfplumber"}),
        lambda r: r["paper"].update({"source_type": "invalid"}),
        lambda r: r["pages"][0].update({"quality_status": "unknown"}),
        lambda r: r["pages"][0].update({"char_count": 999}),
        lambda r: r["pages"][0].update({"line_count": 999}),
        lambda r: r["pages"][0].update({"page_number": 2}),
        lambda r: r["pages"][0].update({"question_numbers": ["1"]}),
        lambda r: r["summary"].update({"ok_pages": 5}),
        lambda r: r["summary"].update({"ocr_pages": -1}),
    ],
)
def test_invalid_schema_rejected(tables, setup, mutate):
    payload = _result()
    mutate(payload)

    with pytest.raises(ValidationError):
        record_extraction_result("J001", "P001", payload, actor=setup["actor"], **setup["kwargs"])

    assert "extraction_result" not in processing_jobs_service.get_processing_job("J001", table=tables["jobs"])


@pytest.mark.parametrize(
    "field",
    ["schema_version", "paper", "status", "methods", "pages", "summary"],
)
def test_missing_required_top_level_fields_rejected(tables, setup, field):
    payload = _result()
    del payload[field]

    with pytest.raises(ValidationError):
        record_extraction_result("J001", "P001", payload, actor=setup["actor"], **setup["kwargs"])


@pytest.mark.parametrize(
    "field",
    ["paper_id", "course_code", "source_type"],
)
def test_missing_required_paper_fields_rejected(tables, setup, field):
    payload = _result()
    del payload["paper"][field]

    with pytest.raises(ValidationError):
        record_extraction_result("J001", "P001", payload, actor=setup["actor"], **setup["kwargs"])


@pytest.mark.parametrize(
    "field",
    ["page_number", "text", "method", "char_count", "line_count", "quality_status", "quality_reasons", "question_numbers"],
)
def test_missing_required_page_fields_rejected(tables, setup, field):
    payload = _result()
    del payload["pages"][0][field]

    with pytest.raises(ValidationError):
        record_extraction_result("J001", "P001", payload, actor=setup["actor"], **setup["kwargs"])


@pytest.mark.parametrize(
    "field",
    ["page_count", "ok_pages", "needs_review_pages", "rejected_pages", "ocr_pages"],
)
def test_missing_required_summary_fields_rejected(tables, setup, field):
    payload = _result()
    del payload["summary"][field]

    with pytest.raises(ValidationError):
        record_extraction_result("J001", "P001", payload, actor=setup["actor"], **setup["kwargs"])


@pytest.mark.parametrize("status", ["extracted", "needs_review", "failed"])
def test_all_three_extraction_statuses_stored_distinctly(tables, setup, status):
    result = _result(status=status, pages=[_page(1, quality_status="needs_review", reasons=["low_text"])])

    outcome = record_extraction_result("J001", "P001", result, actor=setup["actor"], **setup["kwargs"])

    assert outcome["extraction_status"] == status
    assert outcome["job_status"] == map_extraction_status_to_job_status(status)
    stored = processing_jobs_service.get_processing_job("J001", table=tables["jobs"])
    assert stored["extraction_status"] == status
    assert stored["status"] == outcome["job_status"]
    assert stored["extraction_result"]["status"] == status
    assert stored["extraction_error"] == ("Extraction failed" if status == "failed" else None)
    assert papers_service.get_paper("P001", table=tables["papers"])["status"] == "uploaded"


def test_page_quality_filtering_and_ai_limits(tables, setup):
    ok_text = "1. Define a limit."
    pages = [
        _page(1, text=ok_text, quality_status="ok", question_numbers=[1]),
        _page(2, text="2. Blurry page", quality_status="needs_review", reasons=["some_garbled_chars"], question_numbers=[2]),
        _page(3, text="", quality_status="rejected", reasons=["empty_page"], question_numbers=[]),
    ]
    result = _result(status="needs_review", pages=pages)
    record_extraction_result("J001", "P001", result, actor=setup["actor"], **setup["kwargs"])

    selection = select_ai_eligible_pages(result)

    assert selection["blocked"] is False
    assert selection["ready_for_ai"] is False  # status needs_review / withheld pages
    assert [p["page_number"] for p in selection["eligible_pages"]] == [1]
    assert selection["eligible_text_chars"] == len(ok_text)
    # Questionable/rejected pages remain available in stored result with metadata.
    stored = get_extraction_result_for_job("J001", job_table=tables["jobs"])["extraction_result"]
    assert stored["pages"][1]["quality_reasons"] == ["some_garbled_chars"]
    assert stored["pages"][2]["quality_reasons"] == ["empty_page"]
    assert stored["pages"][1]["question_numbers"] == [2]


def test_ai_limits_report_clear_blocker_without_truncation():
    # Exactly at the limit is allowed; above the limit is blocked without truncation.
    pages = [_page(i, text="1. Define a limit.") for i in range(1, 21)]
    selection = select_ai_eligible_pages(_result(pages=pages))
    assert selection["blocked"] is False
    assert selection["ready_for_ai"] is True
    assert selection["eligible_page_count"] == 20

    # 21 ok pages, or >64,000 chars, must block without silently truncating.
    over_pages = _result(pages=[_page(i, text="1. Define a limit.") for i in range(1, 22)])
    assert select_ai_eligible_pages(over_pages)["blocked"] is True
    long_text = "a" * 64001
    over_chars = _result(pages=[_page(1, text=long_text)])
    selection_chars = select_ai_eligible_pages(over_chars)
    assert selection_chars["blocked"] is True
    assert selection_chars["eligible_text_chars"] == 64001
    assert any("64000" in blocker for blocker in selection_chars["blockers"])


def test_duplicate_identical_submission_is_idempotent(tables, setup):
    payload = _result()
    first = record_extraction_result("J001", "P001", payload, actor=setup["actor"], **setup["kwargs"])
    updates_before = tables["jobs"].update_count
    second = record_extraction_result("J001", "P001", deepcopy(payload), actor=setup["actor"], **setup["kwargs"])

    assert first["idempotent"] is False
    assert second["idempotent"] is True
    assert second["attempt"] == 1
    assert tables["jobs"].update_count == updates_before


def test_stale_result_cannot_overwrite_successful_result(tables, setup):
    record_extraction_result("J001", "P001", _result(), actor=setup["actor"], **setup["kwargs"])
    stale = _result(status="failed")

    with pytest.raises(InvalidStateError):
        record_extraction_result("J001", "P001", stale, actor=setup["actor"], **setup["kwargs"])

    stored = processing_jobs_service.get_processing_job("J001", table=tables["jobs"])
    assert stored["extraction_status"] == "extracted"


def test_explicit_retry_safely_replaces_successful_result(tables, setup):
    record_extraction_result("J001", "P001", _result(), actor=setup["actor"], **setup["kwargs"])
    retry = _result(status="needs_review", pages=[_page(1, quality_status="needs_review", reasons=["low_text"])])

    outcome = record_extraction_result(
        "J001", "P001", retry, actor=setup["actor"], allow_retry=True, **setup["kwargs"]
    )

    assert outcome["idempotent"] is False
    assert outcome["attempt"] == 2
    assert outcome["extraction_status"] == "needs_review"
    stored = processing_jobs_service.get_processing_job("J001", table=tables["jobs"])
    assert stored["extraction_status"] == "needs_review"
    assert stored["extraction_attempt"] == 2
    assert stored["extraction_result"] == retry


def test_retry_after_failed_extraction_succeeds_without_explicit_allow_retry(tables, setup):
    failed = _result(status="failed", pages=[_page(1, text="", quality_status="rejected", reasons=["empty_page"], question_numbers=[])])
    record_extraction_result("J001", "P001", failed, actor=setup["actor"], **setup["kwargs"])

    retry = _result()
    outcome = record_extraction_result("J001", "P001", retry, actor=setup["actor"], **setup["kwargs"])

    assert outcome["extraction_status"] == "extracted"
    assert outcome["attempt"] == 2
    assert processing_jobs_service.get_processing_job("J001", table=tables["jobs"])["extraction_error"] is None


def test_incorrect_paper_job_association_rejected(tables, setup):
    papers_service.create_paper(
        {"id": "P002", "course_id": "C001", "status": "uploaded"}, table=tables["papers"]
    )
    processing_jobs_service.create_processing_job(
        {"id": "J002", "paper_id": "P002", "status": "queued"}, table=tables["jobs"]
    )

    with pytest.raises(InvalidStateError):
        record_extraction_result("J001", "P002", _result(paper_id="P002"), actor=setup["actor"], **setup["kwargs"])

    with pytest.raises(InvalidStateError):
        record_extraction_result("J001", "P001", _result(paper_id="P002"), actor=setup["actor"], **setup["kwargs"])

    with pytest.raises(InvalidStateError):
        record_extraction_result("J002", "P001", _result(), actor=setup["actor"], **setup["kwargs"])


def test_failed_extraction_preserves_failure_and_pages(tables, setup):
    failed_pages = [_page(1, text="", quality_status="rejected", reasons=["empty_page"], question_numbers=[])]
    failed = _result(status="failed", pages=failed_pages)

    record_extraction_result("J001", "P001", failed, actor=setup["actor"], **setup["kwargs"])
    stored = get_extraction_result_for_job("J001", job_table=tables["jobs"])

    assert stored["extraction_status"] == "failed"
    assert stored["extraction_error"] == "Extraction failed"
    assert stored["extraction_result"] == failed
    assert stored["extraction_result"]["pages"][0]["quality_reasons"] == ["empty_page"]
    assert select_ai_eligible_pages(failed)["eligible_pages"] == []


def test_instructor_membership_enforced_and_fails_closed(tables, setup):
    memberships_service.create_membership(
        {"course_id": "C001", "user_id": "U002", "role": "student"},
        table=tables["memberships"],
    )

    # Student cannot submit extraction results.
    with pytest.raises(AccessDeniedError):
        record_extraction_result("J001", "P001", _result(), actor={"user_id": "U002"}, **setup["kwargs"])

    # Missing trusted identity fails closed.
    with pytest.raises(AccessDeniedError):
        record_extraction_result("J001", "P001", _result(), actor=None, **setup["kwargs"])

    # Missing membership context fails closed.
    kwargs_without_memberships = {k: v for k, v in setup["kwargs"].items() if k != "memberships_table"}
    with pytest.raises(AccessDeniedError):
        record_extraction_result("J001", "P001", _result(), actor=setup["actor"], **kwargs_without_memberships)

    assert "extraction_result" not in processing_jobs_service.get_processing_job("J001", table=tables["jobs"])


def test_draft_questions_and_instructor_only_publication_student_visible(tables, setup):
    questions_service.create_question(
        {"id": "Q001", "paper_id": "P001", "prompt": "Define a limit."},
        table=tables["questions"],
    )
    assert questions_service.get_question("Q001", table=tables["questions"])["status"] == "draft"
    assert questions_service.list_published_questions_for_paper("P001", table=tables["questions"]) == []
    assert student_visible_questions(questions_service.list_questions_for_paper("P001", table=tables["questions"])) == []

    # Student cannot publish.
    memberships_service.create_membership(
        {"course_id": "C001", "user_id": "U002", "role": "student"},
        table=tables["memberships"],
    )
    with pytest.raises(AccessDeniedError):
        questions_service.publish_question_for_course(
            "Q001",
            {"user_id": "U002"},
            course_id="C001",
            questions_table=tables["questions"],
            papers_table=tables["papers"],
            memberships_table=tables["memberships"],
        )

    # Instructor can publish with trusted membership context.
    published = questions_service.publish_question_for_course(
        "Q001",
        setup["actor"],
        course_id="C001",
        questions_table=tables["questions"],
        papers_table=tables["papers"],
        memberships_table=tables["memberships"],
    )
    assert published["status"] == "published"
    visible = questions_service.list_published_questions_for_paper("P001", table=tables["questions"])
    assert [q["id"] for q in visible] == ["Q001"]


def test_missing_job_or_paper_raises_not_found(tables, setup):
    with pytest.raises(NotFoundError):
        record_extraction_result("missing", "P001", _result(), actor=setup["actor"], **setup["kwargs"])

    with pytest.raises(NotFoundError):
        record_extraction_result("J001", "missing", _result(), actor=setup["actor"], **setup["kwargs"])


def test_processing_limits_block_oversized_papers_explicitly(tables, setup):
    too_many_pages = _result(pages=[_page(i, text="1. Define a limit.") for i in range(1, 52)])
    limits = check_processing_limits(too_many_pages)
    assert limits["blocked"] is True
    assert any("50" in blocker for blocker in limits["blockers"])

    with pytest.raises(ValidationError):
        record_extraction_result("J001", "P001", too_many_pages, actor=setup["actor"], **setup["kwargs"])

    size_blocked = check_processing_limits(_result(), source_size_bytes=10 * 1024 * 1024 + 1)
    assert size_blocked["blocked"] is True
    assert any("10485760" in blocker for blocker in size_blocked["blockers"])

    with pytest.raises(ValidationError):
        record_extraction_result(
            "J001", "P001", _result(), actor=setup["actor"], source_size_bytes=10 * 1024 * 1024 + 1, **setup["kwargs"]
        )

    assert "extraction_result" not in processing_jobs_service.get_processing_job("J001", table=tables["jobs"])


def test_validate_extraction_result_returns_independent_copy():
    payload = _result()
    validated = validate_extraction_result(payload)
    assert validated == payload
    validated["pages"][0]["text"] = "changed"
    assert payload["pages"][0]["text"] != "changed"
