from repositories import courses as courses_repository
from repositories.db import get_table


RESOURCE_NAME = "courses"


def _resolve_table(table):
    return table if table is not None else get_table(RESOURCE_NAME)


def create_course(data, table=None):
    """Create a course using the courses repository."""
    return courses_repository.create_course(_resolve_table(table), data)


def get_course(course_id, table=None):
    """Return a course by ID. Raises NotFoundError when it does not exist."""
    return courses_repository.get_course_by_id(_resolve_table(table), course_id)


def list_courses(table=None):
    """Return all courses."""
    return courses_repository.list_courses(_resolve_table(table))
