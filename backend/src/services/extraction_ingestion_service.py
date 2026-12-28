
"""Extraction-result ingestion integration for Member 2 (Backend & Data).

Stores validated extraction results as draft metadata on processing jobs.
Does NOT publish questions, does NOT create question records from page text,
and does NOT overwrite existing paper publication/status model.

Status mapping is provisional and isolated here pending Member 1/3 sign-off.
"""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from common.errors import (
    AccessDeniedError,
    InvalidStateError,
    ValidationError,
)
from repositories import courses as courses_repository
from repositories import memberships as memberships_repository
from repositories import papers as papers_repository
from repositories import processing_jobs as processing_jobs_repository
from repositories.db import get_table
from services.extraction_validation import (
    ALLOWED_EXTRACTION_STATUSES,
    validate_extraction_result,
)


# Provisional mapping (easy to change pending Member 1/3 confirmation).
# Kept separate from publication status.
EXTRACTION_STATUS_TO_JOB_STATUS = {
    "extracted": "extraction_extracted",
    "needs_review": "extraction_needs_review",
    "failed": "extraction_failed",
}

SUCCESSFUL_EXTRACTION_STATUS = "extracted"
PROCESSING_MAX_BYTES = 10 * 1024 * 1024
PROCESSING_MAX_PAGES = 50
AI_MAX_PAGES = 20
AI_MAX_TEXT_CHARS = 64000
ALLOWED_PUBLISHER_ROLES = {"instructor", "admin"}


def _resolve_table(table, resource_name):
    """Use an injected table or resolve it from the configured AWS environment."""
    return table if table is not None else get_table(resource_name)


def _require_non_empty_string(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field_name} must be a non-empty string")
    return value


def _canonical_payload(payload: dict[str, Any]) -> str:
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _require_trusted_actor(actor: Any) -> dict[str, Any]:
    """Require identity supplied by trusted authentication context."""
    if not isinstance(actor, dict):
        raise AccessDeniedError("Trusted authentication context is required")

    user_id = actor.get("user_id")
    if not isinstance(user_id, str) or not user_id.strip():
        raise AccessDeniedError("Trusted authentication context is required")

    return actor


def _enforce_course_membership(
    *,
    actor: dict[str, Any],
    course_id: str,
    memberships_table,
) -> dict[str, Any]:
    """Require instructor/admin membership in the specified course."""
    _require_non_empty_string(course_id, "course_id")

    # Resolve the configured DynamoDB membership table.
    # Missing configuration must deny access.
    try:
        memberships_table = _resolve_table(
            memberships_table,
            "memberships",
        )
    except RuntimeError as exc:
        raise AccessDeniedError(
            "Membership context is required for this protected operation"
        ) from exc

    user_id = actor["user_id"]

    return memberships_repository.check_user_membership_and_role(
        memberships_table,
        course_id,
        user_id,
        ALLOWED_PUBLISHER_ROLES,
    )


def map_extraction_status_to_job_status(extraction_status: str) -> str:
    """Return provisional job status for an extraction status.

    Mapping is intentionally isolated for easy change after Member 1/3 sign-off.
    """
    _require_non_empty_string(extraction_status, "extraction_status")

    if extraction_status not in EXTRACTION_STATUS_TO_JOB_STATUS:
        raise ValidationError("Unsupported extraction status")

    return EXTRACTION_STATUS_TO_JOB_STATUS[extraction_status]


def check_processing_limits(
    extraction_result: dict[str, Any],
    *,
    source_size_bytes: int | None = None,
) -> dict[str, Any]:
    """Report processing limits (10 MB, 50 pages) without truncating."""
    validated = validate_extraction_result(extraction_result)
    page_count = len(validated.get("pages", []))

    blockers: list[str] = []

    if page_count > PROCESSING_MAX_PAGES:
        blockers.append(
            f"Processing page limit exceeded: "
            f"{page_count} pages > {PROCESSING_MAX_PAGES}"
        )

    if source_size_bytes is not None:
        if (
            isinstance(source_size_bytes, bool)
            or not isinstance(source_size_bytes, int)
            or source_size_bytes < 0
        ):
            raise ValidationError(
                "source_size_bytes must be a non-negative integer"
            )

        if source_size_bytes > PROCESSING_MAX_BYTES:
            blockers.append(
                f"Processing size limit exceeded: "
                f"{source_size_bytes} bytes > {PROCESSING_MAX_BYTES}"
            )

    return {
        "blocked": bool(blockers),
        "blockers": blockers,
        "page_count": page_count,
        "source_size_bytes": source_size_bytes,
        "limits": {
            "max_bytes": PROCESSING_MAX_BYTES,
            "max_pages": PROCESSING_MAX_PAGES,
        },
    }


