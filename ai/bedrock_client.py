"""Amazon Bedrock text generation adapter."""

from dataclasses import dataclass
import os
from time import perf_counter
from typing import Any


@dataclass(frozen=True)
class GenerationResult:
    text: str
    model_id: str
    is_mock: bool
    input_tokens: int | None = None
    output_tokens: int | None = None
    latency_ms: int | None = None
    stop_reason: str | None = None


class BedrockClient:
    """Generate text through a configured Bedrock model or inference profile."""

    def __init__(
        self,
        model_id: str | None = None,
        region: str | None = None,
        profile: str | None = None,
        runtime: Any = None,
    ):
        self.model_id = model_id or os.getenv(
            "BEDROCK_MODEL_ID", "eu.amazon.nova-micro-v1:0"
        )
        self.region = region or os.getenv("AWS_REGION") or os.getenv(
            "AWS_DEFAULT_REGION"
        )
        self.profile = profile or os.getenv("AWS_PROFILE")
        self._runtime = runtime

    def _get_runtime(self):
        if self._runtime is None:
            import boto3
            from botocore.config import Config

            kwargs = {"profile_name": self.profile} if self.profile else {}
            session = boto3.Session(**kwargs)
            self._runtime = session.client(
                "bedrock-runtime",
                region_name=self.region,
                config=Config(
                    connect_timeout=5,
                    read_timeout=30,
                    retries={"mode": "standard", "total_max_attempts": 1},
                ),
            )
        return self._runtime

    def generate(
        self, prompt: str, *, system_prompt: str | None = None, max_tokens: int = 64
    ) -> GenerationResult:
        if not prompt.strip():
            raise ValueError("Prompt must not be empty.")
        if not 1 <= max_tokens <= 512:
            raise ValueError("max_tokens must be between 1 and 512.")
        request = {
            "modelId": self.model_id,
            "messages": [{"role": "user", "content": [{"text": prompt}]}],
            "inferenceConfig": {"maxTokens": max_tokens, "temperature": 0},
        }
        if system_prompt:
            request["system"] = [{"text": system_prompt}]

        runtime = self._get_runtime()
        started = perf_counter()
        response = runtime.converse(**request)
        elapsed_ms = round((perf_counter() - started) * 1000)
        blocks = response.get("output", {}).get("message", {}).get("content", [])
        text = "".join(block["text"] for block in blocks if "text" in block)
        if not text.strip():
            raise ValueError("Bedrock returned no text content.")
        usage = response.get("usage", {})
        return GenerationResult(
            text=text,
            model_id=self.model_id,
            is_mock=False,
            input_tokens=usage.get("inputTokens"),
            output_tokens=usage.get("outputTokens"),
            latency_ms=response.get("metrics", {}).get("latencyMs", elapsed_ms),
            stop_reason=response.get("stopReason"),
        )
