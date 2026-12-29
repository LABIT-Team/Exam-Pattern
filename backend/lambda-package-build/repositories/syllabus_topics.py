from copy import deepcopy

from common.errors import NotFoundError, ValidationError
from repositories.db import put_item_if_absent, scan_all, update_item_if_exists


REQUIRED_TOPIC_FIELDS = ("id", "syllabus_id", "name")
UPDATABLE_TOPIC_FIELDS = ("name", "description", "code")


def _require_non_empty_string(value, field_name):
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field_name} must be a non-empty string")
    return value


def _validate_topic(topic):
    if not isinstance(topic, dict):
        raise ValidationError("Topic must be an object")
    for field in REQUIRED_TOPIC_FIELDS:
        _require_non_empty_string(topic.get(field), field)
    for field in ("description", "code"):
        if field in topic and topic[field] is not None:
            _require_non_empty_string(topic[field], field)


def create_topic(table, topic):
    """Create a syllabus topic record.

    Assumes the topics table primary key is `id` (physical key design requires
    Member 1 confirmation). Uses a conditional write to prevent accidental overwrites.
    """
    _validate_topic(topic)
    item = deepcopy(topic)
    put_item_if_absent(
        table,
        item,
        condition_expression="attribute_not_exists(id)",
        duplicate_message=f"Topic already exists: {item['id']}",
    )
    return deepcopy(item)


def get_topic_by_id(table, topic_id):
    _require_non_empty_string(topic_id, "topic_id")
    result = table.get_item(Key={"id": topic_id})
    item = result.get("Item")
    if not item:
        raise NotFoundError(f"Topic not found: {topic_id}")
    return deepcopy(item)


def list_topics_by_syllabus(table, syllabus_id):
    _require_non_empty_string(syllabus_id, "syllabus_id")
    items = scan_all(table)
    return [deepcopy(item) for item in items if item.get("syllabus_id") == syllabus_id]


def update_topic(table, topic_id, updates):
    """Update mutable topic fields (name/description/code)."""
    _require_non_empty_string(topic_id, "topic_id")
    if not isinstance(updates, dict) or not updates:
        raise ValidationError("updates must be a non-empty object")

    unknown = [field for field in updates if field not in UPDATABLE_TOPIC_FIELDS]
    if unknown:
        raise ValidationError(f"Unsupported topic fields: {', '.join(unknown)}")

    for field in UPDATABLE_TOPIC_FIELDS:
        if field in updates:
            _require_non_empty_string(updates[field], field)

    # Ensure topic exists.
    get_topic_by_id(table, topic_id)

    expression_parts = []
    names = {}
    values = {}
    for index, field in enumerate(UPDATABLE_TOPIC_FIELDS):
        if field in updates:
            name_key = f"#f{index}"
            value_key = f":v{index}"
            names[name_key] = field
            values[value_key] = updates[field]
            expression_parts.append(f"{name_key} = {value_key}")

    update_item_if_exists(
        table,
        key={"id": topic_id},
        condition_expression="attribute_exists(id)",
        missing_message=f"Topic not found: {topic_id}",
        UpdateExpression="SET " + ", ".join(expression_parts),
        ExpressionAttributeNames=names,
        ExpressionAttributeValues=values,
    )
    return get_topic_by_id(table, topic_id)