def select_ai_eligible_pages(
    extraction_result: dict[str, Any],
) -> dict[str, Any]:
    """Select only ok pages for AI classification and report explicit blockers.

    Does not truncate. Returns all eligible pages in order; callers must not
    send them to AI when blockers are present.
    """
    validated = validate_extraction_result(extraction_result)

    eligible_pages = [
        deepcopy(page)
        for page in validated.get("pages", [])
        if page.get("quality_status") == "ok"
    ]

    total_text_chars = sum(
        page.get("char_count", 0) for page in eligible_pages
    )

    blockers: list[str] = []

    if len(eligible_pages) > AI_MAX_PAGES:
        blockers.append(
            f"AI page limit exceeded: "
            f"{len(eligible_pages)} eligible pages > {AI_MAX_PAGES}"
        )

    if total_text_chars > AI_MAX_TEXT_CHARS:
        blockers.append(
            f"AI text limit exceeded: "
            f"{total_text_chars} chars > {AI_MAX_TEXT_CHARS}"
        )

    return {
        "eligible_pages": eligible_pages,
        "eligible_page_count": len(eligible_pages),
        "eligible_text_chars": total_text_chars,
        "extraction_status": validated.get("status"),
        "ready_for_ai": (
            validated.get("status") == SUCCESSFUL_EXTRACTION_STATUS
            and len(eligible_pages) == len(validated.get("pages", []))
            and not blockers
        ),
        "ai_limits": {
            "max_pages": AI_MAX_PAGES,
            "max_text_chars": AI_MAX_TEXT_CHARS,
        },
        "blocked": bool(blockers),
        "blockers": blockers,
    }


def _load_and_validate_associations(
    *,
    job_id: str,
    paper_id: str,
    extraction_result: dict[str, Any],
    job_table,
    papers_table,
    courses_table,
):
    job = processing_jobs_repository.get_processing_job_by_id(
        job_table,
        job_id,
    )
    paper = papers_repository.get_paper_by_id(
        papers_table,
        paper_id,
    )

    job_paper_id = job.get("paper_id")

    if job_paper_id != paper_id:
        raise InvalidStateError(
            "Processing job does not belong to the specified paper"
        )

    result_paper = extraction_result.get("paper", {})
    result_paper_id = result_paper.get("paper_id")

    if result_paper_id != paper_id:
        raise InvalidStateError(
            "Extraction result paper_id does not match the specified paper"
        )

    # Validate paper/course association.
    course_id = paper.get("course_id")
    _require_non_empty_string(course_id, "paper.course_id")

    # If course_code is present on paper, ensure it is not contradictory.
    paper_course_code = paper.get("course_code")
    result_course_code = result_paper.get("course_code")

    if paper_course_code is not None and result_course_code is not None:
        if str(paper_course_code) != str(result_course_code):
            raise InvalidStateError(
                "Extraction result course_code does not match paper course_code"
            )

    if courses_table is not None:
        courses_repository.get_course_by_id(
            courses_table,
            course_id,
        )

    return job, paper, course_id


def _assert_not_stale_or_duplicate(
    *,
    existing_job: dict[str, Any],
    incoming_result: dict[str, Any],
    allow_retry: bool,
) -> tuple[bool, int]:
    """Return (is_idempotent, next_attempt). Raise on unsafe overwrite."""
    existing_result = existing_job.get("extraction_result")

    if existing_result is None:
        return False, 1

    if _canonical_payload(existing_result) == _canonical_payload(
        incoming_result
    ):
        return True, int(existing_job.get("extraction_attempt") or 1)

    existing_status = existing_job.get("extraction_status")

    if (
        existing_status in {SUCCESSFUL_EXTRACTION_STATUS, "needs_review"}
        and not allow_retry
    ):
        raise InvalidStateError(
            "Cannot overwrite a completed extraction result without explicit retry"
        )

    # Explicit retry, or previous result was failed: allow safe overwrite.
    next_attempt = int(existing_job.get("extraction_attempt") or 1) + 1

    return False, next_attempt


