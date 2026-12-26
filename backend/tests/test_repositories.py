import pytest

from common.errors import AccessDeniedError, InvalidStateError, NotFoundError, ValidationError
from repositories.courses import create_course, get_course_by_id, list_courses
from repositories.db import query_all, scan_all
from repositories.memberships import (
    check_user_membership_and_role,
    create_membership,
    get_membership,
)
from repositories.papers import (
    create_paper,
    get_paper_by_id,
    list_papers_by_course,
    update_paper_processing_status,
)
from repositories.questions import (
    create_question,
    create_questions,
    get_question_by_id,
    list_published_questions_by_paper,
    list_questions_by_paper,
    update_ai_topic_classification,
    update_question_status,
)


class FakeConditionalCheckFailedException(Exception):
    def __init__(self):
        self.response = {
            "Error": {
                "Code": "ConditionalCheckFailedException",
                "Message": "The conditional request failed",
            }
        }
        super().__init__("ConditionalCheckFailedException")


class FakeTable:
    """A small in-memory fake for DynamoDB Table operations used by repositories."""

    def __init__(self, key_names, scan_page_size=None):
        self.key_names = tuple(key_names)
        self.items = {}
        self.scan_page_size = scan_page_size
        self.put_calls = []

    def _key(self, key):
        return tuple(key[name] for name in self.key_names)

    def _condition_holds(self, condition_expression, item):
        # Supports the condition forms used by repositories.
        if condition_expression is None:
            return True
        if condition_expression.startswith("attribute_not_exists("):
            # Supports single attribute or AND-composed key attribute checks, e.g.:
            # attribute_not_exists(id)
            # attribute_not_exists(course_id) AND attribute_not_exists(user_id)
            parts = [part.strip() for part in condition_expression.split("AND")]
            attrs = []
            for part in parts:
                if not (part.startswith("attribute_not_exists(") and part.endswith(")")):
                    raise NotImplementedError(f"Unsupported condition: {condition_expression}")
                attr = part[len("attribute_not_exists("):-1]
                if attr not in self.key_names:
                    raise NotImplementedError(f"Unsupported condition attribute: {attr}")
                attrs.append(attr)
            # For this fake, "attribute_not_exists" on key attribute(s) means the item key does not exist.
            return self._key(item) not in self.items
        raise NotImplementedError(f"Unsupported condition: {condition_expression}")

    def put_item(self, Item, ConditionExpression=None, **kwargs):
        self.put_calls.append({"Item": dict(Item), "ConditionExpression": ConditionExpression})
        if not self._condition_holds(ConditionExpression, Item):
            raise FakeConditionalCheckFailedException()
        self.items[self._key(Item)] = dict(Item)

    def get_item(self, Key):
        item = self.items.get(self._key(Key))
        if item is None:
            return {}
        return {"Item": dict(item)}

    def scan(self, ExclusiveStartKey=None, **kwargs):
        # Repository layer filters in Python; scan returns all items.
        items = [dict(item) for item in self.items.values()]
        items.sort(key=lambda item: str(self._key(item)))
        start = 0
        if ExclusiveStartKey is not None:
            start = int(ExclusiveStartKey["index"])

        if self.scan_page_size is None:
            return {"Items": items[start:]}

        end = start + self.scan_page_size
        page = items[start:end]
        response = {"Items": page}
        if end < len(items):
            response["LastEvaluatedKey"] = {"index": end}
        return response

    def query(self, ExclusiveStartKey=None, **kwargs):
        # Minimal query fake for pagination tests (returns all items; real filtering not needed here).
        return self.scan(ExclusiveStartKey=ExclusiveStartKey, **kwargs)

    def update_item(self, Key, UpdateExpression, ExpressionAttributeValues, ExpressionAttributeNames=None):
        key = self._key(Key)
        if key not in self.items:
            raise KeyError("Item not found")
        item = self.items[key]
        names = ExpressionAttributeNames or {}

        if not UpdateExpression.startswith("SET "):
            raise NotImplementedError("Only SET updates are supported in FakeTable")

        assignments = UpdateExpression[len("SET "):].split(",")
        for assignment in assignments:
            left, right = [part.strip() for part in assignment.split("=", 1)]
            attr_name = names.get(left, left)
            item[attr_name] = ExpressionAttributeValues[right]

        self.items[key] = item
        return {"Attributes": dict(item)}


@pytest.fixture
def courses_table():
    return FakeTable(["id"])


