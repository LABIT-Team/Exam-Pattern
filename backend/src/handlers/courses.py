"""Lambda-compatible handlers for course endpoints.

Supported (fail-closed until trusted auth contract is confirmed):
- GET /courses
- GET /courses/{course_id}

Blocked pending team authorization contract:
- POST /courses (and any course mutation) because course-creation authorization
  rules are not confirmed. This handler fails closed.

Security:
- Never trusts user IDs or roles from request body/query/headers.
- Requires trusted auth context from the API Gateway adapter; if unresolved/missing,
  access is denied (fail closed).
"""

from __future__ import annotations

from typing import Any

from common.errors import AccessDeniedError, ValidationError
from common.lambda_api import build_response, error_response, parse_api_gateway_http_event
from services import courses_service


_AUTH_REQUIRED_MESSAGE = (
    "Authentication/authorization contract is unresolved; trusted identity is required"
)
_POST_COURSES_BLOCKED_MESSAGE = (
    "POST /courses is blocked pending team authorization contract"
)


def _require_trusted_auth(request: dict[str, Any]) -> dict[str, Any]:
    auth_context = request.get("auth_context")
    if auth_context is None:
        raise AccessDeniedError(_AUTH_REQUIRED_MESSAGE)
    if not isinstance(auth_context, dict):
        # Do not guess claim formats; fail closed.
        raise AccessDeniedError(_AUTH_REQUIRED_MESSAGE)
    return auth_context


def _get_course_id(path_params: dict[str, Any]) -> str | None:
    # Route parameter name is not fully contracted; accept common names without guessing auth.
    for key in ("course_id", "courseId", "id"):
        value = path_params.get(key)
        if value is not None:
            if not isinstance(value, str) or not value.strip():
                raise ValidationError("course_id path parameter must be a non-empty string")
            return value
    return None


def handle_courses(event: dict[str, Any], context: Any = None, *, table=None) -> dict[str, Any]:
    """Lambda-compatible handler for course routes."""
    try:
        request = parse_api_gateway_http_event(event)
        _require_trusted_auth(request)

        method = request["method"]
        course_id = _get_course_id(request["path_params"])

        if method == "GET" and course_id is None:
            courses = courses_service.list_courses(table=table)
            return build_response(200, {"ok": True, "data": courses})

        if method == "GET" and course_id is not None:
            course = courses_service.get_course(course_id, table=table)
            return build_response(200, {"ok": True, "data": course})

        if method == "POST" and course_id is None:
            # Do not implement creation without confirmed authorization rules.
            raise AccessDeniedError(_POST_COURSES_BLOCKED_MESSAGE)

        raise ValidationError("Unsupported route or method")
    except Exception as exc:
        return error_response(exc)


# Conventional Lambda entrypoint name.
lambda_handler = handle_courses
