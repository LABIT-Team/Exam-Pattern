from copy import deepcopy

from common.errors import InvalidStateError, NotFoundError, ValidationError
from repositories.db import put_item_if_absent, scan_all, update_item_if_exists


REQUIRED_QUESTION_FIELDS = ("id", "paper_id", "prompt")


def _require_non_empty_string(value, field_name):
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field_name} must be a non-empty string")
    return value


def _validate_question(question):
    if not isinstance(question, dict):
        raise ValidationError("Question must be an object")
    for field in REQUIRED_QUESTION_FIELDS:
        _require_non_empty_string(question.get(field), field)
    # Validate optional text fields when present.
    if "status" in question and question["status"] is not None:
        _require_non_empty_string(question["status"], "status")
    if "topic_id" in question and question["topic_id"] is not None:
        _require_non_empty_string(question["topic_id"], "topic_id")


def _normalize_question(question):
    item = deepcopy(question)
    # Enforce workflow: newly created questions always start as draft.
    item["status"] = "draft"
    item.setdefault("topic_id", None)
    return item


def create_question(table, question):
    """Create a single extracted question record.

    Assumes the questions table primary key is `id` (not changed until infra confirms).
    Uses a conditional write to prevent duplicate records.
    """
    _validate_question(question)
    item = _normalize_question(question)
    put_item_if_absent(
        table,
        item,
        condition_expression="attribute_not_exists(id)",
        duplicate_message=f"Question already exists: {item['id']}",
    )
    return deepcopy(item)


def create_questions(table, questions):
    """Create multiple extracted question records.

    Safety notes (no DynamoDB transaction/rollback available here):
    - The full batch is validated and checked for duplicate IDs within the batch
      before any writes, preventing partial writes from validation errors or
      in-batch duplicate IDs.
    - If a write fails because an ID already exists in the table (or due to an
      external/race condition), items written before the failure remain stored.
      Callers should handle this as a partial-failure case; atomic batch creation
      requires a confirmed DynamoDB/key/transaction design decision.
    """
    if not isinstance(questions, list):
        raise ValidationError("Questions must be a list")

    # Preflight: validate all items and detect duplicate IDs within the batch
    # before performing any writes.
    normalized_items = []
    seen_ids = set()
    for question in questions:
        _validate_question(question)
        item = _normalize_question(question)
        question_id = item["id"]
        if question_id in seen_ids:
            raise InvalidStateError(f"Duplicate question ID in batch: {question_id}")
        seen_ids.add(question_id)
        normalized_items.append(item)

    created = []
    for item in normalized_items:
        put_item_if_absent(
            table,
            item,
            condition_expression="attribute_not_exists(id)",
            duplicate_message=f"Question already exists: {item['id']}",
        )
        created.append(deepcopy(item))
    return created


def get_question_by_id(table, question_id):
    _require_non_empty_string(question_id, "question_id")
    result = table.get_item(Key={"id": question_id})
    item = result.get("Item")
    if not item:
        raise NotFoundError(f"Question not found: {question_id}")
    return deepcopy(item)


def list_questions_by_paper(table, paper_id):
    _require_non_empty_string(paper_id, "paper_id")
    items = scan_all(table)
    return [deepcopy(item) for item in items if item.get("paper_id") == paper_id]


def update_ai_topic_classification(table, question_id, topic_id):
    _require_non_empty_string(question_id, "question_id")
    if topic_id is not None:
        _require_non_empty_string(topic_id, "topic_id")
    # topic_id may be None when classification is unclassified/cleared.
    get_question_by_id(table, question_id)
    update_item_if_exists(
        table,
        key={"id": question_id},
        condition_expression="attribute_exists(id)",
        missing_message=f"Question not found: {question_id}",
        UpdateExpression="SET topic_id = :topic_id",
        ExpressionAttributeValues={":topic_id": topic_id},
    )
    return get_question_by_id(table, question_id)


def update_question_prompt(table, question_id, prompt):
    _require_non_empty_string(question_id, "question_id")
    _require_non_empty_string(prompt, "prompt")
    get_question_by_id(table, question_id)
    update_item_if_exists(
        table,
        key={"id": question_id},
        condition_expression="attribute_exists(id)",
        missing_message=f"Question not found: {question_id}",
        UpdateExpression="SET prompt = :prompt",
        ExpressionAttributeValues={":prompt": prompt},
    )
    return get_question_by_id(table, question_id)


def update_question_status(table, question_id, status):
    _require_non_empty_string(question_id, "question_id")
    _require_non_empty_string(status, "status")
    get_question_by_id(table, question_id)
    update_item_if_exists(
        table,
        key={"id": question_id},
        condition_expression="attribute_exists(id)",
        missing_message=f"Question not found: {question_id}",
        UpdateExpression="SET #status = :status",
        ExpressionAttributeNames={"#status": "status"},
        ExpressionAttributeValues={":status": status},
    )
    return get_question_by_id(table, question_id)


def list_published_questions_by_paper(table, paper_id):
    """Return only published questions for a paper (student-visible view)."""
    _require_non_empty_string(paper_id, "paper_id")
    items = scan_all(table)
    return [
        deepcopy(item)
        for item in items
        if item.get("paper_id") == paper_id and item.get("status") == "published"
    ]
