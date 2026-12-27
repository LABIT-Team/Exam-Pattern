import pytest

from common.errors import AccessDeniedError, InvalidStateError, NotFoundError
from services.questions_service import (
    create_question,
    create_questions,
    get_question,
    list_published_questions_for_paper,
    list_questions_for_paper,
    publish_question_persisted,
    set_question_status,
    set_question_topic,
    set_question_topic_checked,
)
from services.syllabi_service import create_syllabus, update_syllabus_status
from services.syllabus_topics_service import create_topic


class FakeTable:
    """Minimal fake DynamoDB table for service tests (fake-table injection)."""

    def __init__(self, key_names):
        self.key_names = tuple(key_names)
        self.items = {}

    def _key(self, key):
        return tuple(key[name] for name in self.key_names)

    def put_item(self, Item, ConditionExpression=None, **kwargs):
        if ConditionExpression == "attribute_not_exists(id)":
            if self._key(Item) in self.items:
                class ConditionalCheckFailedException(Exception):
                    def __init__(self):
                        self.response = {"Error": {"Code": "ConditionalCheckFailedException"}}

                raise ConditionalCheckFailedException()
        self.items[self._key(Item)] = dict(Item)

    def get_item(self, Key):
        item = self.items.get(self._key(Key))
        return {"Item": dict(item)} if item else {}

    def scan(self, **kwargs):
        return {"Items": [dict(item) for item in self.items.values()]}

    def update_item(self, Key, UpdateExpression, ExpressionAttributeValues, ExpressionAttributeNames=None, ConditionExpression=None, **kwargs):
        key = self._key(Key)
        if ConditionExpression:
            if ConditionExpression.startswith("attribute_exists(") and ConditionExpression.endswith(")"):
                attr = ConditionExpression[len("attribute_exists("):-1]
                if attr in self.key_names and key not in self.items:
                    class ConditionalCheckFailedException(Exception):
                        def __init__(self):
                            self.response = {"Error": {"Code": "ConditionalCheckFailedException"}}

                    raise ConditionalCheckFailedException()
            else:
                raise NotImplementedError(f"Unsupported condition: {ConditionExpression}")
        if key not in self.items:
            raise KeyError("Item not found")
        item = self.items[key]
        names = ExpressionAttributeNames or {}
        if UpdateExpression.startswith("SET "):
            for assignment in UpdateExpression[len("SET "):].split(","):
                left, right = [part.strip() for part in assignment.split("=", 1)]
                item[names.get(left, left)] = ExpressionAttributeValues[right]
        self.items[key] = item
        return {"Attributes": dict(item)}


@pytest.fixture
def questions_table():
    return FakeTable(["id"])


def test_create_question_with_fake_table(questions_table):
    created = create_question(
        {"id": "Q001", "paper_id": "P001", "prompt": "Explain testing."},
        table=questions_table,
    )

    assert created["id"] == "Q001"
    assert created["status"] == "draft"
    assert created["topic_id"] is None
    # confirm fake table was used (injection)
    assert questions_table.items[("Q001",)]["paper_id"] == "P001"


def test_create_question_forces_draft_even_if_published_supplied(questions_table):
    created = create_question(
        {
            "id": "Q001",
            "paper_id": "P001",
            "prompt": "Explain testing.",
            "status": "published",
            "topic_id": "T001",
        },
        table=questions_table,
    )

    assert created["status"] == "draft"
    assert get_question("Q001", table=questions_table)["status"] == "draft"
    # other supplied fields remain intact
    assert created["topic_id"] == "T001"


def test_create_questions_bulk_with_fake_table(questions_table):
    created = create_questions(
        [
            {"id": "Q001", "paper_id": "P001", "prompt": "Question 1"},
            {"id": "Q002", "paper_id": "P001", "prompt": "Question 2"},
        ],
        table=questions_table,
    )

    assert len(created) == 2
    assert {q["id"] for q in created} == {"Q001", "Q002"}


def test_get_question_with_fake_table(questions_table):
    create_question(
        {"id": "Q001", "paper_id": "P001", "prompt": "Explain testing."},
        table=questions_table,
    )

    question = get_question("Q001", table=questions_table)

    assert question["id"] == "Q001"
    assert question["prompt"] == "Explain testing."


def test_get_question_missing_raises_not_found(questions_table):
    with pytest.raises(NotFoundError):
        get_question("missing", table=questions_table)


def test_list_questions_for_paper_with_fake_table(questions_table):
    create_question({"id": "Q001", "paper_id": "P001", "prompt": "Q1"}, table=questions_table)
    create_question({"id": "Q002", "paper_id": "P001", "prompt": "Q2"}, table=questions_table)
    create_question({"id": "Q003", "paper_id": "P002", "prompt": "Q3"}, table=questions_table)

    questions = list_questions_for_paper("P001", table=questions_table)

    assert {q["id"] for q in questions} == {"Q001", "Q002"}


def test_list_published_questions_for_paper_student_facing_only(questions_table):
    create_question(
        {"id": "Q001", "paper_id": "P001", "prompt": "Draft", "status": "draft", "topic_id": "T1"},
        table=questions_table,
    )
    create_question(
        {"id": "Q002", "paper_id": "P001", "prompt": "Published", "status": "draft", "topic_id": "T1"},
        table=questions_table,
    )
    create_question(
        {"id": "Q003", "paper_id": "P002", "prompt": "Other paper", "status": "draft", "topic_id": "T2"},
        table=questions_table,
    )
    set_question_status("Q002", "published", table=questions_table)
    set_question_status("Q003", "published", table=questions_table)

    visible = list_published_questions_for_paper("P001", table=questions_table)

    assert [q["id"] for q in visible] == ["Q002"]
    assert all(q["status"] == "published" for q in visible)


