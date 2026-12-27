import pytest

from common.errors import AccessDeniedError, NotFoundError
from services.memberships_service import (
    check_membership_role,
    create_membership,
    get_membership,
)


class FakeTable:
    """Minimal fake DynamoDB table for service tests (fake-table injection)."""

    def __init__(self, key_names):
        self.key_names = tuple(key_names)
        self.items = {}

    def _key(self, key):
        return tuple(key[name] for name in self.key_names)

    def put_item(self, Item, ConditionExpression=None, **kwargs):
        if ConditionExpression == "attribute_not_exists(course_id) AND attribute_not_exists(user_id)":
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
def memberships_table():
    return FakeTable(["course_id", "user_id"])


def test_create_membership_with_fake_table(memberships_table):
    membership = {"course_id": "C001", "user_id": "U001", "role": "instructor"}

    created = create_membership(membership, table=memberships_table)

    assert created == membership
    # confirm fake table was used (injection)
    assert memberships_table.items[("C001", "U001")]["role"] == "instructor"


def test_get_membership_with_fake_table(memberships_table):
    create_membership(
        {"course_id": "C001", "user_id": "U001", "role": "instructor"},
        table=memberships_table,
    )

    membership = get_membership("C001", "U001", table=memberships_table)

    assert membership["course_id"] == "C001"
    assert membership["user_id"] == "U001"
    assert membership["role"] == "instructor"


def test_get_membership_missing_raises_not_found(memberships_table):
    with pytest.raises(NotFoundError):
        get_membership("C001", "missing", table=memberships_table)


def test_check_membership_role_allows_authorized_role(memberships_table):
    create_membership(
        {"course_id": "C001", "user_id": "U001", "role": "instructor"},
        table=memberships_table,
    )

    membership = check_membership_role(
        "C001", "U001", allowed_roles={"instructor", "admin"}, table=memberships_table
    )

    assert membership["user_id"] == "U001"
    assert membership["role"] == "instructor"


def test_check_membership_role_denies_wrong_role(memberships_table):
    create_membership(
        {"course_id": "C001", "user_id": "U002", "role": "student"},
        table=memberships_table,
    )

    with pytest.raises(AccessDeniedError):
        check_membership_role(
            "C001", "U002", allowed_roles={"instructor", "admin"}, table=memberships_table
        )


def test_check_membership_role_denies_missing_membership(memberships_table):
    with pytest.raises(AccessDeniedError):
        check_membership_role(
            "C001", "missing", allowed_roles={"instructor", "admin"}, table=memberships_table
        )
