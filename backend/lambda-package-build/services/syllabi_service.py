from repositories import syllabi as syllabi_repository
from repositories.db import get_table


RESOURCE_NAME = "syllabi"


def _resolve_table(table):
    return table if table is not None else get_table(RESOURCE_NAME)


def create_syllabus(data, table=None):
    """Create a syllabus using the syllabi repository."""
    return syllabi_repository.create_syllabus(_resolve_table(table), data)


def get_syllabus(syllabus_id, table=None):
    """Return a syllabus by ID. Raises NotFoundError when it does not exist."""
    return syllabi_repository.get_syllabus_by_id(_resolve_table(table), syllabus_id)


def list_syllabi_for_course(course_id, table=None):
    """Return syllabi for a course."""
    return syllabi_repository.list_syllabi_by_course(_resolve_table(table), course_id)


def update_syllabus_status(syllabus_id, status, table=None):
    """Update a syllabus status. Raises NotFoundError when missing."""
    return syllabi_repository.update_syllabus_status(_resolve_table(table), syllabus_id, status)