def test_set_question_topic_with_fake_table(questions_table):
    create_question({"id": "Q001", "paper_id": "P001", "prompt": "Q1"}, table=questions_table)

    updated = set_question_topic("Q001", "T001", table=questions_table)

    assert updated["topic_id"] == "T001"
    assert get_question("Q001", table=questions_table)["topic_id"] == "T001"


def test_set_question_status_with_fake_table(questions_table):
    create_question({"id": "Q001", "paper_id": "P001", "prompt": "Q1"}, table=questions_table)

    updated = set_question_status("Q001", "published", table=questions_table)

    assert updated["status"] == "published"
    assert get_question("Q001", table=questions_table)["status"] == "published"


def test_set_question_status_missing_raises_not_found(questions_table):
    with pytest.raises(NotFoundError):
        set_question_status("missing", "published", table=questions_table)


def test_publish_question_persisted_updates_stored_status(questions_table):
    memberships_table = FakeTable(["course_id", "user_id"])
    create_question(
        {"id": "Q001", "paper_id": "P001", "prompt": "Q1", "status": "draft", "topic_id": "T1"},
        table=questions_table,
    )

    published = publish_question_persisted(
        "Q001",
        {"role": "instructor"},
        questions_table=questions_table,
        memberships_table=memberships_table,
    )

    assert published["status"] == "published"
    assert get_question("Q001", table=questions_table)["status"] == "published"


def test_publish_question_persisted_returns_published_question(questions_table):
    create_question(
        {"id": "Q001", "paper_id": "P001", "prompt": "Q1", "status": "draft", "topic_id": "T1"},
        table=questions_table,
    )

    published = publish_question_persisted(
        "Q001",
        {"role": "admin"},
        questions_table=questions_table,
    )

    assert published["id"] == "Q001"
    assert published["status"] == "published"
    assert published["topic_id"] == "T1"


def test_publish_question_persisted_missing_question_raises_not_found(questions_table):
    with pytest.raises(NotFoundError):
        publish_question_persisted(
            "missing",
            {"role": "instructor"},
            questions_table=questions_table,
        )


def test_publish_question_persisted_unauthorized_actor_raises_access_denied(questions_table):
    create_question(
        {"id": "Q001", "paper_id": "P001", "prompt": "Q1", "status": "draft"},
        table=questions_table,
    )

    with pytest.raises(AccessDeniedError):
        publish_question_persisted(
            "Q001",
            {"role": "student"},
            questions_table=questions_table,
        )


def test_publish_question_persisted_non_draft_raises_invalid_state(questions_table):
    create_question(
        {"id": "Q001", "paper_id": "P001", "prompt": "Q1", "status": "draft"},
        table=questions_table,
    )
    publish_question_persisted(
        "Q001",
        {"role": "instructor"},
        questions_table=questions_table,
    )

    with pytest.raises(InvalidStateError):
        publish_question_persisted(
            "Q001",
            {"role": "instructor"},
            questions_table=questions_table,
        )


def test_publish_question_persisted_failed_publish_does_not_modify_stored_question(questions_table):
    create_question(
        {"id": "Q001", "paper_id": "P001", "prompt": "Q1", "status": "draft", "topic_id": "T1"},
        table=questions_table,
    )

    with pytest.raises(AccessDeniedError):
        publish_question_persisted(
            "Q001",
            {"role": "student"},
            questions_table=questions_table,
        )

    stored = get_question("Q001", table=questions_table)
    assert stored["status"] == "draft"
    assert stored["topic_id"] == "T1"


def test_set_question_topic_checked_allows_approved_syllabus_topic(questions_table):
    syllabi_table = FakeTable(["id"])
    topics_table = FakeTable(["id"])
    create_syllabus({"id": "S001", "course_id": "C001", "name": "Math"}, table=syllabi_table)
    update_syllabus_status("S001", "approved", table=syllabi_table)
    create_topic({"id": "T001", "syllabus_id": "S001", "name": "Limits"}, table=topics_table)
    create_question({"id": "Q001", "paper_id": "P001", "prompt": "Q1"}, table=questions_table)

    updated = set_question_topic_checked(
        "Q001",
        "T001",
        questions_table=questions_table,
        topics_table=topics_table,
        syllabi_table=syllabi_table,
    )

    assert updated["topic_id"] == "T001"
    assert get_question("Q001", table=questions_table)["topic_id"] == "T001"


def test_set_question_topic_checked_rejects_unapproved_syllabus_topic(questions_table):
    syllabi_table = FakeTable(["id"])
    topics_table = FakeTable(["id"])
    create_syllabus({"id": "S001", "course_id": "C001", "name": "Math"}, table=syllabi_table)
    create_topic({"id": "T001", "syllabus_id": "S001", "name": "Limits"}, table=topics_table)
    create_question({"id": "Q001", "paper_id": "P001", "prompt": "Q1"}, table=questions_table)

    with pytest.raises(InvalidStateError):
        set_question_topic_checked(
            "Q001",
            "T001",
            questions_table=questions_table,
            topics_table=topics_table,
            syllabi_table=syllabi_table,
        )

    # Stored question must remain unchanged.
    assert get_question("Q001", table=questions_table)["topic_id"] is None


def test_set_question_topic_checked_rejects_missing_topic(questions_table):
    syllabi_table = FakeTable(["id"])
    topics_table = FakeTable(["id"])
    create_question({"id": "Q001", "paper_id": "P001", "prompt": "Q1"}, table=questions_table)

    with pytest.raises(NotFoundError):
        set_question_topic_checked(
            "Q001",
            "missing",
            questions_table=questions_table,
            topics_table=topics_table,
            syllabi_table=syllabi_table,
        )
