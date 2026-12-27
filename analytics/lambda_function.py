"""GET /courses/{id}/analytics?year=YYYY behind an API Gateway Cognito authorizer."""
import json
from pathlib import Path

from analytics import summarize


def load_course(course_id):
    # Placeholder until Role 2's repository exists: reads the synthetic fixture.
    data = json.loads(Path(__file__).with_name("fixture.json").read_text())
    return data if course_id == data["course_id"] else None


def _reply(status, body):
    return {"statusCode": status, "body": json.dumps(body),
            "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"}}


def lambda_handler(event, context):
    claims = ((event.get("requestContext") or {}).get("authorizer") or {}).get("claims")
    if not claims:
        return _reply(401, {"ok": False, "error": "Sign in required"})
    course_id = (event.get("pathParameters") or {}).get("id")
    year = (event.get("queryStringParameters") or {}).get("year")
    if year is not None and not (year.isdigit() and len(year) == 4):
        return _reply(400, {"ok": False, "error": "year must be YYYY"})
    course = load_course(course_id)
    if course is None:
        return _reply(404, {"ok": False, "error": "Course not found"})
    result = summarize(course["questions"], course["topics"], course_id, int(year) if year else None)
    return _reply(200, {"ok": True, "data": result})
