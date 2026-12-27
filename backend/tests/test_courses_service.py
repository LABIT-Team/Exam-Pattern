import pytest

from common.errors import NotFoundError
from services.courses_service import create_course, get_course, list_courses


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


@pytest.fixture
def courses_table():
    return FakeTable(["id"])


def test_create_course_with_fake_table(courses_table):
    created = create_course({"id": "C001", "name": "Software Testing"}, table=courses_table)

    assert created == {"id": "C001", "name": "Software Testing"}
    # confirm fake table was used (injection) and holds the record
    assert courses_table.items[("C001",)]["name"] == "Software Testing"


def test_get_course_with_fake_table(courses_table):
    create_course({"id": "C001", "name": "Software Testing"}, table=courses_table)

    course = get_course("C001", table=courses_table)

    assert course["id"] == "C001"
    assert course["name"] == "Software Testing"


def test_list_courses_with_fake_table(courses_table):
    create_course({"id": "C001", "name": "Course 1"}, table=courses_table)
    create_course({"id": "C002", "name": "Course 2"}, table=courses_table)

    courses = list_courses(table=courses_table)

    assert {course["id"] for course in courses} == {"C001", "C002"}


def test_get_course_missing_raises_not_found(courses_table):
    with pytest.raises(NotFoundError):
        get_course("missing", table=courses_table)
