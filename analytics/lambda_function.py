"""GET /courses/{id}/analytics?year=YYYY behind an API Gateway Cognito authorizer."""
import json
import logging
import os
import re
from pathlib import Path

import backend_data
from analytics import summarize


def _sample():
    return json.loads(Path(__file__).with_name("fixture.json").read_text())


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
        authorizer = _as_dict(context_data.get("authorizer"))
        # REST APIs send authorizer.claims; HTTP API v2 sends authorizer.jwt.claims.
        claims = _as_dict(authorizer.get("claims") or _as_dict(authorizer.get("jwt")).get("claims"))
        if not claims:
            return _reply(401, {"ok": False, "error": "Sign in required"})
        course_id = _as_dict(event.get("pathParameters")).get("id")
        year = _as_dict(event.get("queryStringParameters")).get("year")
    except TypeError:
        return _reply(400, {"ok": False, "error": "Malformed request"})
    if year is not None and not (isinstance(year, str) and re.fullmatch(r"[0-9]{4}", year)):
        return _reply(400, {"ok": False, "error": "year must be YYYY"})
    try:
        if os.environ.get("ANALYTICS_USE_SAMPLE") == "1":
            course = _sample() if course_id == "C1" else None
            if course is None:
                return _reply(404, {"ok": False, "error": "Course not found"})
        else:
            tables = backend_data.aws_tables()
            user_id = claims.get("sub")
            if not (course_id and user_id and backend_data.is_member(tables, course_id, user_id)):
                return _reply(403, {"ok": False, "error": "Not a member of this course"})
            course = backend_data.load_course(tables, course_id)
        syllabus = course.get("syllabus") or {}
        if syllabus.get("status") != "approved":
            return _reply(409, {"ok": False, "error": "Syllabus is not approved"})
        result = summarize(course["questions"], syllabus["topics"], course_id,
                           int(year) if year else None)
    except ValueError as error:
        return _reply(409, {"ok": False, "error": str(error)})
    except Exception:
        logging.exception("analytics failed")
        return _reply(500, {"ok": False, "error": "Could not load course data"})
    result["syllabus_version"] = syllabus.get("version")
    result["missing_version_count"] = course.get("missing_version_count", 0)
    return _reply(200, {"ok": True, "data": result})
