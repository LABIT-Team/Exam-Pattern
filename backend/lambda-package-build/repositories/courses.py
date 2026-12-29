from copy import deepcopy

from common.errors import NotFoundError, ValidationError
from repositories.db import put_item_if_absent, scan_all


REQUIRED_COURSE_FIELDS = ("id", "name")


def _require_non_empty_string(value, field_name):
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field_name} must be a non-empty string")
    return value


def _validate_course(course):
    if not isinstance(course, dict):
        raise ValidationError("Course must be an object")
    for field in REQUIRED_COURSE_FIELDS:
        _require_non_empty_string(course.get(field), field)
    # Validate optional common text fields when present.
    for field in ("description",):
        if field in course and course[field] is not None:
            _require_non_empty_string(course[field], field)


def create_course(table, course):
    """Create a course record.

    Assumes the courses table primary key is `id` (not changed until infra confirms).
    Uses a conditional write to prevent duplicate records.
    """
    _validate_course(course)
    item = deepcopy(course)
    put_item_if_absent(
        table,
        item,
        condition_expression="attribute_not_exists(id)",
        duplicate_message=f"Course already exists: {item['id']}",
    )
    return deepcopy(item)


def get_course_by_id(table, course_id):
    _require_non_empty_string(course_id, "course_id")
    result = table.get_item(Key={"id": course_id})
    item = result.get("Item")
    if not item:
        raise NotFoundError(f"Course not found: {course_id}")
    return deepcopy(item)


def list_courses(table):
    items = scan_all(table)
    return [deepcopy(item) for item in items]
