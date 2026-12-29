from copy import deepcopy

from common.errors import AccessDeniedError, NotFoundError, ValidationError
from repositories.db import put_item_if_absent


REQUIRED_MEMBERSHIP_FIELDS = ("course_id", "user_id", "role")


def _require_non_empty_string(value, field_name):
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field_name} must be a non-empty string")
    return value


def _validate_membership(membership):
    if not isinstance(membership, dict):
        raise ValidationError("Membership must be an object")
    for field in REQUIRED_MEMBERSHIP_FIELDS:
        _require_non_empty_string(membership.get(field), field)


def create_membership(table, membership):
    """Create a membership record.

    Assumes the memberships table primary key is (course_id, user_id)
    (not changed until infra confirms). Uses a conditional write to prevent
    duplicate records.
    """
    _validate_membership(membership)
    item = deepcopy(membership)
    put_item_if_absent(
        table,
        item,
        condition_expression="attribute_not_exists(course_id) AND attribute_not_exists(user_id)",
        duplicate_message=(
            f"Membership already exists for user '{item['user_id']}' "
            f"in course '{item['course_id']}'"
        ),
    )
    return deepcopy(item)


def get_membership(table, course_id, user_id):
    _require_non_empty_string(course_id, "course_id")
    _require_non_empty_string(user_id, "user_id")
    result = table.get_item(Key={"course_id": course_id, "user_id": user_id})
    item = result.get("Item")
    if not item:
        raise NotFoundError(
            f"Membership not found for user '{user_id}' in course '{course_id}'"
        )
    return deepcopy(item)


def check_user_membership_and_role(table, course_id, user_id, allowed_roles=None):
    """Return the membership when the user belongs to the course and has an allowed role.

    Raises AccessDeniedError when the membership is missing or the role is not allowed.
    """
    _require_non_empty_string(course_id, "course_id")
    _require_non_empty_string(user_id, "user_id")
    try:
        membership = get_membership(table, course_id, user_id)
    except NotFoundError as exc:
        raise AccessDeniedError("User is not a member of this course") from exc

    if allowed_roles is not None and membership.get("role") not in set(allowed_roles):
        raise AccessDeniedError("User does not have the required role for this course")
    return membership
