from repositories import memberships as memberships_repository
from repositories.db import get_table


RESOURCE_NAME = "memberships"


def _resolve_table(table):
    return table if table is not None else get_table(RESOURCE_NAME)


def create_membership(data, table=None):
    """Create a membership using the memberships repository."""
    return memberships_repository.create_membership(_resolve_table(table), data)


def get_membership(course_id, user_id, table=None):
    """Return a membership by course and user. Raises NotFoundError when missing."""
    return memberships_repository.get_membership(_resolve_table(table), course_id, user_id)


def check_membership_role(course_id, user_id, allowed_roles, table=None):
    """Check that a user is a course member with an allowed role.

    Raises AccessDeniedError when the membership is missing or the role is not allowed.
    """
    return memberships_repository.check_user_membership_and_role(
        _resolve_table(table), course_id, user_id, allowed_roles
    )
