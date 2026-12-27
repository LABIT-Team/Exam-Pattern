from copy import deepcopy

from common.errors import NotFoundError, ValidationError
from repositories.db import put_item_if_absent, scan_all, update_item_if_exists


REQUIRED_PAPER_FIELDS = ("id", "course_id")


def _require_non_empty_string(value, field_name):
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field_name} must be a non-empty string")
    return value


def _validate_paper(paper):
    if not isinstance(paper, dict):
        raise ValidationError("Paper must be an object")
    for field in REQUIRED_PAPER_FIELDS:
        _require_non_empty_string(paper.get(field), field)
    # Validate optional text fields when present.
    for field in ("filename", "status"):
        if field in paper and paper[field] is not None:
            _require_non_empty_string(paper[field], field)


def create_paper(table, paper):
    """Create paper metadata.

    Assumes the papers table primary key is `id` (not changed until infra confirms).
    Uses a conditional write to prevent duplicate records.
    """
    _validate_paper(paper)
    item = deepcopy(paper)
    put_item_if_absent(
        table,
        item,
        condition_expression="attribute_not_exists(id)",
        duplicate_message=f"Paper already exists: {item['id']}",
    )
    return deepcopy(item)


def get_paper_by_id(table, paper_id):
    _require_non_empty_string(paper_id, "paper_id")
    result = table.get_item(Key={"id": paper_id})
    item = result.get("Item")
    if not item:
        raise NotFoundError(f"Paper not found: {paper_id}")
    return deepcopy(item)


def list_papers_by_course(table, course_id):
    _require_non_empty_string(course_id, "course_id")
    items = scan_all(table)
    return [deepcopy(item) for item in items if item.get("course_id") == course_id]


def update_paper_processing_status(table, paper_id, status):
    _require_non_empty_string(paper_id, "paper_id")
    _require_non_empty_string(status, "status")

    # Status values are intentionally not restricted here; the processing team
    # owns the status vocabulary. This layer only ensures a non-empty string.

    # Ensure the paper exists before reporting success.
    get_paper_by_id(table, paper_id)

    update_item_if_exists(
        table,
        key={"id": paper_id},
        condition_expression="attribute_exists(id)",
        missing_message=f"Paper not found: {paper_id}",
        UpdateExpression="SET #status = :status",
        ExpressionAttributeNames={"#status": "status"},
        ExpressionAttributeValues={":status": status},
    )
    return get_paper_by_id(table, paper_id)
