from services.publishing import publish_question, student_visible_questions
from common.errors import AccessDeniedError, InvalidStateError
import pytest


@pytest.fixture
def draft_question():
    return {
        "id": "Q001",
        "paper_id": "P001",
        "prompt": "Explain the role of test coverage.",
        "status": "draft",
        "topic_id": "T001",
    }


def test_instructor_can_publish_draft_question(draft_question):
    result = publish_question(draft_question, {"role": "instructor"})

    assert result["status"] == "published"
    assert draft_question["status"] == "draft"


def test_student_cannot_publish_question(draft_question):
    with pytest.raises(AccessDeniedError):
        publish_question(draft_question, {"role": "student"})


def test_students_only_see_published_questions(draft_question):
    published = publish_question(draft_question, {"role": "instructor"})

    visible = student_visible_questions([draft_question, published])

    assert visible == [published]


def test_published_question_cannot_be_published_again(draft_question):
    published = publish_question(draft_question, {"role": "instructor"})

    with pytest.raises(InvalidStateError):
        publish_question(published, {"role": "instructor"})