def record_extraction_result(
    job_id: str,
    paper_id: str,
    extraction_result: dict[str, Any],
    *,
    job_table=None,
    papers_table=None,
    memberships_table=None,
    courses_table=None,
    actor: dict[str, Any] | None = None,
    allow_retry: bool = False,
    recorded_at: str | None = None,
    source_size_bytes: int | None = None,
) -> dict[str, Any]:
    """Validate and store an extraction result as draft job metadata.

    Protected operation: requires trusted actor identity and instructor/admin
    membership in the associated course.

    Safety properties:
    - Validates schema/invariants before any write.
    - Verifies job/paper/result association.
    - Identical payloads are idempotent (no write).
    - Successful results cannot be overwritten unless allow_retry is explicit.
    - Stores original validated extraction result on the processing job record.
    - Does not create question records and does not publish anything.
    - Does not overwrite paper publication/status fields.
    """
    job_id = _require_non_empty_string(job_id, "job_id")
    paper_id = _require_non_empty_string(paper_id, "paper_id")

    if not isinstance(allow_retry, bool):
        raise ValidationError("allow_retry must be a boolean")

    if recorded_at is not None:
        _require_non_empty_string(recorded_at, "recorded_at")

    validated_result = validate_extraction_result(extraction_result)

    processing_limits = check_processing_limits(
        validated_result,
        source_size_bytes=source_size_bytes,
    )

    if processing_limits["blocked"]:
        raise ValidationError("; ".join(processing_limits["blockers"]))

    extraction_status = validated_result["status"]

    if extraction_status not in ALLOWED_EXTRACTION_STATUSES:
        raise ValidationError("Unsupported extraction status")

    resolved_job_table = _resolve_table(
        job_table,
        "processing_jobs",
    )
    resolved_papers_table = _resolve_table(
        papers_table,
        "papers",
    )

    # Course lookup is optional (only when explicitly supplied).
    resolved_courses_table = courses_table

    job, paper, course_id = _load_and_validate_associations(
        job_id=job_id,
        paper_id=paper_id,
        extraction_result=validated_result,
        job_table=resolved_job_table,
        papers_table=resolved_papers_table,
        courses_table=resolved_courses_table,
    )

    # Always require trusted identity and verify course membership.
    trusted_actor = _require_trusted_actor(actor)

    _enforce_course_membership(
        actor=trusted_actor,
        course_id=course_id,
        memberships_table=memberships_table,
    )

    idempotent, attempt = _assert_not_stale_or_duplicate(
        existing_job=job,
        incoming_result=validated_result,
        allow_retry=allow_retry,
    )

    if idempotent:
        return {
            "ok": True,
            "idempotent": True,
            "job_id": job_id,
            "paper_id": paper_id,
            "course_id": course_id,
            "extraction_status": job.get("extraction_status"),
            "job_status": job.get("status"),
            "attempt": int(job.get("extraction_attempt") or 1),
            "extraction_result": deepcopy(
                job.get("extraction_result")
            ),
        }

    job_status = map_extraction_status_to_job_status(
        extraction_status
    )

    recorded = recorded_at or _utc_now_iso()

    extraction_error = None

    if extraction_status == "failed":
        extraction_error = "Extraction failed"

    stored = processing_jobs_repository.update_processing_job_extraction(
        resolved_job_table,
        job_id,
        job_status=job_status,
        extraction_status=extraction_status,
        extraction_result=validated_result,
        extraction_summary=deepcopy(
            validated_result.get("summary", {})
        ),
        extraction_error=extraction_error,
        extraction_recorded_at=recorded,
        extraction_attempt=attempt,
        allow_overwrite_success=allow_retry,
    )

    return {
        "ok": True,
        "idempotent": False,
        "job_id": job_id,
        "paper_id": paper_id,
        "course_id": course_id,
        "extraction_status": extraction_status,
        "job_status": job_status,
        "attempt": attempt,
        "extraction_result": deepcopy(validated_result),
        "job": stored,
    }


def get_extraction_result_for_job(
    job_id: str,
    *,
    job_table=None,
) -> dict[str, Any]:
    """Return stored extraction result metadata for a processing job."""
    job_id = _require_non_empty_string(job_id, "job_id")

    resolved_job_table = _resolve_table(
        job_table,
        "processing_jobs",
    )

    job = processing_jobs_repository.get_processing_job_by_id(
        resolved_job_table,
        job_id,
    )

    return {
        "job_id": job_id,
        "paper_id": job.get("paper_id"),
        "job_status": job.get("status"),
        "extraction_status": job.get("extraction_status"),
        "extraction_result": (
            deepcopy(job.get("extraction_result"))
            if job.get("extraction_result") is not None
            else None
        ),
        "extraction_summary": (
            deepcopy(job.get("extraction_summary"))
            if job.get("extraction_summary") is not None
            else None
        ),
        "extraction_error": job.get("extraction_error"),
        "extraction_recorded_at": job.get("extraction_recorded_at"),
        "extraction_attempt": job.get("extraction_attempt"),
    }
