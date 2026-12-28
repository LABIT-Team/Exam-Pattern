from common.errors import AccessDeniedError
from repositories import questions as questions_repository
from repositories.db import get_table
from services.publishing import publish_question
from services.syllabus_topics_service import get_topic_for_classification


RESOURCE_NAME = "questions"


def _resolve_table(table):
    return table if table is not None else get_table(RESOURCE_NAME)


def create_question(data, table=None):
    """Create a single extracted question using the questions repository."""
    return questions_repository.create_question(_resolve_table(table), data)


def create_questions(questions, table=None):
    """Create multiple extracted questions using the questions repository."""
    return questions_repository.create_questions(_resolve_table(table), questions)


def get_question(question_id, table=None):
    """Return a question by ID. Raises NotFoundError when it does not exist."""
    return questions_repository.get_question_by_id(_resolve_table(table), question_id)


def list_questions_for_paper(paper_id, table=None):
    """Return questions for a paper."""
    return questions_repository.list_questions_by_paper(_resolve_table(table), paper_id)


def list_published_questions_for_paper(paper_id, table=None):
    """Return only published questions for a paper (student-facing view)."""
    return questions_repository.list_published_questions_by_paper(
        _resolve_table(table), paper_id
    )


def set_question_topic(question_id, topic_id, table=None):
    """Update a question's AI topic classification."""
    return questions_repository.update_ai_topic_classification(
        _resolve_table(table), question_id, topic_id
    )


def set_question_topic_checked(
    question_id,
    topic_id,
    questions_table=None,
    topics_table=None,
    syllabi_table=None,
):
    """Set a question topic only when the topic belongs to an approved syllabus.

    Business rule: topics from unapproved syllabi are not valid for classification.
    """
    if topic_id is not None:
        get_topic_for_classification(
            topic_id,
            topics_table=topics_table,
            syllabi_table=syllabi_table,
        )
    return questions_repository.update_ai_topic_classification(
        _resolve_table(questions_table), question_id, topic_id
    )


def update_question_prompt(question_id, prompt, table=None):
    """Update a draft question's prompt text."""
    return questions_repository.update_question_prompt(
        _resolve_table(table), question_id, prompt
    )


def set_question_status(question_id, status, table=None):
    """Update a question's status. Raises NotFoundError when missing."""
    return questions_repository.update_question_status(
        _resolve_table(table), question_id, status
    )


def publish_question_persisted(question_id, actor, questions_table=None, memberships_table=None):
    """Publish a draft question and persist the status change.

    Loads the question, applies the existing publishing business rule, then
    persists the approved status. Membership checks are not enforced here until
    the team confirms the requirement; authorization remains consistent with the
    existing publishing rule.
    """
    resolved_questions_table = _resolve_table(questions_table)
    question = questions_repository.get_question_by_id(resolved_questions_table, question_id)

    # Reuse existing rule (role + draft-state validation). Do not duplicate logic.
    publish_question(question, actor)

    return questions_repository.update_question_status(
        resolved_questions_table, question_id, "published"
    )


def publish_question_for_course(
    question_id,
    actor,
    *,
    course_id,
    questions_table=None,
    papers_table=None,
    memberships_table=None,
):
    """Publish a draft question with trusted-identity and course-membership checks.

    Fails closed when trusted identity or membership context is unavailable.
    Does not weaken or bypass existing publishing rules.
    """
    from services.memberships_service import check_membership_role
    from services.papers_service import get_paper

    if not isinstance(actor, dict) or not isinstance(actor.get("user_id"), str) or not actor["user_id"].strip():
        raise AccessDeniedError("Trusted authentication context is required")
    if not isinstance(course_id, str) or not course_id.strip():
        raise AccessDeniedError("Course context is required")
    if memberships_table is None:
        raise AccessDeniedError("Membership context is required for this protected operation")

    membership = check_membership_role(
        course_id,
        actor["user_id"],
        {"instructor", "admin"},
        table=memberships_table,
    )

    resolved_questions_table = _resolve_table(questions_table)
    question = questions_repository.get_question_by_id(resolved_questions_table, question_id)
    paper = get_paper(question.get("paper_id"), table=papers_table)
    if paper.get("course_id") != course_id:
        raise AccessDeniedError("Question does not belong to the specified course")

    # Reuse existing publication rule (draft state + role validation).
    trusted_actor = dict(actor)
    trusted_actor["role"] = membership["role"]
    publish_question(question, trusted_actor)

    return questions_repository.update_question_status(
        resolved_questions_table, question_id, "published"
    )
