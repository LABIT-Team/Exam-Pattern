"""API Gateway Lambda router for ExamPattern AI (Member 2).

Routes (all fail closed without a trusted auth context from
`common.lambda_api.extract_auth_context`):

- GET  /health
- GET  /courses
- GET  /courses/{course_id}
- POST /papers
- GET  /papers/{paper_id}/status
- POST /papers/{paper_id}/extraction          (extraction_result.v1 ingestion)
- GET  /papers/{paper_id}/questions           (instructor review)
- POST /papers/{paper_id}/publish             (explicit instructor approval)
- PATCH /questions/{question_id}              (instructor correction)
- GET  /courses/{course_id}/published-questions  (student analytics)

The trusted identity contract (Cognito/API Gateway authorizer claim names) is
unresolved by Member 1. Only `auth_context` returned by the adapter is trusted;
client-supplied identity/role fields in headers, query or body are ignored.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from common.errors import AccessDeniedError, ValidationError
from common.lambda_api import (
    build_response,
    error_response,
    parse_api_gateway_http_event,
)
from handlers.courses import handle_courses
from services import extraction_ingestion_service, workflow_service


def _require_trusted_auth(request: dict[str, Any]) -> dict[str, Any]:
    auth_context = request.get("auth_context")
    if not isinstance(auth_context, dict):
        raise AccessDeniedError("Authentication/authorization contract is unresolved; trusted identity is required")
    return auth_context


def _trusted_actor(auth_context: dict[str, Any]) -> dict[str, Any]:
    # Read identity only from the trusted auth context, never from client input.
    # Exact claim naming awaits Member 1 confirmation; support common trusted keys
    # without inventing identities when absent.
    for key in ("user_id", "sub", "subject"):
        value = auth_context.get(key)
        if isinstance(value, str) and value.strip():
            return {"user_id": value}
    claims = auth_context.get("claims")
    if isinstance(claims, dict):
        for key in ("sub", "user_id", "username"):
            value = claims.get(key)
            if isinstance(value, str) and value.strip():
                return {"user_id": value}
    raise AccessDeniedError("Trusted identity is missing from authentication context")


def _path_param(path_params: dict[str, Any], *names: str) -> str | None:
    for name in names:
        value = path_params.get(name)
        if value is not None:
            if not isinstance(value, str) or not value.strip():
                raise ValidationError(f"{name} path parameter must be a non-empty string")
            return value
    return None


def _require_body_object(request: dict[str, Any]) -> dict[str, Any]:
    body = request.get("body")
    if not isinstance(body, dict):
        raise ValidationError("Request body must be a JSON object")
    return body


def _resource_tables(tables: dict[str, Any] | None, resource: str):
    if tables is None:
        return None
    return tables.get(resource)


def _extract_path(event: dict[str, Any]) -> str:
    path = event.get("rawPath") or event.get("path") or "/"
    return path.rstrip("/") or "/"


def lambda_handler(event, context=None, *, tables: dict[str, Any] | None = None):
    """Route an API Gateway HTTP event to Member 2 handlers."""
    try:
        request = parse_api_gateway_http_event(event)
        method = request["method"]
        path = _extract_path(event)
        path_params = request["path_params"]

        if method == "OPTIONS":
            return build_response(200, {"ok": True})

        actor = _trusted_actor(_require_trusted_auth(request)) if path != "/health" else None

        if method == "GET" and path == "/health":
            return build_response(200, {
                "ok": True,
                "service": "ExamPattern-Backend-Lambda",
                "status": "healthy",
            })

        course_id = _path_param(path_params, "course_id")
        paper_id = _path_param(path_params, "paper_id")
        question_id = _path_param(path_params, "question_id")
        syllabus_id = _path_param(path_params, "syllabus_id")

        # Allow path-style routing from rawPath even when pathParameters are absent.
        parts = [p for p in path.split("/") if p]
        if course_id is None and len(parts) >= 2 and parts[0] == "courses":
            course_id = parts[1]
        if paper_id is None and len(parts) >= 2 and parts[0] == "papers":
            paper_id = parts[1]
        if question_id is None and len(parts) >= 2 and parts[0] == "questions":
            question_id = parts[1]
        if syllabus_id is None and len(parts) >= 2 and parts[0] == "syllabi":
            syllabus_id = parts[1]

        if method == "GET" and path.startswith("/courses/") and path.endswith("/published-questions"):
            data = workflow_service.list_published_questions_for_course(
                course_id,
                actor,
                papers_table=_resource_tables(tables, "papers"),
                questions_table=_resource_tables(tables, "questions"),
                memberships_table=_resource_tables(tables, "memberships"),
            )
            return build_response(200, {"ok": True, "data": data})

        if method == "GET" and path.startswith("/courses/") and path.endswith("/syllabi"):
            data = workflow_service.list_syllabi_for_course(
                course_id,
                actor,
                courses_table=_resource_tables(tables, "courses"),
                syllabi_table=_resource_tables(tables, "syllabi"),
                memberships_table=_resource_tables(tables, "memberships"),
            )
            return build_response(200, {"ok": True, "data": data})

        if method == "GET" and path in ("/courses", "/courses/{course_id}") or (
            method == "GET" and path.startswith("/courses/") and len(parts) == 2
        ):
            courses_event = dict(event)
            if course_id is not None:
                courses_event["pathParameters"] = {**(path_params or {}), "course_id": course_id}
            return handle_courses(courses_event, context, table=_resource_tables(tables, "courses"))

        if method == "POST" and path == "/papers":
            body = _require_body_object(request)
            data = workflow_service.create_paper_for_course(
                body,
                actor,
                papers_table=_resource_tables(tables, "papers"),
                courses_table=_resource_tables(tables, "courses"),
                memberships_table=_resource_tables(tables, "memberships"),
                processing_jobs_table=_resource_tables(tables, "processing_jobs"),
            )
            return build_response(201, {"ok": True, "data": data})

        if method == "GET" and paper_id is not None and path.endswith("/status"):
            data = workflow_service.get_paper_status(
                paper_id,
                actor,
                papers_table=_resource_tables(tables, "papers"),
                processing_jobs_table=_resource_tables(tables, "processing_jobs"),
                memberships_table=_resource_tables(tables, "memberships"),
            )
            return build_response(200, {"ok": True, "data": data})

        if method == "POST" and paper_id is not None and path.endswith("/extraction"):
            body = _require_body_object(request)
            allow_retry = body.get("allow_retry", False)
            if not isinstance(allow_retry, bool):
                raise ValidationError("allow_retry must be a boolean")
            data = extraction_ingestion_service.record_extraction_result(
                body.get("job_id"),
                paper_id,
                body.get("extraction_result"),
                job_table=_resource_tables(tables, "processing_jobs"),
                papers_table=_resource_tables(tables, "papers"),
                courses_table=_resource_tables(tables, "courses"),
                memberships_table=_resource_tables(tables, "memberships"),
                actor=actor,
                allow_retry=allow_retry,
                source_size_bytes=body.get("source_size_bytes"),
            )
            return build_response(200, {"ok": True, "data": data})

        if method == "POST" and paper_id is not None and path.endswith("/upload-url"):
            body = request.get("body") or {}
            if not isinstance(body, dict):
                raise ValidationError("Request body must be a JSON object")
            data = workflow_service.create_paper_upload_url(
                paper_id,
                body,
                actor,
                papers_table=_resource_tables(tables, "papers"),
                memberships_table=_resource_tables(tables, "memberships"),
            )
            return build_response(200, {"ok": True, "data": data})

        if method == "POST" and paper_id is not None and path.endswith("/questions"):
            body = request.get("body")
            data = workflow_service.create_questions_for_paper(
                paper_id,
                body,
                actor,
                papers_table=_resource_tables(tables, "papers"),
                questions_table=_resource_tables(tables, "questions"),
                memberships_table=_resource_tables(tables, "memberships"),
                topics_table=_resource_tables(tables, "syllabus_topics"),
                syllabi_table=_resource_tables(tables, "syllabi"),
            )
            return build_response(201, {"ok": True, "data": data})

        if method == "GET" and paper_id is not None and path.endswith("/questions"):
            data = workflow_service.list_paper_questions(
                paper_id,
                actor,
                papers_table=_resource_tables(tables, "papers"),
                questions_table=_resource_tables(tables, "questions"),
                memberships_table=_resource_tables(tables, "memberships"),
            )
            return build_response(200, {"ok": True, "data": data})

        if method == "POST" and paper_id is not None and path.endswith("/publish"):
            body = request.get("body") or {}
            if not isinstance(body, dict) or body.get("approved") is not True:
                raise ValidationError("Explicit approval is required: body must contain 'approved': true")
            data = workflow_service.approve_paper_publication(
                paper_id,
                actor,
                papers_table=_resource_tables(tables, "papers"),
                questions_table=_resource_tables(tables, "questions"),
                memberships_table=_resource_tables(tables, "memberships"),
                approved_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            )
            return build_response(200, {"ok": True, "data": data})

        if method in ("PATCH", "PUT") and question_id is not None:
            body = _require_body_object(request)
            data = workflow_service.correct_question(
                question_id,
                body,
                actor,
                papers_table=_resource_tables(tables, "papers"),
                questions_table=_resource_tables(tables, "questions"),
                memberships_table=_resource_tables(tables, "memberships"),
                topics_table=_resource_tables(tables, "syllabus_topics"),
                syllabi_table=_resource_tables(tables, "syllabi"),
            )
            return build_response(200, {"ok": True, "data": data})

        if method == "GET" and syllabus_id is not None and path.endswith("/topics"):
            data = workflow_service.list_topics_for_syllabus(
                syllabus_id,
                actor,
                syllabi_table=_resource_tables(tables, "syllabi"),
                topics_table=_resource_tables(tables, "syllabus_topics"),
                memberships_table=_resource_tables(tables, "memberships"),
            )
            return build_response(200, {"ok": True, "data": data})

        raise ValidationError("Unsupported route or method")
    except Exception as exc:
        return error_response(exc)