@pytest.fixture
def memberships_table():
    return FakeTable(["course_id", "user_id"])


@pytest.fixture
def papers_table():
    return FakeTable(["id"])


@pytest.fixture
def questions_table():
    return FakeTable(["id"])


# --- pagination (db helpers) ---

def test_scan_all_handles_pagination():
    table = FakeTable(["id"], scan_page_size=1)
    table.put_item(Item={"id": "C001", "name": "One"})
    table.put_item(Item={"id": "C002", "name": "Two"})
    table.put_item(Item={"id": "C003", "name": "Three"})

    items = scan_all(table)

    assert {item["id"] for item in items} == {"C001", "C002", "C003"}


def test_query_all_handles_pagination():
    table = FakeTable(["id"], scan_page_size=2)
    table.put_item(Item={"id": "Q001"})
    table.put_item(Item={"id": "Q002"})
    table.put_item(Item={"id": "Q003"})

    items = query_all(table)

    assert {item["id"] for item in items} == {"Q001", "Q002", "Q003"}


# --- courses ---

def test_create_and_get_course(courses_table):
    created = create_course(courses_table, {"id": "C001", "name": "Software Testing"})

    assert created["id"] == "C001"
    assert get_course_by_id(courses_table, "C001")["name"] == "Software Testing"


def test_create_course_duplicate_raises(courses_table):
    create_course(courses_table, {"id": "C001", "name": "Software Testing"})

    with pytest.raises(InvalidStateError):
        create_course(courses_table, {"id": "C001", "name": "Another Name"})


def test_create_course_rejects_duplicate_without_overwrite(courses_table):
    create_course(courses_table, {"id": "C001", "name": "Original"})

    with pytest.raises(InvalidStateError):
        create_course(courses_table, {"id": "C001", "name": "Overwritten"})

    assert get_course_by_id(courses_table, "C001")["name"] == "Original"


def test_list_courses(courses_table):
    create_course(courses_table, {"id": "C001", "name": "Course 1"})
    create_course(courses_table, {"id": "C002", "name": "Course 2"})

    courses = list_courses(courses_table)

    assert {course["id"] for course in courses} == {"C001", "C002"}


def test_get_course_missing_raises(courses_table):
    with pytest.raises(NotFoundError):
        get_course_by_id(courses_table, "missing")


@pytest.mark.parametrize(
    "payload",
    [
        {"id": "C001"},
        {"name": "Missing id"},
        {"id": "", "name": "Bad id"},
        {"id": "   ", "name": "Bad id"},
        {"id": "C001", "name": ""},
        {"id": "C001", "name": "   "},
        {"id": 1, "name": "Bad id type"},
        {"id": "C001", "name": 2},
        "not-a-dict",
    ],
)
def test_create_course_invalid_input(courses_table, payload):
    with pytest.raises(ValidationError):
        create_course(courses_table, payload)


def test_get_course_invalid_id_raises(courses_table):
    with pytest.raises(ValidationError):
        get_course_by_id(courses_table, "")


# --- memberships ---

def test_create_and_get_membership(memberships_table):
    membership = {
        "course_id": "C001",
        "user_id": "U001",
        "role": "instructor",
    }

    created = create_membership(memberships_table, membership)

    assert created["role"] == "instructor"
    assert get_membership(memberships_table, "C001", "U001")["role"] == "instructor"


def test_create_membership_duplicate_raises(memberships_table):
    membership = {"course_id": "C001", "user_id": "U001", "role": "instructor"}
    create_membership(memberships_table, membership)

    with pytest.raises(InvalidStateError):
        create_membership(memberships_table, {**membership, "role": "admin"})


def test_membership_duplicate_protection_composite_key(memberships_table):
    # 1. A new membership can be created.
    created = create_membership(
        memberships_table,
        {"course_id": "C001", "user_id": "U001", "role": "instructor"},
    )
    assert created == {"course_id": "C001", "user_id": "U001", "role": "instructor"}

    # 2. A duplicate membership with the same course_id and user_id is rejected.
    with pytest.raises(InvalidStateError):
        create_membership(
            memberships_table,
            {"course_id": "C001", "user_id": "U001", "role": "admin"},
        )

    # 3. An existing membership is not overwritten.
    assert get_membership(memberships_table, "C001", "U001")["role"] == "instructor"

    # 4. Different users can belong to the same course.
    other = create_membership(
        memberships_table,
        {"course_id": "C001", "user_id": "U002", "role": "student"},
    )
    assert other["user_id"] == "U002"
    assert get_membership(memberships_table, "C001", "U001")["role"] == "instructor"
    assert get_membership(memberships_table, "C001", "U002")["role"] == "student"


