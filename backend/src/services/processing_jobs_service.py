from repositories import processing_jobs as processing_jobs_repository
from repositories.db import get_table


RESOURCE_NAME = "processing_jobs"


def _resolve_table(table):
    return table if table is not None else get_table(RESOURCE_NAME)


def create_processing_job(data, table=None):
    """Create a processing job using the processing jobs repository."""
    return processing_jobs_repository.create_processing_job(_resolve_table(table), data)


def get_processing_job(job_id, table=None):
    """Return a processing job by ID. Raises NotFoundError when it does not exist."""
    return processing_jobs_repository.get_processing_job_by_id(_resolve_table(table), job_id)


def list_processing_jobs_for_paper(paper_id, table=None):
    """Return processing jobs for a paper."""
    return processing_jobs_repository.list_processing_jobs_by_paper(_resolve_table(table), paper_id)


def update_processing_job_status(job_id, status, table=None):
    """Update a processing job status. Raises NotFoundError when missing."""
    return processing_jobs_repository.update_processing_job_status(
        _resolve_table(table), job_id, status
    )
