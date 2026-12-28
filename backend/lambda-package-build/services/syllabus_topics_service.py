from common.errors import InvalidStateError
from repositories import syllabi as syllabi_repository
from repositories import syllabus_topics as syllabus_topics_repository
from repositories.db import get_table


RESOURCE_NAME = "syllabus_topics"
SYLLABI_RESOURCE_NAME = "syllabi"


def _resolve_table(table):
    return table if table is not None else get_table(RESOURCE_NAME)


def _resolve_syllabi_table(table):
    return table if table is not None else get_table(SYLLABI_RESOURCE_NAME)


def create_topic(data, table=None):
    """Create a syllabus topic using the syllabus topics repository."""
    return syllabus_topics_repository.create_topic(_resolve_table(table), data)


def get_topic(topic_id, table=None):
    """Return a topic by ID. Raises NotFoundError when it does not exist."""
    return syllabus_topics_repository.get_topic_by_id(_resolve_table(table), topic_id)


def list_topics_by_syllabus(syllabus_id, table=None):
    """Return topics for a syllabus."""
    return syllabus_topics_repository.list_topics_by_syllabus(_resolve_table(table), syllabus_id)


def update_topic(topic_id, updates, table=None):
    """Update mutable topic fields."""
    return syllabus_topics_repository.update_topic(_resolve_table(table), topic_id, updates)


def get_topic_for_classification(topic_id, topics_table=None, syllabi_table=None):
    """Return a topic only if it belongs to an approved syllabus.

    Business rule: only topics belonging to an approved syllabus may be used for
    question classification. Unapproved syllabi do not provide valid classification topics.
    """
    topic = syllabus_topics_repository.get_topic_by_id(_resolve_table(topics_table), topic_id)
    syllabus = syllabi_repository.get_syllabus_by_id(
        _resolve_syllabi_table(syllabi_table), topic["syllabus_id"]
    )
    if syllabus.get("status") != "approved":
        raise InvalidStateError(
            "Topic cannot be used for classification because its syllabus is not approved"
        )
    return topic
