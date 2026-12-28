"""Instructor workflow services: paper creation, status, question review, publication.

Uses only existing repositories/services and the existing trusted-identity
interface (`common.lambda_api.extract_auth_context`). Fails closed when trusted
identity or course membership context is missing.

Status model:
- publication status: `paper.status` (`uploaded` ... `published`) and
  `question.status` (`draft` -> `published`)
- extraction status: separate `processing_jobs.extraction_status` fields
  managed by `services.extraction_ingestion_service`
"""

from __future__ import annotations

import os
from copy import deepcopy
from typing import Any

from common.errors import AccessDeniedError, InvalidStateError, NotFoundError, ValidationError
from repositories import courses as courses_repository
from repositories import memberships as memberships_repository
from repositories import papers as papers_repository
from repositories import processing_jobs as processing_jobs_repository
from repositories import questions as questions_repository
from repositories.db import get_table
from services import papers_service, processing_jobs_service, questions_service


INSTRUCTOR_ROLES = {"instructor", "admin"}
QUESTION_EDITABLE_FIELDS = ("prompt", "topic_id")


def _require_non_empty_string(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field_name} must be a non-empty string")
    return value


def _require_trusted_actor(actor: Any) -> dict[str, Any]:
    if not isinstance(actor, dict):
        raise AccessDeniedError("Trusted authentication context is required")
    user_id = actor.get("user_id")
    if not isinstance(user_id, str) or not user_id.strip():
        raise AccessDeniedError("Trusted authentication context is required")
    return dict(actor)


def _resolve_table(table, resource_name):
    return table if table is not None else get_table(resource_name)


def check_instructor_membership(
    course_id: str,
    actor: dict[str, Any],
    *,
    memberships_table,
) -> dict[str, Any]:
    """Require trusted identity and instructor/admin membership in the course."""
    course_id = _require_non_empty_string(course_id, "course_id")
    trusted_actor = _require_trusted_actor(actor)
    if memberships_table is None:
        raise AccessDeniedError("Membership context is required for this protected operation")
    return memberships_repository.check_user_membership_and_role(
        memberships_table, course_id, trusted_actor["user_id"], INSTRUCTOR_ROLES
    )


def _require_course_membership(
    course_id: str,
    actor: dict[str, Any],
    *,
    memberships_table,
) -> dict[str, Any]:
    """Require trusted identity and any course membership (student allowed)."""
    course_id = _require_non_empty_string(course_id, "course_id")
    trusted_actor = _require_trusted_actor(actor)
    if memberships_table is None:
        raise AccessDeniedError("Membership context is required for this protected operation")
    return memberships_repository.check_user_membership_and_role(
        memberships_table, course_id, trusted_actor["user_id"], None
    )


def create_paper_for_course(
    data: dict[str, Any],
    actor: dict[str, Any],
    *,
    papers_table=None,
    courses_table=None,
    memberships_table=None,
    processing_jobs_table=None,
) -> dict[str, Any]:
    """Create a paper and an initial processing job for an authorized instructor.

    Duplicate submissions are rejected by conditional writes without overwriting
    existing records. Preflight checks avoid partial writes for known duplicates.
    """
    if not isinstance(data, dict):
        raise ValidationError("Paper must be an object")
    course_id = _require_non_empty_string(data.get("course_id"), "course_id")
    paper_id = _require_non_empty_string(data.get("id"), "id")
    job_id = _require_non_empty_string(data.get("job_id") or f"{paper_id}-extraction", "job_id")

    resolved_papers_table = _resolve_table(papers_table, "papers")
    resolved_jobs_table = _resolve_table(processing_jobs_table, "processing_jobs")
    if courses_table is not None:
        courses_repository.get_course_by_id(courses_table, course_id)

    check_instructor_membership(course_id, actor, memberships_table=memberships_table)

    # Preflight duplicate checks before any write.
    if resolved_papers_table.get_item(Key={"id": paper_id}).get("Item"):
        raise InvalidStateError(f"Paper already exists: {paper_id}")
    if resolved_jobs_table.get_item(Key={"id": job_id}).get("Item"):
        raise InvalidStateError(f"Processing job already exists: {job_id}")

    paper = papers_service.create_paper(
        {"status": "uploaded", **data, "id": paper_id, "course_id": course_id},
        table=resolved_papers_table,
    )
    processing_jobs_service.create_processing_job(
        {
            "id": job_id,
            "paper_id": paper_id,
            "job_type": "pdf_extraction",
            "status": "queued",
        },
        table=resolved_jobs_table,
    )
    return paper


