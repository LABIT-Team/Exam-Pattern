from copy import deepcopy

from common.errors import InvalidStateError, NotFoundError, ValidationError
from repositories.db import put_item_if_absent, scan_all, update_item_if_exists


REQUIRED_PROCESSING_JOB_FIELDS = ("id", "paper_id")


def _require_non_empty_string(value, field_name):
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field_name} must be a non-empty string")
    return value


def _validate_processing_job(job):
    if not isinstance(job, dict):
        raise ValidationError("Processing job must be an object")
    for field in REQUIRED_PROCESSING_JOB_FIELDS:
        _require_non_empty_string(job.get(field), field)
    # Validate optional text fields when present; do not restrict vocabularies.
    for field in ("status", "job_type"):
        if field in job and job[field] is not None:
            _require_non_empty_string(job[field], field)


def create_processing_job(table, job):
    """Create a processing job record.

    Assumes the processing jobs table primary key is `id` (physical key design
    requires Member 1 confirmation). Uses a conditional write to prevent duplicates.
    """
    _validate_processing_job(job)
    item = deepcopy(job)
    put_item_if_absent(
        table,
        item,
        condition_expression="attribute_not_exists(id)",
        duplicate_message=f"Processing job already exists: {item['id']}",
    )
    return deepcopy(item)


def get_processing_job_by_id(table, job_id):
    _require_non_empty_string(job_id, "job_id")
    result = table.get_item(Key={"id": job_id})
    item = result.get("Item")
    if not item:
        raise NotFoundError(f"Processing job not found: {job_id}")
    return deepcopy(item)


def list_processing_jobs_by_paper(table, paper_id):
    _require_non_empty_string(paper_id, "paper_id")
    items = scan_all(table)
    return [deepcopy(item) for item in items if item.get("paper_id") == paper_id]


def update_processing_job_status(table, job_id, status):
    _require_non_empty_string(job_id, "job_id")
    _require_non_empty_string(status, "status")
    # Status values/transitions are intentionally not restricted here.
    get_processing_job_by_id(table, job_id)
    update_item_if_exists(
        table,
        key={"id": job_id},
        condition_expression="attribute_exists(id)",
        missing_message=f"Processing job not found: {job_id}",
        UpdateExpression="SET #status = :status",
        ExpressionAttributeNames={"#status": "status"},
        ExpressionAttributeValues={":status": status},
    )
    return get_processing_job_by_id(table, job_id)


def _is_conditional_check_failed(exc):
    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        code = response.get("Error", {}).get("Code")
        if code == "ConditionalCheckFailedException":
            return True
    return exc.__class__.__name__ == "ConditionalCheckFailedException"


def update_processing_job_extraction(
    table,
    job_id,
    *,
    job_status,
    extraction_status,
    extraction_result,
    extraction_summary,
    extraction_error=None,
    extraction_recorded_at=None,
    extraction_attempt=1,
    allow_overwrite_success=False,
):
    """Store extraction draft metadata on a processing job.

    Safety:
    - requires the job to exist
    - refuses to overwrite a successful extraction unless allow_overwrite_success is True
    - preserves the original validated extraction result as-is (deep-copied)
    """
    _require_non_empty_string(job_id, "job_id")
    _require_non_empty_string(job_status, "job_status")
    _require_non_empty_string(extraction_status, "extraction_status")
    if not isinstance(extraction_result, dict):
        raise ValidationError("extraction_result must be an object")
    if not isinstance(extraction_summary, dict):
        raise ValidationError("extraction_summary must be an object")
    if extraction_error is not None:
        _require_non_empty_string(extraction_error, "extraction_error")
    if extraction_recorded_at is not None:
        _require_non_empty_string(extraction_recorded_at, "extraction_recorded_at")
    if not isinstance(extraction_attempt, int) or isinstance(extraction_attempt, bool) or extraction_attempt < 1:
        raise ValidationError("extraction_attempt must be an integer >= 1")
    if not isinstance(allow_overwrite_success, bool):
        raise ValidationError("allow_overwrite_success must be a boolean")

    # Ensure job exists first for clear NotFoundError.
    get_processing_job_by_id(table, job_id)

    names = {
        "#status": "status",
        "#extraction_status": "extraction_status",
        "#extraction_result": "extraction_result",
        "#extraction_summary": "extraction_summary",
        "#extraction_error": "extraction_error",
        "#extraction_recorded_at": "extraction_recorded_at",
        "#extraction_attempt": "extraction_attempt",
    }
    values = {
        ":job_status": job_status,
        ":extraction_status": extraction_status,
        ":extraction_result": deepcopy(extraction_result),
        ":extraction_summary": deepcopy(extraction_summary),
        ":extraction_error": extraction_error,
        ":extraction_recorded_at": extraction_recorded_at,
        ":extraction_attempt": extraction_attempt,
        ":successful_extracted": "extracted",
        ":successful_review": "needs_review",
    }

    # Prevent stale/duplicate overwrites of completed extraction unless explicit retry.
    condition = "attribute_exists(id)"
    if not allow_overwrite_success:
        condition += (
            " AND (attribute_not_exists(#extraction_status) "
            "OR (#extraction_status <> :successful_extracted "
            "AND #extraction_status <> :successful_review))"
        )

    try:
        table.update_item(
            Key={"id": job_id},
            UpdateExpression=(
                "SET #status = :job_status, "
                "#extraction_status = :extraction_status, "
                "#extraction_result = :extraction_result, "
                "#extraction_summary = :extraction_summary, "
                "#extraction_error = :extraction_error, "
                "#extraction_recorded_at = :extraction_recorded_at, "
                "#extraction_attempt = :extraction_attempt"
            ),
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
            ConditionExpression=condition,
        )
    except Exception as exc:
        if _is_conditional_check_failed(exc):
            # Distinguish missing vs successful-overwrite conflict.
            existing = table.get_item(Key={"id": job_id}).get("Item")
            if not existing:
                raise NotFoundError(f"Processing job not found: {job_id}") from exc
            raise InvalidStateError(
                "Cannot overwrite a completed extraction result without explicit retry"
            ) from exc
        raise

    return get_processing_job_by_id(table, job_id)
