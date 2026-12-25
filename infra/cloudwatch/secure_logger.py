"""Structured JSON logging with automatic redaction for CloudWatch."""

from __future__ import annotations

import json
import logging
import os
import re
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator, Mapping, Optional

REDACTED = "[REDACTED]"

# Normalized (lowercased, underscores and hyphens removed) keys that must never be logged.
SENSITIVE_KEYS: frozenset[str] = frozenset(
    {
        "password",
        "passwd",
        "pwd",
        "secret",
        "clientsecret",
        "secretkey",
        "accesskey",
        "accesskeyid",
        "awsaccesskeyid",
        "awssecretaccesskey",
        "sessiontoken",
        "securitytoken",
        "awssessiontoken",
        "authorization",
        "authheader",
        "token",
        "accesstoken",
        "idtoken",
        "refreshtoken",
        "jwt",
        "bearer",
        "apikey",
        "privatekey",
        "cookie",
        "setcookie",
        "credential",
        "credentials",
        # Exam content and AI payloads
        "papertext",
        "papercontent",
        "examtext",
        "examcontent",
        "questiontext",
        "questionbody",
        "prompt",
        "prompttext",
        "rawtext",
        "extractedtext",
        "completion",
        "responsebody",
        "modeloutput",
        "messages",
        "body",
        # Personal user information
        "email",
        "useremail",
        "phone",
        "phonenumber",
        "ssn",
        "studentname",
        "fullname",
        "address",
    }
)

_JWT_PATTERN = re.compile(r"\beyJ[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}\b")
_BEARER_PATTERN = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-+/=]+")
_AWS_KEY_PATTERN = re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")
_EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_SECRET_KV_PATTERN = re.compile(
    r"(?i)\b(password|passwd|secret|aws_secret_access_key|api_key|token)\s*[:=]\s*([^\s,;]+)"
)


def _normalize_key(key: str) -> str:
    return key.lower().replace("_", "").replace("-", "")


def sanitize_string(value: str) -> str:
    """Scrub secret patterns, JWTs, AWS keys, and emails from arbitrary strings."""
    cleaned = _BEARER_PATTERN.sub("Bearer [REDACTED]", value)
    cleaned = _JWT_PATTERN.sub("[REDACTED_JWT]", cleaned)
    cleaned = _AWS_KEY_PATTERN.sub("[REDACTED_AWS_KEY]", cleaned)
    cleaned = _EMAIL_PATTERN.sub("[REDACTED_EMAIL]", cleaned)
    cleaned = _SECRET_KV_PATTERN.sub(lambda m: f"{m.group(1)}=[REDACTED]", cleaned)
    return cleaned


