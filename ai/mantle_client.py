"""Bounded Amazon Bedrock Mantle Chat Completions adapter for GPT-OSS-20B.

The classifier's strict JSON, topic-ID and draft-status validators remain
authoritative. No model switching, automatic retries or mock fallback.
"""
from __future__ import annotations

import json
import re
from time import perf_counter

from ai.bedrock_client import GenerationResult

MODEL_ID = "openai.gpt-oss-20b"
AVAILABILITY_MODEL_ID = "openai.gpt-oss-20b-1:0"
REGION = "us-east-1"
MAX_CALLS = 24
MAX_OUTPUT_TOKENS = 128
MAX_EXPLICIT_OUTPUT_TOKENS = 512
MAX_PROMPT_CHARS = 16000
_RESPONSE_LIMIT = 256_000


class MantleInferenceError(RuntimeError):
    """Provider failure with a safe diagnostic, without raw response contents."""


def _unwrap_json_fence(text):
    # Only unwrap a single surrounding JSON fence; arbitrary prose, multiple
    # objects, extra fields and duplicate keys still fail downstream validation.
    match = re.fullmatch(r"\s*```json[ \t]*\r?\n(.*?)\r?\n```[ \t]*\s*", text,
                         flags=re.IGNORECASE | re.DOTALL)
    if match and "```" not in match.group(1):
        return match.group(1).strip()
    return text


class MantleClient:
    def __init__(self, *, profile=None, max_calls=1, transport=None, max_output_tokens=MAX_OUTPUT_TOKENS):
        if type(max_calls) is not int or not 1 <= max_calls <= MAX_CALLS:
            raise ValueError("Mantle call budget must be one to 24.")
        if type(max_output_tokens) is not int or not 1 <= max_output_tokens <= MAX_EXPLICIT_OUTPUT_TOKENS:
            raise ValueError("Explicit Mantle output ceiling must be one to 512 tokens.")
        self.max_output_tokens = max_output_tokens
        self.profile = profile
        self.region = REGION
        self.model_id = MODEL_ID
        self.max_calls = max_calls
        self.attempts = 0
        self.returned = 0
        self.last_diagnostics = None
        self._transport = transport or self._send
        self._session = None
        self._http = None

    def _send(self, payload):
        # Lazy imports let offline tests use only injected transports.
        import boto3
        from botocore.auth import SigV4Auth
        from botocore.awsrequest import AWSRequest
        from botocore.httpsession import URLLib3Session

        if self._session is None:
            kwargs = {"profile_name": self.profile} if self.profile else {}
            self._session = boto3.Session(region_name=self.region, **kwargs)
            self._http = URLLib3Session(timeout=(5, 30))
        credentials = self._session.get_credentials()
        if credentials is None:
            raise MantleInferenceError("AWS credentials unavailable.")
        request = AWSRequest(
            method="POST",
            url=f"https://bedrock-mantle.{self.region}.api.aws/v1/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        SigV4Auth(credentials.get_frozen_credentials(), "bedrock-mantle",
                  self.region).add_auth(request)
        response = self._http.send(request.prepare())
        return response.status_code, response.content

    def generate(self, prompt, *, system_prompt=None, max_tokens=64):
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("Prompt must be nonempty text.")
        if system_prompt is not None and not isinstance(system_prompt, str):
            raise ValueError("System prompt must be text.")
        if len(prompt) + len(system_prompt or "") > MAX_PROMPT_CHARS:
            raise ValueError("Prompt exceeds the configured size limit.")
        if type(max_tokens) is not int or not 1 <= max_tokens <= self.max_output_tokens:
            raise ValueError(f"Maximum output must be one to {self.max_output_tokens} tokens.")
        if self.attempts >= self.max_calls:
            raise MantleInferenceError("Mantle request budget exhausted.")
        messages = []
        if system_prompt is not None:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        payload = {
            "model": self.model_id,
            "messages": messages,
            "reasoning_effort": "low",
            "max_completion_tokens": max_tokens,
            "temperature": 0,
            "stream": False,
        }
        self.attempts += 1
        self.last_diagnostics = {
            "api": "chat_completions", "requested_max_output_tokens": max_tokens,
        }
        started = perf_counter()
        status, raw = self._transport(payload)
        elapsed = round((perf_counter() - started) * 1000)
        self.last_diagnostics["http_status"] = status
        if status != 200:
            raise MantleInferenceError(f"Mantle HTTP status {status}.")
        if not isinstance(raw, bytes) or len(raw) > _RESPONSE_LIMIT:
            raise MantleInferenceError("Invalid response size.")
        try:
            response = json.loads(raw)
        except (UnicodeError, ValueError, RecursionError) as exc:
            raise MantleInferenceError("Malformed provider response.") from exc
        if (not isinstance(response, dict) or response.get("model") != self.model_id
                or response.get("error") is not None):
            raise MantleInferenceError("Unexpected provider response or model.")
        usage = response.get("usage")
        if not isinstance(usage, dict) or any(
            type(usage.get(k)) is not int or usage[k] < 0
            for k in ("prompt_tokens", "completion_tokens")
        ):
            raise MantleInferenceError("Invalid provider token accounting.")
        if usage["completion_tokens"] > max_tokens:
            raise MantleInferenceError("Provider exceeded requested output budget.")

        choices = response.get("choices")
        if not isinstance(choices, list) or any(not isinstance(c, dict) for c in choices):
            raise MantleInferenceError("Malformed provider choices.")
        details = usage.get("completion_tokens_details")
        reasoning_tokens = details.get("reasoning_tokens") if isinstance(details, dict) else None
        self.last_diagnostics.update({
            "input_tokens": usage["prompt_tokens"],
            "output_tokens": usage["completion_tokens"],
            "reasoning_tokens": reasoning_tokens if type(reasoning_tokens) is int and 0 <= reasoning_tokens <= usage["completion_tokens"] else None,
            "choice_count": len(choices),
            "final_text_present": False,
        })

        def completed(text, stop_reason):
            self.returned += 1
            return GenerationResult(text, self.model_id, False,
                                    usage["prompt_tokens"], usage["completion_tokens"],
                                    elapsed, stop_reason)

        if len(choices) != 1:
            return completed("", "no_assistant_message" if not choices else "multiple_choices")
        choice = choices[0]
        finish = choice.get("finish_reason")
        self.last_diagnostics["finish_reason"] = (
            finish if finish in ("stop", "length", "content_filter", "tool_calls", "function_call")
            else "unknown"
        )
        if finish != "stop":
            return completed("", "max_tokens" if finish == "length" else "unsupported_finish")
        message = choice.get("message")
        if not isinstance(message, dict) or message.get("role") != "assistant":
            return completed("", "no_assistant_message")
        # Never execute tool calls, return reasoning content or accept a refusal.
        if message.get("tool_calls") or message.get("function_call") or message.get("refusal"):
            return completed("", "unsupported_message")
        text = message.get("content")
        if not isinstance(text, str) or not text.strip():
            return completed("", "no_assistant_message")
        self.last_diagnostics["final_text_present"] = True
        return completed(_unwrap_json_fence(text), "end_turn")