def test_get_membership_missing_raises(memberships_table):
    with pytest.raises(NotFoundError):
        get_membership(memberships_table, "C001", "U404")


def test_get_membership_invalid_input_raises(memberships_table):
    with pytest.raises(ValidationError):
        get_membership(memberships_table, "", "U001")


def test_check_user_membership_and_role_allows_member(memberships_table):
    create_membership(
        memberships_table,
        {"course_id": "C001", "user_id": "U001", "role": "instructor"},
    )

    membership = check_user_membership_and_role(
        memberships_table, "C001", "U001", allowed_roles={"instructor", "admin"}
    )

    assert membership["user_id"] == "U001"


def test_check_user_membership_and_role_denies_wrong_role(memberships_table):
    create_membership(
        memberships_table,
        {"course_id": "C001", "user_id": "U002", "role": "student"},
    )

    with pytest.raises(AccessDeniedError):
        check_user_membership_and_role(
            memberships_table, "C001", "U002", allowed_roles={"instructor", "admin"}
        )


def test_check_user_membership_and_role_denies_non_member(memberships_table):
    with pytest.raises(AccessDeniedError):
        check_user_membership_and_role(memberships_table, "C001", "U404")


@pytest.mark.parametrize(
    "payload",
    [
        {"course_id": "C001", "user_id": "U001"},
        {"course_id": "", "user_id": "U001", "role": "instructor"},
        {"course_id": "C001", "user_id": " ", "role": "instructor"},
        {"course_id": "C001", "user_id": "U001", "role": ""},
        {"course_id": 1, "user_id": "U001", "role": "instructor"},
    ],
)
def test_create_membership_invalid_input(memberships_table, payload):
    with pytest.raises(ValidationError):
        create_membership(memberships_table, payload)


# --- papers ---

def test_create_and_get_paper(papers_table):
    created = create_paper(
        papers_table,
        {"id": "P001", "course_id": "C001", "filename": "exam.pdf", "status": "uploaded"},
    )

    assert created["id"] == "P001"
    assert get_paper_by_id(papers_table, "P001")["filename"] == "exam.pdf"


def test_create_paper_duplicate_raises(papers_table):
    create_paper(papers_table, {"id": "P001", "course_id": "C001", "status": "uploaded"})

    with pytest.raises(InvalidStateError):
        create_paper(papers_table, {"id": "P001", "course_id": "C001", "status": "uploaded"})


@pytest.mark.parametrize(
    "payload",
    [
        {"id": "P001"},
        {"id": "", "course_id": "C001"},
        {"id": "P001", "course_id": "  "},
        {"id": 1, "course_id": "C001"},
        "not-a-dict",
    ],
)
def test_create_paper_invalid_input(papers_table, payload):
    with pytest.raises(ValidationError):
        create_paper(papers_table, payload)


def test_list_papers_by_course(papers_table):
    create_paper(papers_table, {"id": "P001", "course_id": "C001", "status": "uploaded"})
    create_paper(papers_table, {"id": "P002", "course_id": "C001", "status": "uploaded"})
    create_paper(papers_table, {"id": "P003", "course_id": "C002", "status": "uploaded"})

    papers = list_papers_by_course(papers_table, "C001")

    assert {paper["id"] for paper in papers} == {"P001", "P002"}


def test_list_papers_by_course_invalid_input(papers_table):
    with pytest.raises(ValidationError):
        list_papers_by_course(papers_table, "")


def test_update_paper_processing_status(papers_table):
    create_paper(papers_table, {"id": "P001", "course_id": "C001", "status": "uploaded"})

    updated = update_paper_processing_status(papers_table, "P001", "extracted")

    assert updated["status"] == "extracted"
    assert get_paper_by_id(papers_table, "P001")["status"] == "extracted"


def test_update_paper_processing_status_missing_paper(papers_table):
    with pytest.raises(NotFoundError):
        update_paper_processing_status(papers_table, "missing", "extracted")


def test_update_paper_processing_status_invalid_input(papers_table):
    create_paper(papers_table, {"id": "P001", "course_id": "C001", "status": "uploaded"})

    with pytest.raises(ValidationError):
        update_paper_processing_status(papers_table, "P001", "")
    with pytest.raises(ValidationError):
        update_paper_processing_status(papers_table, "", "extracted")


