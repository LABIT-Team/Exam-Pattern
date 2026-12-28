from copy import deepcopy

from common.errors import AccessDeniedError, InvalidStateError


ALLOWED_PUBLISHER_ROLES = {"instructor", "admin"}


def publish_question(question, actor):
    if actor.get("role") not in ALLOWED_PUBLISHER_ROLES:
        raise AccessDeniedError("Only instructors and admins can publish questions")

    if question.get("status") != "draft":
        raise InvalidStateError("Only draft questions can be published")

    published = deepcopy(question)
    published["status"] = "published"
    return published


def student_visible_questions(questions):
    return [deepcopy(question) for question in questions if question.get("status") == "published"]