def get_paper_status(
    paper_id: str,
    actor: dict[str, Any],
    *,
    papers_table=None,
    processing_jobs_table=None,
    memberships_table=None,
) -> dict[str, Any]:
    """Return paper publication status and extraction/job metadata to course members."""
    paper_id = _require_non_empty_string(paper_id, "paper_id")
    paper = papers_service.get_paper(paper_id, table=papers_table)
    course_id = _require_non_empty_string(paper.get("course_id"), "paper.course_id")
    _require_course_membership(course_id, actor, memberships_table=memberships_table)

    jobs = processing_jobs_repository.list_processing_jobs_by_paper(
        _resolve_table(processing_jobs_table, "processing_jobs"), paper_id
    )
    return {
        "paper_id": paper_id,
        "course_id": course_id,
        "publication_status": paper.get("status"),
        "paper": deepcopy(paper),
        "jobs": deepcopy(jobs),
    }


def list_paper_questions(
    paper_id: str,
    actor: dict[str, Any],
    *,
    papers_table=None,
    questions_table=None,
    memberships_table=None,
) -> list[dict[str, Any]]:
    """Return all draft/published questions for instructor review in a course."""
    paper_id = _require_non_empty_string(paper_id, "paper_id")
    paper = papers_service.get_paper(paper_id, table=papers_table)
    course_id = _require_non_empty_string(paper.get("course_id"), "paper.course_id")
    check_instructor_membership(course_id, actor, memberships_table=memberships_table)
    return questions_service.list_questions_for_paper(paper_id, table=questions_table)


def correct_question(
    question_id: str,
    updates: dict[str, Any],
    actor: dict[str, Any],
    *,
    papers_table=None,
    questions_table=None,
    memberships_table=None,
    topics_table=None,
    syllabi_table=None,
) -> dict[str, Any]:
    """Correct a draft question's prompt and/or approved-syllabus topic.

    Only instructors/admins of the owning course may correct. Published questions
    cannot be corrected here; they remain stable for student analytics.
    """
    question_id = _require_non_empty_string(question_id, "question_id")
    if not isinstance(updates, dict) or not updates:
        raise ValidationError("updates must be a non-empty object")
    unknown = [k for k in updates if k not in QUESTION_EDITABLE_FIELDS]
    if unknown:
        raise ValidationError(f"Unsupported question fields: {', '.join(unknown)}")

    resolved_questions_table = _resolve_table(questions_table, "questions")
    question = questions_repository.get_question_by_id(resolved_questions_table, question_id)
    if question.get("status") != "draft":
        raise InvalidStateError("Only draft questions can be corrected")

    paper = papers_service.get_paper(question.get("paper_id"), table=papers_table)
    course_id = _require_non_empty_string(paper.get("course_id"), "paper.course_id")
    check_instructor_membership(course_id, actor, memberships_table=memberships_table)

    if "prompt" in updates:
        _require_non_empty_string(updates["prompt"], "prompt")
    if "topic_id" in updates and updates["topic_id"] is not None:
        _require_non_empty_string(updates["topic_id"], "topic_id")
        questions_service.set_question_topic_checked(
            question_id,
            updates["topic_id"],
            questions_table=resolved_questions_table,
            topics_table=topics_table,
            syllabi_table=syllabi_table,
        )
    if "prompt" in updates:
        questions_repository.update_question_prompt(
            resolved_questions_table, question_id, updates["prompt"]
        )
    return questions_repository.get_question_by_id(resolved_questions_table, question_id)


