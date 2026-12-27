import pytest

from common.errors import InvalidStateError, NotFoundError, ValidationError
from services.processing_jobs_service import (
    create_processing_job,
    get_processing_job,
    list_processing_jobs_for_paper,
    update_processing_job_status,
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
def jobs_table():
    return FakeTable(["id"])


def test_create_processing_job_with_fake_table(jobs_table):
    created = create_processing_job(
        {"id": "J001", "paper_id": "P001", "job_type": "extraction", "status": "queued"},
        table=jobs_table,
    )

    assert created["id"] == "J001"
    assert created["paper_id"] == "P001"
    assert jobs_table.items[("J001",)]["status"] == "queued"


def test_get_processing_job_with_fake_table(jobs_table):
    create_processing_job({"id": "J001", "paper_id": "P001"}, table=jobs_table)

    job = get_processing_job("J001", table=jobs_table)

    assert job["id"] == "J001"
    assert job["paper_id"] == "P001"


def test_list_processing_jobs_for_paper(jobs_table):
    create_processing_job({"id": "J001", "paper_id": "P001"}, table=jobs_table)
    create_processing_job({"id": "J002", "paper_id": "P001"}, table=jobs_table)
    create_processing_job({"id": "J003", "paper_id": "P002"}, table=jobs_table)

    jobs = list_processing_jobs_for_paper("P001", table=jobs_table)

    assert {job["id"] for job in jobs} == {"J001", "J002"}


def test_update_processing_job_status(jobs_table):
    create_processing_job({"id": "J001", "paper_id": "P001", "status": "queued"}, table=jobs_table)

    updated = update_processing_job_status("J001", "running", table=jobs_table)

    assert updated["status"] == "running"
    assert get_processing_job("J001", table=jobs_table)["status"] == "running"


def test_update_processing_job_status_accepts_any_non_empty_string(jobs_table):
    # Status transitions/vocabulary are not restricted by this layer.
    create_processing_job({"id": "J001", "paper_id": "P001", "status": "queued"}, table=jobs_table)

    updated = update_processing_job_status("J001", "custom_state", table=jobs_table)

    assert updated["status"] == "custom_state"


def test_get_processing_job_missing_raises_not_found(jobs_table):
    with pytest.raises(NotFoundError):
        get_processing_job("missing", table=jobs_table)


def test_update_processing_job_status_missing_raises_not_found(jobs_table):
    with pytest.raises(NotFoundError):
        update_processing_job_status("missing", "running", table=jobs_table)


def test_create_processing_job_duplicate_raises(jobs_table):
    create_processing_job({"id": "J001", "paper_id": "P001"}, table=jobs_table)

    with pytest.raises(InvalidStateError):
        create_processing_job({"id": "J001", "paper_id": "P001"}, table=jobs_table)


@pytest.mark.parametrize(
    "payload",
    [
        {"id": "J001"},
        {"paper_id": "P001"},
        {"id": "", "paper_id": "P001"},
        {"id": "J001", "paper_id": " "},
        {"id": 1, "paper_id": "P001"},
        "not-a-dict",
    ],
)
def test_create_processing_job_invalid_input(jobs_table, payload):
    with pytest.raises(ValidationError):
        create_processing_job(payload, table=jobs_table)


def test_create_processing_job_invalid_optional_fields(jobs_table):
    with pytest.raises(ValidationError):
        create_processing_job({"id": "J001", "paper_id": "P001", "status": ""}, table=jobs_table)
    with pytest.raises(ValidationError):
        create_processing_job({"id": "J001", "paper_id": "P001", "job_type": "  "}, table=jobs_table)


def test_update_processing_job_status_invalid_input(jobs_table):
    create_processing_job({"id": "J001", "paper_id": "P001"}, table=jobs_table)

    with pytest.raises(ValidationError):
        update_processing_job_status("J001", "", table=jobs_table)
    with pytest.raises(ValidationError):
        update_processing_job_status("", "running", table=jobs_table)
