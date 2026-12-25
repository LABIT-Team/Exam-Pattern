"""Restricted Amazon Bedrock invocation client with telemetry and cost tracking.

Security and cost guardrails:
  - Enforces ONE explicitly configured approved model ID (`BEDROCK_MODEL_ID`).
  - Rejects attempts to invoke any unapproved model ID.
  - Measures input tokens, output tokens, and wall-clock latency (`latency_ms`).
  - Computes estimated cost ONLY when explicit per-1K-token pricing rates are
    supplied (never invents AWS pricing figures).
  - Never logs prompt text, exam paper content, or raw model responses.
"""

from __future__ import annotations

import io
import json
import os
import time
from dataclasses import dataclass
from typing import Any, Mapping, Optional

try:
    from infra.cloudwatch import SecureLogger
except ImportError:  # pragma: no cover - fallback when imported as standalone file
    SecureLogger = None  # type: ignore[assignment]


HARMLESS_SMOKE_TEST_PROMPT = "Reply with the single word OK."


class BedrockInvocationError(RuntimeError):
    """Raised when a Bedrock invocation fails."""


class UnapprovedModelError(PermissionError):
    """Raised when a caller attempts to invoke a model other than the approved one."""


class LiveInvocationUnavailableError(BedrockInvocationError):
    """Raised when boto3 or live AWS credentials/access are unavailable."""


def _parse_optional_float(value: Optional[str]) -> Optional[float]:
    if value is None or not str(value).strip():
        return None
    parsed = float(value)
    if parsed < 0:
        raise ValueError("Pricing rates cannot be negative")
    return parsed


@dataclass(frozen=True)
class BedrockConfig:
    """Configuration for a single approved Amazon Bedrock model."""

    region: str
    approved_model_id: str
    input_cost_per_1k_usd: Optional[float] = None
    output_cost_per_1k_usd: Optional[float] = None

    def __post_init__(self) -> None:
        if not self.region or not self.approved_model_id:
            raise ValueError("region and approved_model_id are required")
        if self.approved_model_id.strip() == "*" or "*" in self.approved_model_id:
            raise ValueError("Wildcards are not permitted in approved_model_id")
        if self.input_cost_per_1k_usd is not None and self.input_cost_per_1k_usd < 0:
            raise ValueError("input_cost_per_1k_usd cannot be negative")
        if self.output_cost_per_1k_usd is not None and self.output_cost_per_1k_usd < 0:
            raise ValueError("output_cost_per_1k_usd cannot be negative")

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None) -> "BedrockConfig":
        source = env if env is not None else os.environ
        region = source.get("BEDROCK_REGION") or source.get("AWS_REGION") or ""
        model_id = source.get("BEDROCK_MODEL_ID", "")
        return cls(
            region=region,
            approved_model_id=model_id,
            input_cost_per_1k_usd=_parse_optional_float(source.get("BEDROCK_INPUT_COST_PER_1K_USD")),
            output_cost_per_1k_usd=_parse_optional_float(source.get("BEDROCK_OUTPUT_COST_PER_1K_USD")),
        )


@dataclass(frozen=True)
class BedrockInvocationResult:
    """Structured telemetry returned for every Bedrock invocation."""

    model_id: str
    text: str
    input_tokens: Optional[int]
    output_tokens: Optional[int]
    latency_ms: float
    estimated_cost_usd: Optional[float]
    pricing_status: str
    stop_reason: Optional[str] = None


def calculate_estimated_cost_usd(
    input_tokens: Optional[int],
    output_tokens: Optional[int],
    *,
    input_cost_per_1k_usd: Optional[float],
    output_cost_per_1k_usd: Optional[float],
) -> tuple[Optional[float], str]:
    """Calculate USD cost strictly from caller-supplied regional pricing rates.

    Never invents or hardcodes pricing figures.
    """
    if input_cost_per_1k_usd is None or output_cost_per_1k_usd is None:
        return None, "rate_not_configured"
    if input_tokens is None or output_tokens is None:
        return None, "token_usage_unavailable"
    cost = (input_tokens / 1000.0) * input_cost_per_1k_usd + (
        output_tokens / 1000.0
    ) * output_cost_per_1k_usd
    return round(cost, 8), "calculated"


def _extract_response_text_and_usage(payload: Mapping[str, Any]) -> tuple[str, Optional[int], Optional[int], Optional[str]]:
    """Parse common Bedrock JSON response shapes (Nova, Claude Messages, Titan)."""
    text = ""
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    stop_reason: Optional[str] = payload.get("stop_reason") or payload.get("stopReason")

    # Anthropic Claude Messages API shape
    content = payload.get("content")
    if isinstance(content, list) and content:
        parts = [item.get("text", "") for item in content if isinstance(item, Mapping) and "text" in item]
        text = "".join(parts)
    # Amazon Nova Converse-style / InvokeModel shape
    elif isinstance(payload.get("output"), Mapping):
        message = payload["output"].get("message")
        if isinstance(message, Mapping) and isinstance(message.get("content"), list):
            parts = [item.get("text", "") for item in message["content"] if isinstance(item, Mapping) and "text" in item]
            text = "".join(parts)
    # Amazon Titan Text shape
    elif isinstance(payload.get("results"), list) and payload["results"]:
        first = payload["results"][0]
        if isinstance(first, Mapping):
            text = str(first.get("outputText", ""))
            if isinstance(first.get("tokenCount"), int):
                output_tokens = first["tokenCount"]

    usage = payload.get("usage")
    if isinstance(usage, Mapping):
        if isinstance(usage.get("input_tokens"), int):
            input_tokens = usage["input_tokens"]
        elif isinstance(usage.get("inputTokens"), int):
            input_tokens = usage["inputTokens"]
        if isinstance(usage.get("output_tokens"), int):
            output_tokens = usage["output_tokens"]
        elif isinstance(usage.get("outputTokens"), int):
            output_tokens = usage["outputTokens"]

    if input_tokens is None and isinstance(payload.get("inputTextTokenCount"), int):
        input_tokens = payload["inputTextTokenCount"]

    return text, input_tokens, output_tokens, stop_reason


