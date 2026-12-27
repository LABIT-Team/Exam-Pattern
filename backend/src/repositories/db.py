import os

from common.errors import InvalidStateError, NotFoundError


TABLE_ENV_VARS = {
    "courses": "COURSES_TABLE",
    "memberships": "MEMBERSHIPS_TABLE",
    "papers": "PAPERS_TABLE",
    "questions": "QUESTIONS_TABLE",
    "syllabi": "SYLLABI_TABLE",
    "syllabus_topics": "SYLLABUS_TOPICS_TABLE",
    "processing_jobs": "PROCESSING_JOBS_TABLE",
}


def get_table_name(resource_name):
    env_var = TABLE_ENV_VARS.get(resource_name)
    if env_var is None:
        raise KeyError(f"Unknown resource: {resource_name}")

    table_name = os.environ.get(env_var)
    if not table_name:
        raise RuntimeError(f"Missing required environment variable: {env_var}")
    return table_name


def get_dynamodb_resource():
    """Return a boto3 DynamoDB resource configured from environment variables.

    Imported lazily so repository modules can be imported and tested without boto3.
    """
    import boto3  # type: ignore

    region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION")
    endpoint_url = os.environ.get("DYNAMODB_ENDPOINT_URL")
    kwargs = {}
    if region:
        kwargs["region_name"] = region
    if endpoint_url:
        kwargs["endpoint_url"] = endpoint_url
    return boto3.resource("dynamodb", **kwargs)


def get_table(resource_name, dynamodb_resource=None):
    resource = dynamodb_resource or get_dynamodb_resource()
    return resource.Table(get_table_name(resource_name))


def scan_all(table, **kwargs):
    """Scan a DynamoDB table and return all matching items, handling pagination."""
    items = []
    response = table.scan(**kwargs)
    items.extend(response.get("Items", []))
    while response.get("LastEvaluatedKey"):
        response = table.scan(ExclusiveStartKey=response["LastEvaluatedKey"], **kwargs)
        items.extend(response.get("Items", []))
    return items


def query_all(table, **kwargs):
    """Query a DynamoDB table and return all matching items, handling pagination."""
    items = []
    response = table.query(**kwargs)
    items.extend(response.get("Items", []))
    while response.get("LastEvaluatedKey"):
        response = table.query(ExclusiveStartKey=response["LastEvaluatedKey"], **kwargs)
        items.extend(response.get("Items", []))
    return items


def _is_conditional_check_failed(exc):
    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        code = response.get("Error", {}).get("Code")
        if code == "ConditionalCheckFailedException":
            return True
    return exc.__class__.__name__ == "ConditionalCheckFailedException"


def put_item_if_absent(table, item, condition_expression, duplicate_message):
    """Create an item only when the condition passes.

    Used for duplicate-record protection (conditional write). Translates DynamoDB
    conditional-check failures into the project's existing InvalidStateError.
    """
    try:
        table.put_item(Item=item, ConditionExpression=condition_expression)
    except Exception as exc:
        if _is_conditional_check_failed(exc):
            raise InvalidStateError(duplicate_message) from exc
        raise


def update_item_if_exists(table, *, key, condition_expression, missing_message, **kwargs):
    """Update an item only when the existence condition passes.

    Used for atomic missing-record guards on updates. Translates DynamoDB
    conditional-check failures into NotFoundError (consistent with existing
    update behavior for missing records).
    """
    try:
        return table.update_item(Key=key, ConditionExpression=condition_expression, **kwargs)
    except Exception as exc:
        if _is_conditional_check_failed(exc):
            raise NotFoundError(missing_message) from exc
        raise