def sanitize_value(value: Any, *, key: Optional[str] = None) -> Any:
    """Recursively redact sensitive keys and string patterns."""
    if key is not None and _normalize_key(key) in SENSITIVE_KEYS:
        return REDACTED
    if isinstance(value, Mapping):
        return {str(k): sanitize_value(v, key=str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [sanitize_value(item) for item in value]
    if isinstance(value, str):
        return sanitize_string(value)
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return sanitize_string(str(value))


def sanitize_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Return a JSON-safe copy of `payload` with secrets and exam data removed."""
    return {str(k): sanitize_value(v, key=str(k)) for k, v in payload.items()}


class JsonLogFormatter(logging.Formatter):
    """Formats log records as single-line JSON compatible with CloudWatch Logs."""

    def __init__(self, *, service: str, environment: str) -> None:
        super().__init__()
        self.service = service
        self.environment = environment

    def format(self, record: logging.LogRecord) -> str:
        base: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "service": self.service,
            "environment": self.environment,
            "logger": record.name,
            "message": sanitize_string(record.getMessage()),
        }
        event_fields = getattr(record, "structured_fields", None)
        if isinstance(event_fields, Mapping):
            base.update(sanitize_payload(event_fields))
        return json.dumps(base, default=str, ensure_ascii=True)


class SecureLogger:
    """Structured CloudWatch-ready logger enforcing secret and PII redaction."""

    def __init__(
        self,
        name: str = "exam-pattern",
        *,
        service: str = "exam-pattern",
        environment: Optional[str] = None,
        level: Optional[str] = None,
        stream_handler: Optional[logging.Handler] = None,
    ) -> None:
        self.service = service
        self.environment = environment or os.environ.get("ENVIRONMENT", "dev")
        log_level_name = (level or os.environ.get("LOG_LEVEL", "INFO")).upper()
        self._logger = logging.getLogger(name)
        self._logger.setLevel(getattr(logging, log_level_name, logging.INFO))
        self._logger.propagate = False

        if stream_handler is not None:
            handler = stream_handler
            handler.setFormatter(JsonLogFormatter(service=self.service, environment=self.environment))
            self._logger.handlers = [handler]
        elif not self._logger.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(JsonLogFormatter(service=self.service, environment=self.environment))
            self._logger.addHandler(handler)

    def _emit(self, level: int, message: str, event: str, **fields: Any) -> dict[str, Any]:
        structured = {"event": event, **sanitize_payload(fields)}
        self._logger.log(level, message, extra={"structured_fields": structured})
        return structured

    def info(self, event: str, message: str = "", **fields: Any) -> dict[str, Any]:
        return self._emit(logging.INFO, message or event, event, **fields)

    def warning(self, event: str, message: str = "", **fields: Any) -> dict[str, Any]:
        return self._emit(logging.WARNING, message or event, event, **fields)

    def error(self, event: str, message: str = "", **fields: Any) -> dict[str, Any]:
        return self._emit(logging.ERROR, message or event, event, **fields)

    def log_auth_failure(
        self,
        error_code: str,
        reason: str,
        *,
        request_id: Optional[str] = None,
        **extra: Any,
    ) -> dict[str, Any]:
        """Emit an `auth_failure` event matching CloudWatch metric filter patterns."""
        fields: dict[str, Any] = {
            "error_code": error_code,
            "reason": reason,
        }
        if request_id:
            fields["request_id"] = request_id
        fields.update(extra)
        return self.warning("auth_failure", "Authentication failure", **fields)

    def log_ai_invocation(
        self,
        *,
        model_id: str,
        input_tokens: Optional[int],
        output_tokens: Optional[int],
        latency_ms: float,
        estimated_cost_usd: Optional[float] = None,
        request_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """Emit an `ai_invocation` metric event without logging prompt/response text."""
        fields: dict[str, Any] = {
            "model_id": model_id,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "latency_ms": round(latency_ms, 2),
        }
        if estimated_cost_usd is not None:
            fields["estimated_cost_usd"] = round(estimated_cost_usd, 8)
        if request_id:
            fields["request_id"] = request_id
        return self.info("ai_invocation", "Bedrock invocation completed", **fields)

    def log_ai_error(
        self,
        *,
        model_id: str,
        error_type: str,
        latency_ms: float,
        request_id: Optional[str] = None,
        error_message: str = "",
    ) -> dict[str, Any]:
        """Emit an `ai_invocation_error` event matching CloudWatch metric filter patterns."""
        fields: dict[str, Any] = {
            "model_id": model_id,
            "error_type": error_type,
            "latency_ms": round(latency_ms, 2),
        }
        if request_id:
            fields["request_id"] = request_id
        if error_message:
            fields["error_detail"] = sanitize_string(error_message)
        return self.error("ai_invocation_error", "Bedrock invocation failed", **fields)

    @contextmanager
    def measure_response_time(
        self,
        operation: str,
        *,
        request_id: Optional[str] = None,
    ) -> Iterator[dict[str, float]]:
        """Measure elapsed wall-clock latency in milliseconds and log completion."""
        timing: dict[str, float] = {"latency_ms": 0.0}
        start = time.perf_counter()
        status = "ok"
        try:
            yield timing
        except Exception:
            status = "error"
            raise
        finally:
            timing["latency_ms"] = round((time.perf_counter() - start) * 1000.0, 2)
            fields: dict[str, Any] = {
                "operation": operation,
                "latency_ms": timing["latency_ms"],
                "status": status,
            }
            if request_id:
                fields["request_id"] = request_id
            self.info("response_time", f"Completed {operation}", **fields)