def _create_default_runtime_client(region: str) -> Any:
    try:
        import boto3
    except ImportError as exc:
        raise LiveInvocationUnavailableError(
            "boto3 is not installed; live Bedrock invocation is pending environment setup."
        ) from exc
    return boto3.client("bedrock-runtime", region_name=region)


class RestrictedBedrockClient:
    """Invokes only a single approved Bedrock model and records safe telemetry."""

    def __init__(
        self,
        config: BedrockConfig,
        *,
        runtime_client: Optional[Any] = None,
        logger: Optional[Any] = None,
    ) -> None:
        self.config = config
        self._runtime_client = runtime_client
        self._logger = logger

    def _get_client(self) -> Any:
        if self._runtime_client is None:
            self._runtime_client = _create_default_runtime_client(self.config.region)
        return self._runtime_client

    def invoke(
        self,
        request_body: Mapping[str, Any],
        *,
        model_id: Optional[str] = None,
        request_id: Optional[str] = None,
    ) -> BedrockInvocationResult:
        """Invoke the approved model. Rejects any other model ID."""
        target_model = model_id if model_id is not None else self.config.approved_model_id
        if target_model != self.config.approved_model_id:
            if self._logger is not None:
                self._logger.log_ai_error(
                    model_id=target_model,
                    error_type="UnapprovedModelError",
                    latency_ms=0.0,
                    request_id=request_id,
                    error_message="Attempted invocation of unapproved Bedrock model",
                )
            raise UnapprovedModelError(
                f"Model '{target_model}' is not approved; only '{self.config.approved_model_id}' is permitted."
            )

        start = time.perf_counter()
        try:
            client = self._get_client()
            response = client.invoke_model(
                modelId=target_model,
                contentType="application/json",
                accept="application/json",
                body=json.dumps(request_body),
            )
            raw_body = response["body"]
            body_bytes = raw_body.read() if isinstance(raw_body, (io.IOBase,)) or hasattr(raw_body, "read") else raw_body
            if isinstance(body_bytes, bytes):
                decoded = json.loads(body_bytes.decode("utf-8"))
            elif isinstance(body_bytes, str):
                decoded = json.loads(body_bytes)
            else:
                raise BedrockInvocationError("Unexpected response body type from Bedrock")
        except LiveInvocationUnavailableError:
            latency_ms = (time.perf_counter() - start) * 1000.0
            if self._logger is not None:
                self._logger.log_ai_error(
                    model_id=target_model,
                    error_type="LiveInvocationUnavailableError",
                    latency_ms=latency_ms,
                    request_id=request_id,
                    error_message="Live Bedrock client unavailable",
                )
            raise
        except Exception as exc:
            latency_ms = (time.perf_counter() - start) * 1000.0
            if self._logger is not None:
                self._logger.log_ai_error(
                    model_id=target_model,
                    error_type=type(exc).__name__,
                    latency_ms=latency_ms,
                    request_id=request_id,
                    error_message=str(exc),
                )
            raise BedrockInvocationError(f"Bedrock invocation failed ({type(exc).__name__})") from exc

        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        text, input_tokens, output_tokens, stop_reason = _extract_response_text_and_usage(decoded)
        estimated_cost, pricing_status = calculate_estimated_cost_usd(
            input_tokens,
            output_tokens,
            input_cost_per_1k_usd=self.config.input_cost_per_1k_usd,
            output_cost_per_1k_usd=self.config.output_cost_per_1k_usd,
        )

        if self._logger is not None:
            self._logger.log_ai_invocation(
                model_id=target_model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                latency_ms=latency_ms,
                estimated_cost_usd=estimated_cost,
                request_id=request_id,
            )

        return BedrockInvocationResult(
            model_id=target_model,
            text=text,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
            estimated_cost_usd=estimated_cost,
            pricing_status=pricing_status,
            stop_reason=stop_reason,
        )


def run_harmless_smoke_test(
    client: RestrictedBedrockClient,
    *,
    request_body: Optional[Mapping[str, Any]] = None,
    request_id: str = "smoke-test-001",
) -> BedrockInvocationResult:
    """Execute one minimal, non-exam smoke test against the approved model.

    Callers supply `request_body` matching the team-approved model family schema
    (default uses a minimal messages payload).
    """
    body = request_body or {
        "messages": [{"role": "user", "content": [{"text": HARMLESS_SMOKE_TEST_PROMPT}]}],
        "inferenceConfig": {"maxTokens": 16, "temperature": 0},
    }
    return client.invoke(body, request_id=request_id)
