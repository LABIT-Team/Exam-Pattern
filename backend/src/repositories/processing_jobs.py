from copy import deepcopy

from common.errors import NotFoundError, ValidationError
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