def approve_paper_publication(
    paper_id: str,
    actor: dict[str, Any],
    *,
    papers_table=None,
    questions_table=None,
    memberships_table=None,
    approved_at: str | None = None,
) -> dict[str, Any]:
    """Explicitly approve and publish a paper's reviewed draft questions.

    Fails closed without instructor/admin course membership. Requires explicit
    approval via the endpoint; extraction/AI never calls this automatically.
    """
    paper_id = _require_non_empty_string(paper_id, "paper_id")
    resolved_papers_table = _resolve_table(papers_table, "papers")
    resolved_questions_table = _resolve_table(questions_table, "questions")

    paper = papers_service.get_paper(paper_id, table=resolved_papers_table)
    course_id = _require_non_empty_string(paper.get("course_id"), "paper.course_id")
    membership = check_instructor_membership(
        course_id, actor, memberships_table=memberships_table
    )
    if paper.get("status") == "published":
        raise InvalidStateError("Paper is already published")

    questions = questions_repository.list_questions_by_paper(resolved_questions_table, paper_id)
    drafts = [q for q in questions if q.get("status") == "draft"]
    for question in drafts:
        trusted_actor = {"user_id": actor["user_id"], "role": membership["role"]}
        questions_service.publish_question_persisted(
            question["id"], trusted_actor, questions_table=resolved_questions_table
        )

    approved = papers_repository.update_paper_processing_status(
        resolved_papers_table, paper_id, "published"
    )
    return {
        "paper_id": paper_id,
        "course_id": course_id,
        "status": approved["status"],
        "published_question_ids": [q["id"] for q in drafts],
        "approved_by": actor["user_id"],
        "approved_at": approved_at,
    }


def list_published_questions_for_course(
    course_id: str,
    actor: dict[str, Any],
    *,
    papers_table=None,
    questions_table=None,
    memberships_table=None,
) -> list[dict[str, Any]]:
    """Return published-only questions across all papers in a course (student view)."""
    course_id = _require_non_empty_string(course_id, "course_id")
    _require_course_membership(course_id, actor, memberships_table=memberships_table)

    papers = papers_service.list_papers_for_course(course_id, table=papers_table)
    resolved_questions_table = _resolve_table(questions_table, "questions")
    visible: list[dict[str, Any]] = []
    for paper in papers:
        visible.extend(
            questions_service.list_published_questions_for_paper(
                paper["id"], table=resolved_questions_table
            )
        )
    return visible


