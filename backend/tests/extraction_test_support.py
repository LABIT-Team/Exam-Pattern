"""Minimal fake DynamoDB table used by extraction integration tests."""

from __future__ import annotations


class ConditionalCheckFailedException(Exception):
    def __init__(self):
        self.response = {"Error": {"Code": "ConditionalCheckFailedException"}}


class FakeTable:
    """Fake table with conditional writes and simple SET update expressions."""

    def __init__(self, key_names):
        self.key_names = tuple(key_names)
        self.items = {}
        self.put_count = 0
        self.update_count = 0

    def _key(self, key):
        return tuple(key[name] for name in self.key_names)

    def put_item(self, Item, ConditionExpression=None, **kwargs):
        key = self._key(Item)
        if ConditionExpression == "attribute_not_exists(id)" and key in self.items:
            raise ConditionalCheckFailedException()
        if ConditionExpression == "attribute_not_exists(course_id) AND attribute_not_exists(user_id)" and key in self.items:
            raise ConditionalCheckFailedException()
        self.items[key] = dict(Item)
        self.put_count += 1

    def get_item(self, Key):
        item = self.items.get(self._key(Key))
        return {"Item": dict(item)} if item else {}

    def scan(self, **kwargs):
        return {"Items": [dict(item) for item in self.items.values()]}

    def _condition_passes(self, condition, key, names, values):
        if not condition:
            return True
        item = self.items.get(key, {})
        if condition == (
            "attribute_exists(id) AND (attribute_not_exists(#extraction_status) "
            "OR (#extraction_status <> :successful_extracted "
            "AND #extraction_status <> :successful_review))"
        ):
            if key not in self.items:
                return False
            current = item.get(names.get("#extraction_status", "#extraction_status"))
            return current not in {values[":successful_extracted"], values[":successful_review"]}
        if condition.startswith("attribute_exists(") and condition.endswith(")"):
            attr = names.get(condition[len("attribute_exists("):-1], condition[len("attribute_exists("):-1])
            return attr in self.key_names and key in self.items
        if condition.startswith("attribute_not_exists(") and condition.endswith(")"):
            attr = names.get(condition[len("attribute_not_exists("):-1], condition[len("attribute_not_exists("):-1])
            return attr not in item
        raise NotImplementedError(f"Unsupported condition: {condition}")

    def update_item(
        self,
        Key,
        UpdateExpression,
        ExpressionAttributeValues,
        ExpressionAttributeNames=None,
        ConditionExpression=None,
        **kwargs,
    ):
        key = self._key(Key)
        names = ExpressionAttributeNames or {}
        values = ExpressionAttributeValues or {}
        if not self._condition_passes(ConditionExpression, key, names, values):
            raise ConditionalCheckFailedException()
        if key not in self.items:
            raise KeyError("Item not found")
        item = self.items[key]
        if UpdateExpression.startswith("SET "):
            for assignment in UpdateExpression[len("SET "):].split(","):
                left, right = [part.strip() for part in assignment.split("=", 1)]
                item[names.get(left, left)] = values[right]
        else:
            raise NotImplementedError(f"Unsupported update expression: {UpdateExpression}")
        self.items[key] = item
        self.update_count += 1
        return {"Attributes": dict(item)}
