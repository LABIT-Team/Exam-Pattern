"""Isolated API Gateway HTTP adapter utilities.

This module is intentionally thin and framework-agnostic. It normalizes API Gateway
HTTP request data and builds API Gateway-compatible JSON responses.

Integration points that are intentionally UNRESOLVED (do not guess):
- API Gateway payload format (REST API v1 vs HTTP API v2).
- Authentication/authorizer shape (Cognito/JWT/custom/Lambda authorizer claims).
- Trusted identity/user-id/role source.

Security rule: never trust client-supplied roles or identities.
"""

from __future__ import annotations

import json
from typing import Any

from common.errors import AccessDeniedError, InvalidStateError, NotFoundError, ValidationError


DEFAULT_JSON_HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type,Authorization",
    "Access-Control-Allow-Methods": "GET,POST,PATCH,PUT,OPTIONS",
}


def _normalize_headers(headers: Any) -> dict[str, Any]:
    if headers is None:
        return {}
    if not isinstance(headers, dict):
        raise ValidationError("Request headers must be an object")
    # Preserve original values but provide case-insensitive lookup by normalizing keys.
    return {str(k).lower(): v for k, v in headers.items()}


def _normalize_mapping(value: Any, field_name: str) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValidationError(f"{field_name} must be an object")
    return dict(value)


def extract_http_method(event: dict[str, Any]) -> str:
    """Extract HTTP method from common API Gateway event shapes without assuming format."""
    if not isinstance(event, dict):
        raise ValidationError("Event must be an object")

    method = event.get("httpMethod")
    if isinstance(method, str) and method.strip():
        return method.upper()

    request_context = event.get("requestContext")
    if isinstance(request_context, dict):
        http = request_context.get("http")
        if isinstance(http, dict):
            m = http.get("method")
            if isinstance(m, str) and m.strip():
                return m.upper()
        # Some integrations place method directly on requestContext.
        m = request_context.get("httpMethod")
        if isinstance(m, str) and m.strip():
            return m.upper()

    raise ValidationError("HTTP method is required")


def extract_path_parameters(event: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(event, dict):
        raise ValidationError("Event must be an object")
    return _normalize_mapping(event.get("pathParameters"), "Path parameters")


def extract_query_parameters(event: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(event, dict):
        raise ValidationError("Event must be an object")
    # v1/v2 common field. rawQueryString parsing is intentionally not guessed.
    return _normalize_mapping(event.get("queryStringParameters"), "Query parameters")


def extract_headers(event: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(event, dict):
        raise ValidationError("Event must be an object")
    return _normalize_headers(event.get("headers"))


def parse_json_body(event: dict[str, Any]) -> Any:
    """Parse JSON body from an API Gateway event.

    Returns None when no body is present.
    Raises ValidationError for malformed JSON or unsupported body types.
    """
    if not isinstance(event, dict):
        raise ValidationError("Event must be an object")

    body = event.get("body")
    if body is None:
        return None
    if body == "":
        return None

    # Some local tests/tools may provide an already-parsed dict/list body.
    if isinstance(body, (dict, list)):
        return body

    if not isinstance(body, str):
        raise ValidationError("Request body must be a JSON string")

    # If isBase64Encoded is present and true, decoding is format-dependent.
    # We do not guess decoding behavior beyond surfacing a clear validation error.
    if event.get("isBase64Encoded") is True:
        raise ValidationError("Base64-encoded request bodies are not supported by this adapter")

    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise ValidationError("Request body must be valid JSON") from exc


def extract_auth_context(event: dict[str, Any]) -> dict[str, Any] | None:
    """Extract trusted authentication context from API Gateway HTTP API v2 JWT claims."""

    if not isinstance(event, dict):
        raise ValidationError("Event must be an object")

    request_context = event.get("requestContext")
    if not isinstance(request_context, dict):
        return None

    authorizer = request_context.get("authorizer")
    if not isinstance(authorizer, dict):
        return None

    jwt = authorizer.get("jwt")
    if not isinstance(jwt, dict):
        return None

    claims = jwt.get("claims")
    if not isinstance(claims, dict):
        return None

    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject.strip():
        return None

    return {"claims": claims}


def parse_api_gateway_http_event(event: dict[str, Any]) -> dict[str, Any]:
    """Parse an API Gateway HTTP request event into a normalized structure.

    This parser is tolerant of missing optional fields and does not assume a
    specific API Gateway payload version. It does not perform authentication.
    """
    if not isinstance(event, dict):
        raise ValidationError("Event must be an object")

    return {
        "method": extract_http_method(event),
        "path_params": extract_path_parameters(event),
        "query_params": extract_query_parameters(event),
        "headers": extract_headers(event),
        "body": parse_json_body(event),
        "raw_body": event.get("body"),
        "is_base64_encoded": bool(event.get("isBase64Encoded", False)),
        # Auth is isolated and unresolved; never trust client-supplied roles/identities.
        "auth_context": extract_auth_context(event),
    }


def build_response(
    status_code: int,
    body: Any,
    headers: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build an API Gateway-compatible JSON response."""
    response_headers = dict(DEFAULT_JSON_HEADERS)
    if headers:
        response_headers.update(headers)

    return {
        "statusCode": int(status_code),
        "headers": response_headers,
        "body": json.dumps(body),
    }


def error_response(err: Exception) -> dict[str, Any]:
    """Map domain/unexpected errors to API Gateway-compatible JSON responses."""
    if isinstance(err, ValidationError):
        status_code = 400
    elif isinstance(err, NotFoundError):
        status_code = 404
    elif isinstance(err, AccessDeniedError):
        status_code = 403
    elif isinstance(err, InvalidStateError):
        status_code = 409
    else:
        status_code = 500

    message = str(err) if status_code != 500 else "Internal server error"
    return build_response(status_code, {"ok": False, "error": message})
