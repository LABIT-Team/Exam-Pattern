import pytest

from common.errors import InvalidStateError, NotFoundError, ValidationError
from services.syllabi_service import (
    create_syllabus,
    get_syllabus,
    list_syllabi_for_course,
    update_syllabus_status,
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


def test_create_syllabus_with_fake_table(syllabi_table):
    created = create_syllabus(
        {"id": "S001", "course_id": "C001", "name": "Math Syllabus"},
        table=syllabi_table,
    )

    assert created["id"] == "S001"
    assert created["course_id"] == "C001"
    assert created["status"] == "draft"
    assert syllabi_table.items[("S001",)]["name"] == "Math Syllabus"


def test_create_syllabus_forces_draft_even_if_approved_supplied(syllabi_table):
    created = create_syllabus(
        {"id": "S001", "course_id": "C001", "name": "Math Syllabus", "status": "approved"},
        table=syllabi_table,
    )

    assert created["status"] == "draft"
    assert get_syllabus("S001", table=syllabi_table)["status"] == "draft"


def test_get_syllabus_with_fake_table(syllabi_table):
    create_syllabus({"id": "S001", "course_id": "C001", "name": "Math Syllabus"}, table=syllabi_table)

    syllabus = get_syllabus("S001", table=syllabi_table)

    assert syllabus["id"] == "S001"
    assert syllabus["name"] == "Math Syllabus"


def test_list_syllabi_for_course(syllabi_table):
    create_syllabus({"id": "S001", "course_id": "C001", "name": "S1"}, table=syllabi_table)
    create_syllabus({"id": "S002", "course_id": "C001", "name": "S2"}, table=syllabi_table)
    create_syllabus({"id": "S003", "course_id": "C002", "name": "S3"}, table=syllabi_table)

    syllabi = list_syllabi_for_course("C001", table=syllabi_table)

    assert {s["id"] for s in syllabi} == {"S001", "S002"}


def test_update_syllabus_status(syllabi_table):
    create_syllabus({"id": "S001", "course_id": "C001", "name": "S1"}, table=syllabi_table)

    updated = update_syllabus_status("S001", "approved", table=syllabi_table)

    assert updated["status"] == "approved"
    assert get_syllabus("S001", table=syllabi_table)["status"] == "approved"


def test_get_syllabus_missing_raises_not_found(syllabi_table):
    with pytest.raises(NotFoundError):
        get_syllabus("missing", table=syllabi_table)


def test_update_syllabus_status_missing_raises_not_found(syllabi_table):
    with pytest.raises(NotFoundError):
        update_syllabus_status("missing", "approved", table=syllabi_table)


def test_create_syllabus_duplicate_raises(syllabi_table):
    create_syllabus({"id": "S001", "course_id": "C001", "name": "S1"}, table=syllabi_table)

    with pytest.raises(InvalidStateError):
        create_syllabus({"id": "S001", "course_id": "C001", "name": "S1 duplicate"}, table=syllabi_table)


@pytest.mark.parametrize(
    "payload",
    [
        {"id": "S001", "course_id": "C001"},
        {"id": "", "course_id": "C001", "name": "S1"},
        {"id": "S001", "course_id": "", "name": "S1"},
        {"id": "S001", "course_id": "C001", "name": "   "},
        "not-a-dict",
    ],
)
def test_create_syllabus_invalid_input(syllabi_table, payload):
    with pytest.raises(ValidationError):
        create_syllabus(payload, table=syllabi_table)
