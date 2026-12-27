import pytest

from common.errors import InvalidStateError, NotFoundError, ValidationError
from services.syllabi_service import create_syllabus, update_syllabus_status
from services.syllabus_topics_service import (
    create_topic,
    get_topic,
    get_topic_for_classification,
    list_topics_by_syllabus,
    update_topic,
)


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
def syllabi_table():
    return FakeTable(["id"])


@pytest.fixture
def topics_table():
    return FakeTable(["id"])


def test_create_topic_with_fake_table(topics_table):
    created = create_topic(
        {"id": "T001", "syllabus_id": "S001", "name": "Limits"},
        table=topics_table,
    )

    assert created["id"] == "T001"
    assert created["syllabus_id"] == "S001"
    assert topics_table.items[("T001",)]["name"] == "Limits"


def test_get_topic_with_fake_table(topics_table):
    create_topic({"id": "T001", "syllabus_id": "S001", "name": "Limits"}, table=topics_table)

    topic = get_topic("T001", table=topics_table)

    assert topic["name"] == "Limits"


def test_list_topics_by_syllabus(topics_table):
    create_topic({"id": "T001", "syllabus_id": "S001", "name": "Limits"}, table=topics_table)
    create_topic({"id": "T002", "syllabus_id": "S001", "name": "Derivatives"}, table=topics_table)
    create_topic({"id": "T003", "syllabus_id": "S002", "name": "Other"}, table=topics_table)

    topics = list_topics_by_syllabus("S001", table=topics_table)

    assert {t["id"] for t in topics} == {"T001", "T002"}


def test_update_topic(topics_table):
    create_topic({"id": "T001", "syllabus_id": "S001", "name": "Limits"}, table=topics_table)

    updated = update_topic("T001", {"name": "Limits and Continuity"}, table=topics_table)

    assert updated["name"] == "Limits and Continuity"
    assert get_topic("T001", table=topics_table)["name"] == "Limits and Continuity"


def test_get_topic_missing_raises_not_found(topics_table):
    with pytest.raises(NotFoundError):
        get_topic("missing", table=topics_table)


def test_create_topic_duplicate_raises(topics_table):
    create_topic({"id": "T001", "syllabus_id": "S001", "name": "Limits"}, table=topics_table)

    with pytest.raises(InvalidStateError):
        create_topic({"id": "T001", "syllabus_id": "S001", "name": "Limits again"}, table=topics_table)


@pytest.mark.parametrize(
    "payload",
    [
        {"id": "T001", "syllabus_id": "S001"},
        {"id": "", "syllabus_id": "S001", "name": "Limits"},
        {"id": "T001", "syllabus_id": "", "name": "Limits"},
        {"id": "T001", "syllabus_id": "S001", "name": " "},
        "not-a-dict",
    ],
)
def test_create_topic_invalid_input(topics_table, payload):
    with pytest.raises(ValidationError):
        create_topic(payload, table=topics_table)


def test_update_topic_invalid_input(topics_table):
    create_topic({"id": "T001", "syllabus_id": "S001", "name": "Limits"}, table=topics_table)

    with pytest.raises(ValidationError):
        update_topic("T001", {}, table=topics_table)
    with pytest.raises(ValidationError):
        update_topic("T001", {"name": ""}, table=topics_table)
    with pytest.raises(ValidationError):
        update_topic("T001", {"unknown": "x"}, table=topics_table)


def test_get_topic_for_classification_requires_approved_syllabus(topics_table, syllabi_table):
    create_syllabus({"id": "S001", "course_id": "C001", "name": "Math"}, table=syllabi_table)
    create_topic({"id": "T001", "syllabus_id": "S001", "name": "Limits"}, table=topics_table)

    with pytest.raises(InvalidStateError):
        get_topic_for_classification("T001", topics_table=topics_table, syllabi_table=syllabi_table)


def test_get_topic_for_classification_allows_approved_syllabus(topics_table, syllabi_table):
    create_syllabus({"id": "S001", "course_id": "C001", "name": "Math"}, table=syllabi_table)
    update_syllabus_status("S001", "approved", table=syllabi_table)
    create_topic({"id": "T001", "syllabus_id": "S001", "name": "Limits"}, table=topics_table)

    topic = get_topic_for_classification("T001", topics_table=topics_table, syllabi_table=syllabi_table)

    assert topic["id"] == "T001"


def test_get_topic_for_classification_missing_topic_raises(topics_table, syllabi_table):
    with pytest.raises(NotFoundError):
        get_topic_for_classification("missing", topics_table=topics_table, syllabi_table=syllabi_table)
