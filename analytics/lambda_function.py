"""GET /courses/{id}/analytics?year=YYYY behind an API Gateway Cognito authorizer."""
import json
import re
from pathlib import Path

from analytics import summarize


def load_course(course_id):
    # Placeholder until Role 2's repository exists: reads the synthetic fixture.
    data = json.loads(Path(__file__).with_name("fixture.json").read_text())
    return data if course_id == data["course_id"] else None


def _reply(status, body):
    return {"statusCode": status, "body": json.dumps(body),
            "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"}}


def _as_dict(value):
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise TypeError("expected an object")
    return value


def lambda_handler(event, context):
    try:
        event = _as_dict(event)
        context_data = _as_dict(event.get("requestContext"))
        claims = _as_dict(_as_dict(context_data.get("authorizer")).get("claims"))
        if not claims:
            return _reply(401, {"ok": False, "error": "Sign in required"})
        course_id = _as_dict(event.get("pathParameters")).get("id")
        year = _as_dict(event.get("queryStringParameters")).get("year")
    except TypeError:
        return _reply(400, {"ok": False, "error": "Malformed request"})
    if year is not None and not (isinstance(year, str) and re.fullmatch(r"[0-9]{4}", year)):
        return _reply(400, {"ok": False, "error": "year must be YYYY"})
    course = load_course(course_id)
    if course is None:
        return _reply(404, {"ok": False, "error": "Course not found"})
    syllabus = course.get("syllabus") or {}
    if syllabus.get("status") != "approved":
        return _reply(409, {"ok": False, "error": "Syllabus is not approved"})
    try:
        result = summarize(course["questions"], syllabus["topics"], course_id,
                           int(year) if year else None)
    except ValueError as error:
        return _reply(409, {"ok": False, "error": str(error)})
    return _reply(200, {"ok": True, "data": result})
