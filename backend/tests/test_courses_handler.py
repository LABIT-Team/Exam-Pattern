import json

import pytest

from handlers.courses import handle_courses


class FakeTable:
    """Minimal fake DynamoDB table for handler tests (no AWS)."""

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


@pytest.fixture
def trusted_auth(monkeypatch):
    # Test-only trusted context; production auth contract is unresolved.
    monkeypatch.setattr("common.lambda_api.extract_auth_context", lambda event: {"subject": "test-user"})


def _event(method, path_params=None, body=None):
    event = {
        "httpMethod": method,
        "pathParameters": path_params,
        "headers": {"Content-Type": "application/json"},
    }
    if body is not None:
        event["body"] = json.dumps(body)
    return event


def test_get_courses_returns_list_when_authenticated(trusted_auth, courses_table):
    courses_table.put_item(Item={"id": "C001", "name": "Course 1"})
    courses_table.put_item(Item={"id": "C002", "name": "Course 2"})

    response = handle_courses(_event("GET"), table=courses_table)

    assert response["statusCode"] == 200
    payload = json.loads(response["body"])
    assert payload["ok"] is True
    assert {c["id"] for c in payload["data"]} == {"C001", "C002"}


def test_get_course_by_id_returns_course_when_authenticated(trusted_auth, courses_table):
    courses_table.put_item(Item={"id": "C001", "name": "Software Testing"})

    response = handle_courses(_event("GET", path_params={"course_id": "C001"}), table=courses_table)

    assert response["statusCode"] == 200
    payload = json.loads(response["body"])
    assert payload == {"ok": True, "data": {"id": "C001", "name": "Software Testing"}}


def test_get_course_missing_returns_404_when_authenticated(trusted_auth, courses_table):
    response = handle_courses(_event("GET", path_params={"course_id": "missing"}), table=courses_table)

    assert response["statusCode"] == 404
    payload = json.loads(response["body"])
    assert payload["ok"] is False
    assert "Course not found" in payload["error"]


def test_get_course_malformed_path_param_returns_400(trusted_auth, courses_table):
    response = handle_courses(_event("GET", path_params={"course_id": "   "}), table=courses_table)

    assert response["statusCode"] == 400
    payload = json.loads(response["body"])
    assert payload["ok"] is False


def test_malformed_json_body_returns_400(trusted_auth, courses_table):
    event = {
        "httpMethod": "GET",
        "pathParameters": None,
        "headers": {"Content-Type": "application/json"},
        "body": "{not-json",
    }

    response = handle_courses(event, table=courses_table)

    assert response["statusCode"] == 400
    payload = json.loads(response["body"])
    assert payload["ok"] is False
    assert payload["error"] == "Request body must be valid JSON"


def test_unauthenticated_get_courses_is_rejected_fail_closed(courses_table):
    response = handle_courses(_event("GET"), table=courses_table)

    assert response["statusCode"] == 403
    payload = json.loads(response["body"])
    assert payload["ok"] is False


def test_unauthenticated_get_course_by_id_is_rejected_fail_closed(courses_table):
    courses_table.put_item(Item={"id": "C001", "name": "Software Testing"})

    response = handle_courses(_event("GET", path_params={"course_id": "C001"}), table=courses_table)

    assert response["statusCode"] == 403
    payload = json.loads(response["body"])
    assert payload["ok"] is False
    # Ensure no data leak on unauthenticated request.
    assert "data" not in payload


def test_post_courses_is_blocked_pending_auth_contract(trusted_auth, courses_table):
    response = handle_courses(_event("POST", body={"id": "C001", "name": "New"}), table=courses_table)

    assert response["statusCode"] == 403
    payload = json.loads(response["body"])
    assert payload["ok"] is False
    assert "blocked" in payload["error"].lower()
    # Fail closed: no record created.
    assert courses_table.items == {}


def test_unsupported_method_returns_400(trusted_auth, courses_table):
    response = handle_courses(_event("PUT"), table=courses_table)

    assert response["statusCode"] == 400
    payload = json.loads(response["body"])
    assert payload["ok"] is False


def test_client_supplied_role_or_user_id_is_not_trusted(courses_table):
    # Even if caller supplies role/user IDs, missing trusted auth => fail closed.
    event = {
        "httpMethod": "GET",
        "pathParameters": None,
        "queryStringParameters": {"role": "admin", "userId": "U1"},
        "headers": {"x-user-role": "admin", "x-user-id": "U1"},
        "body": json.dumps({"role": "admin", "userId": "U1"}),
    }

    response = handle_courses(event, table=courses_table)

    assert response["statusCode"] == 403
    payload = json.loads(response["body"])
    assert payload["ok"] is False
