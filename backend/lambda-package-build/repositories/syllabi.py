from copy import deepcopy

from common.errors import NotFoundError, ValidationError
from repositories.db import put_item_if_absent, scan_all, update_item_if_exists


REQUIRED_SYLLABUS_FIELDS = ("id", "course_id", "name")


def _require_non_empty_string(value, field_name):
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field_name} must be a non-empty string")
    return value


def _validate_syllabus(syllabus):
    if not isinstance(syllabus, dict):
        raise ValidationError("Syllabus must be an object")
    for field in REQUIRED_SYLLABUS_FIELDS:
        _require_non_empty_string(syllabus.get(field), field)
    if "status" in syllabus and syllabus["status"] is not None:
        _require_non_empty_string(syllabus["status"], "status")


def _normalize_syllabus(syllabus):
    item = deepcopy(syllabus)
    # Enforce workflow: newly created syllabi always start as draft.
    item["status"] = "draft"
    return item


def create_syllabus(table, syllabus):
    """Create a syllabus record.

    Assumes the syllabi table primary key is `id` (physical key design
    requires Member 1 confirmation). Uses a conditional write to prevent
    accidental overwrites.
    """
    _validate_syllabus(syllabus)
    item = _normalize_syllabus(syllabus)
    put_item_if_absent(
        table,
        item,
        condition_expression="attribute_not_exists(id)",
        duplicate_message=f"Syllabus already exists: {item['id']}",
    )
    return deepcopy(item)


def get_syllabus_by_id(table, syllabus_id):
    _require_non_empty_string(syllabus_id, "syllabus_id")
    result = table.get_item(Key={"id": syllabus_id})
    item = result.get("Item")
    if not item:
        raise NotFoundError(f"Syllabus not found: {syllabus_id}")
    return deepcopy(item)


def list_syllabi_by_course(table, course_id):
    _require_non_empty_string(course_id, "course_id")
    items = scan_all(table)
    return [deepcopy(item) for item in items if item.get("course_id") == course_id]


def update_syllabus_status(table, syllabus_id, status):
    _require_non_empty_string(syllabus_id, "syllabus_id")
    _require_non_empty_string(status, "status")
    get_syllabus_by_id(table, syllabus_id)
    update_item_if_exists(
        table,
        key={"id": syllabus_id},
        condition_expression="attribute_exists(id)",
        missing_message=f"Syllabus not found: {syllabus_id}",
        UpdateExpression="SET #status = :status",
        ExpressionAttributeNames={"#status": "status"},
        ExpressionAttributeValues={":status": status},
    )
    return get_syllabus_by_id(table, syllabus_id)
