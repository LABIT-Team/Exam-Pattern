from repositories import papers as papers_repository
from repositories.db import get_table


RESOURCE_NAME = "papers"


def _resolve_table(table):
    return table if table is not None else get_table(RESOURCE_NAME)


def create_paper(data, table=None):
    """Create paper metadata using the papers repository."""
    return papers_repository.create_paper(_resolve_table(table), data)


def get_paper(paper_id, table=None):
    """Return a paper by ID. Raises NotFoundError when it does not exist."""
    return papers_repository.get_paper_by_id(_resolve_table(table), paper_id)


def list_papers_for_course(course_id, table=None):
    """Return papers for a course."""
    return papers_repository.list_papers_by_course(_resolve_table(table), course_id)


def update_paper_status(paper_id, status, table=None):
    """Update a paper's processing status. Raises NotFoundError when missing."""
    return papers_repository.update_paper_processing_status(
        _resolve_table(table), paper_id, status
    )