# --- questions ---

def test_create_questions_and_list_by_paper(questions_table):
    created = create_questions(
        questions_table,
        [
            {"id": "Q001", "paper_id": "P001", "prompt": "Question 1"},
            {"id": "Q002", "paper_id": "P001", "prompt": "Question 2"},
            {"id": "Q003", "paper_id": "P002", "prompt": "Question 3"},
        ],
    )

    assert len(created) == 3
    questions = list_questions_by_paper(questions_table, "P001")
    assert {q["id"] for q in questions} == {"Q001", "Q002"}
    # Defaults applied on create
    assert all(q["status"] == "draft" for q in questions)
    assert all(q["topic_id"] is None for q in questions)


def test_create_question_duplicate_raises(questions_table):
    create_question(questions_table, {"id": "Q001", "paper_id": "P001", "prompt": "Q"})

    with pytest.raises(InvalidStateError):
        create_question(questions_table, {"id": "Q001", "paper_id": "P001", "prompt": "Q2"})


def test_get_question_missing_raises(questions_table):
    with pytest.raises(NotFoundError):
        get_question_by_id(questions_table, "missing")


@pytest.mark.parametrize(
    "payload",
    [
        {"id": "Q001", "paper_id": "P001"},
        {"id": "", "paper_id": "P001", "prompt": "Q"},
        {"id": "Q001", "paper_id": "", "prompt": "Q"},
        {"id": "Q001", "paper_id": "P001", "prompt": "   "},
        {"id": "Q001", "paper_id": "P001", "prompt": "Q", "status": ""},
        {"id": "Q001", "paper_id": "P001", "prompt": "Q", "topic_id": ""},
        "not-a-dict",
    ],
)
def test_create_question_invalid_input(questions_table, payload):
    with pytest.raises(ValidationError):
        create_question(questions_table, payload)


def test_create_questions_invalid_container(questions_table):
    with pytest.raises(ValidationError):
        create_questions(questions_table, {"id": "Q001"})


def test_update_ai_topic_classification(questions_table):
    create_question(questions_table, {"id": "Q001", "paper_id": "P001", "prompt": "Q"})

    updated = update_ai_topic_classification(questions_table, "Q001", "T001")

    assert updated["topic_id"] == "T001"
    assert get_question_by_id(questions_table, "Q001")["topic_id"] == "T001"


def test_update_ai_topic_classification_missing_question(questions_table):
    with pytest.raises(NotFoundError):
        update_ai_topic_classification(questions_table, "missing", "T001")


def test_update_ai_topic_classification_invalid_input(questions_table):
    create_question(questions_table, {"id": "Q001", "paper_id": "P001", "prompt": "Q"})

    with pytest.raises(ValidationError):
        update_ai_topic_classification(questions_table, "", "T001")
    with pytest.raises(ValidationError):
        update_ai_topic_classification(questions_table, "Q001", "")


def test_update_question_status(questions_table):
    create_question(questions_table, {"id": "Q001", "paper_id": "P001", "prompt": "Q"})

    updated = update_question_status(questions_table, "Q001", "published")

    assert updated["status"] == "published"


def test_update_question_status_missing_question(questions_table):
    with pytest.raises(NotFoundError):
        update_question_status(questions_table, "missing", "published")


def test_update_question_status_invalid_input(questions_table):
    create_question(questions_table, {"id": "Q001", "paper_id": "P001", "prompt": "Q"})

    with pytest.raises(ValidationError):
        update_question_status(questions_table, "Q001", "")
    with pytest.raises(ValidationError):
        update_question_status(questions_table, "", "published")


def test_list_published_questions_only_for_students(questions_table):
    create_question(
        questions_table,
        {"id": "Q001", "paper_id": "P001", "prompt": "Draft Q", "status": "draft", "topic_id": "T1"},
    )
    create_question(
        questions_table,
        {"id": "Q002", "paper_id": "P001", "prompt": "Published Q", "status": "published", "topic_id": "T1"},
    )
    create_question(
        questions_table,
        {"id": "Q003", "paper_id": "P002", "prompt": "Other paper", "status": "published", "topic_id": "T2"},
    )

    visible = list_published_questions_by_paper(questions_table, "P001")

    assert [q["id"] for q in visible] == ["Q002"]
    assert all(q["status"] == "published" for q in visible)


def test_list_published_questions_invalid_input(questions_table):
    with pytest.raises(ValidationError):
        list_published_questions_by_paper(questions_table, " ")
