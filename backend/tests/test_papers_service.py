import pytest

from common.errors import NotFoundError
from services.papers_service import (
    create_paper,
    get_paper,
    list_papers_for_course,
    update_paper_status,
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
def papers_table():
    return FakeTable(["id"])


def test_create_paper_with_fake_table(papers_table):
    created = create_paper(
        {"id": "P001", "course_id": "C001", "filename": "exam.pdf", "status": "uploaded"},
        table=papers_table,
    )

    assert created["id"] == "P001"
    # confirm fake table was used (injection)
    assert papers_table.items[("P001",)]["course_id"] == "C001"


def test_get_paper_with_fake_table(papers_table):
    create_paper(
        {"id": "P001", "course_id": "C001", "filename": "exam.pdf", "status": "uploaded"},
        table=papers_table,
    )

    paper = get_paper("P001", table=papers_table)

    assert paper["id"] == "P001"
    assert paper["filename"] == "exam.pdf"


def test_list_papers_for_course_with_fake_table(papers_table):
    create_paper({"id": "P001", "course_id": "C001", "status": "uploaded"}, table=papers_table)
    create_paper({"id": "P002", "course_id": "C001", "status": "uploaded"}, table=papers_table)
    create_paper({"id": "P003", "course_id": "C002", "status": "uploaded"}, table=papers_table)

    papers = list_papers_for_course("C001", table=papers_table)

    assert {paper["id"] for paper in papers} == {"P001", "P002"}


def test_update_paper_status_with_fake_table(papers_table):
    create_paper({"id": "P001", "course_id": "C001", "status": "uploaded"}, table=papers_table)

    updated = update_paper_status("P001", "processed", table=papers_table)

    assert updated["status"] == "processed"
    assert get_paper("P001", table=papers_table)["status"] == "processed"


def test_get_paper_missing_raises_not_found(papers_table):
    with pytest.raises(NotFoundError):
        get_paper("missing", table=papers_table)


def test_update_paper_status_missing_raises_not_found(papers_table):
    with pytest.raises(NotFoundError):
        update_paper_status("missing", "processed", table=papers_table)