def _require_paper_instructor_access(
    paper_id: str,
    actor: dict[str, Any],
    *,
    papers_table=None,
    memberships_table=None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    paper = papers_service.get_paper(paper_id, table=papers_table)
    course_id = _require_non_empty_string(paper.get("course_id"), "paper.course_id")
    membership = check_instructor_membership(course_id, actor, memberships_table=memberships_table)
    return paper, membership


def create_questions_for_paper(
    paper_id: str,
    data: Any,
    actor: dict[str, Any],
    *,
    papers_table=None,
    questions_table=None,
    memberships_table=None,
    topics_table=None,
    syllabi_table=None,
) -> list[dict[str, Any]]:
    """Create draft question records for a paper.

    Safe workflow: questions are created as drafts only (repository enforces),
    publication remains an explicit instructor action. This endpoint accepts
    structured questions supplied by an instructor or an external extraction/AI
    component; it never invents questions from page text.
    """
    paper_id = _require_non_empty_string(paper_id, "paper_id")
    _require_paper_instructor_access(paper_id, actor, papers_table=papers_table, memberships_table=memberships_table)

    if isinstance(data, dict) and isinstance(data.get("questions"), list):
        questions = data["questions"]
    elif isinstance(data, list):
        questions = data
    else:
        raise ValidationError("Request body must be a questions list or an object with a 'questions' list")

    if not questions:
        raise ValidationError("questions must not be empty")

    normalized: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for index, question in enumerate(questions):
        if not isinstance(question, dict):
            raise ValidationError(f"questions[{index}] must be an object")
        item = deepcopy(question)
        item.setdefault("paper_id", paper_id)
        if item.get("paper_id") != paper_id:
            raise ValidationError("question.paper_id must match the paper_id path parameter")
        question_id = _require_non_empty_string(item.get("id"), f"questions[{index}].id")
        _require_non_empty_string(item.get("prompt"), f"questions[{index}].prompt")
        if question_id in seen_ids:
            raise InvalidStateError(f"Duplicate question ID in batch: {question_id}")
        seen_ids.add(question_id)
        if "topic_id" in item and item["topic_id"] is not None:
            _require_non_empty_string(item["topic_id"], f"questions[{index}].topic_id")
            # Validate topic belongs to an approved syllabus before any writes.
            from services.syllabus_topics_service import get_topic_for_classification

            get_topic_for_classification(
                item["topic_id"],
                topics_table=topics_table,
                syllabi_table=syllabi_table,
            )
        normalized.append(item)

    resolved_questions_table = _resolve_table(questions_table, "questions")
    # Reject duplicates before write when they already exist.
    for item in normalized:
        existing = resolved_questions_table.get_item(Key={"id": item["id"]}).get("Item")
        if existing:
            raise InvalidStateError(f"Question already exists: {item['id']}")

    return questions_service.create_questions(normalized, table=resolved_questions_table)


def create_paper_upload_url(
    paper_id: str,
    data: dict[str, Any] | None,
    actor: dict[str, Any],
    *,
    papers_table=None,
    memberships_table=None,
    s3_client=None,
    bucket: str | None = None,
    expires_in: int = 900,
) -> dict[str, Any]:
    """Return a presigned S3 PUT URL for uploading a paper PDF.

    Secure minimal solution: only course instructors/admins can request an upload
    URL for an existing paper. The client uploads directly to S3 using the
    returned URL; AWS credentials are never exposed.
    """
    paper_id = _require_non_empty_string(paper_id, "paper_id")
    paper, _membership = _require_paper_instructor_access(
        paper_id, actor, papers_table=papers_table, memberships_table=memberships_table
    )
    payload = data or {}
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object")

    filename = payload.get("filename") or paper.get("filename")
    filename = _require_non_empty_string(filename, "filename")
    safe_name = os.path.basename(filename.replace("\\", "/"))
    if not safe_name or safe_name in {".", ".."}:
        raise ValidationError("filename must be a valid file name")

    content_type = payload.get("content_type") or "application/pdf"
    _require_non_empty_string(content_type, "content_type")

    resolved_bucket = bucket or os.environ.get("PAPERS_BUCKET")
    if not isinstance(resolved_bucket, str) or not resolved_bucket.strip():
        raise ValidationError("PAPERS_BUCKET is not configured")

    if not isinstance(expires_in, int) or isinstance(expires_in, bool) or expires_in < 60 or expires_in > 3600:
        raise ValidationError("expires_in must be an integer between 60 and 3600 seconds")

    course_id = _require_non_empty_string(paper.get("course_id"), "paper.course_id")
    key = f"courses/{course_id}/papers/{paper_id}/{safe_name}"

    if s3_client is None:
        import boto3  # type: ignore

        region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION")
        kwargs = {"region_name": region} if region else {}
        s3_client = boto3.client("s3", **kwargs)

    upload_url = s3_client.generate_presigned_url(
        ClientMethod="put_object",
        Params={
            "Bucket": resolved_bucket,
            "Key": key,
            "ContentType": content_type,
        },
        ExpiresIn=expires_in,
    )

    return {
        "paper_id": paper_id,
        "course_id": course_id,
        "bucket": resolved_bucket,
        "key": key,
        "upload_url": upload_url,
        "expires_in": expires_in,
        "required_headers": {"Content-Type": content_type},
    }


def list_syllabi_for_course(
    course_id: str,
    actor: dict[str, Any],
    *,
    courses_table=None,
    syllabi_table=None,
    memberships_table=None,
) -> list[dict[str, Any]]:
    """List syllabi for a course (any course member)."""
    course_id = _require_non_empty_string(course_id, "course_id")
    _require_course_membership(course_id, actor, memberships_table=memberships_table)
    if courses_table is not None:
        courses_repository.get_course_by_id(courses_table, course_id)
    from services import syllabi_service

    return syllabi_service.list_syllabi_for_course(course_id, table=syllabi_table)


def list_topics_for_syllabus(
    syllabus_id: str,
    actor: dict[str, Any],
    *,
    syllabi_table=None,
    topics_table=None,
    memberships_table=None,
) -> list[dict[str, Any]]:
    """List topics for a syllabus (any member of the owning course)."""
    syllabus_id = _require_non_empty_string(syllabus_id, "syllabus_id")
    from services import syllabi_service, syllabus_topics_service

    syllabus = syllabi_service.get_syllabus(syllabus_id, table=syllabi_table)
    course_id = _require_non_empty_string(syllabus.get("course_id"), "syllabus.course_id")
    _require_course_membership(course_id, actor, memberships_table=memberships_table)
    return syllabus_topics_service.list_topics_by_syllabus(syllabus_id, table=topics_table)
