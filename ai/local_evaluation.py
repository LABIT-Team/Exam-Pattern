"""Bounded local Ollama inference for the synthetic ExamPattern benchmark.

This optional research runner uses only a loopback endpoint and does not create
AWS clients, modify deployed code, or fall back to cloud inference.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from time import perf_counter
from urllib.request import Request, ProxyHandler, HTTPRedirectHandler, build_opener

from ai.bedrock_client import GenerationResult
from ai.classifier import validate_model_output, OutputValidationError
from ai.demo_inference import PROMPT, SYSTEM_PROMPT
from ai.evaluation import evaluate_live
from ai.robustness_eval import create_plan, execute, fingerprint, load_inputs

MODELS = ("qwen2.5:1.5b", "qwen2.5:3b")
HOST = "http://127.0.0.1:11434"
CONTEXT = 4096
MAX_CALLS = 24
MAX_OUTPUT = 64


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("Local inference does not follow HTTP redirects.")


class OllamaClient:
    """Adapt a locally installed model to the existing generation interface."""
    def __init__(self, model_id, max_calls, *, transport=None):
        if model_id not in MODELS:
            raise ValueError("Select one of the supported local Qwen model tags.")
        if type(max_calls) is not int or not 1 <= max_calls <= MAX_CALLS:
            raise ValueError("Local generation budget must be 1–24 calls.")
        self.model_id = model_id
        self.max_calls = max_calls
        self.attempts = 0
        self.returned = 0
        self.region = None
        self._opener = build_opener(ProxyHandler({}), NoRedirect())
        self._transport = transport or self._request
        self.digest = None
        self.server_version = None

    def _request(self, path, payload=None):
        if path not in ("/api/tags", "/api/version", "/api/chat"):
            raise ValueError("Unexpected local API route.")
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        req = Request(HOST + path, data=body, headers={"Content-Type": "application/json"},
                      method="GET" if body is None else "POST")
        with self._opener.open(req, timeout=180) as response:
            raw = response.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError("Local API response exceeds size limit.")
        result = json.loads(raw.decode("utf-8"))
        if not isinstance(result, dict) or result.get("error"):
            raise ValueError("Local endpoint returned an error or invalid response.")
        return result

    def preflight(self):
        data = self._transport("/api/tags")
        matches = [m for m in data.get("models", []) if m.get("name") == self.model_id]
        if len(matches) != 1:
            raise ValueError("Requested local model is not installed. Pull it before running.")
        entry = matches[0]
        if entry.get("remote_model") or entry.get("remote_host"):
            raise ValueError("A remote model is not permitted.")
        digest = entry.get("digest")
        if not isinstance(digest, str) or not re.fullmatch(r"(?:sha256:)?[0-9a-f]{64}", digest):
            raise ValueError("Cannot establish local model digest.")
        version = self._transport("/api/version").get("version")
        if not isinstance(version, str) or not version:
            raise ValueError("Cannot establish local server version.")
        if self.digest and (self.digest != digest or self.server_version != version):
            raise ValueError("Model digest or local runtime version changed during the run.")
        self.digest, self.server_version = digest, version

    def generate(self, prompt, *, system_prompt=None, max_tokens=64):
        if not self.digest:
            raise ValueError("Run local-model preflight before generating.")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("Empty model prompt.")
        if type(max_tokens) is not int or not 1 <= max_tokens <= MAX_OUTPUT:
            raise ValueError("Output budget exceeds 64 tokens.")
        if self.attempts >= self.max_calls:
            raise RuntimeError("Local generation budget exhausted.")
        messages = ([{"role": "system", "content": system_prompt}] if system_prompt else [])
        messages.append({"role": "user", "content": prompt})
        request = {"model": self.model_id, "messages": messages, "stream": False,
                   "options": {"temperature": 0, "num_predict": max_tokens, "num_ctx": CONTEXT}}
        self.attempts += 1
        started = perf_counter()
        response = self._transport("/api/chat", request)
        elapsed = round((perf_counter() - started) * 1000)
        text = response.get("message", {}).get("content")
        if (response.get("model") != self.model_id or response.get("done") is not True
                or not isinstance(text, str) or not text.strip()):
            raise ValueError("Incomplete, empty or mismatched local model response.")
        reason = response.get("done_reason")
        stop = {"stop": "end_turn", "length": "max_tokens"}.get(reason, reason)
        def tokens(key):
            value = response.get(key)
            return value if type(value) is int and value >= 0 else None
        self.returned += 1
        return GenerationResult(text, self.model_id, False, tokens("prompt_eval_count"),
                                tokens("eval_count"), elapsed, stop)


def localize(value):
    """Do not export shared-runner 'live' counters as AWS evidence."""
    if isinstance(value, dict):
        renamed = {"live_invocation_count": "local_model_invocation_count",
                   "attempted_model_calls": "attempted_local_model_calls",
                   "max_live_calls_per_run": "max_local_calls_per_run",
                   "estimated_model_cost_usd": "estimated_remote_model_cost_usd"}
        result = {renamed.get(k, k): localize(v) for k, v in value.items()}
        if result.get("inference_mode") == "live":
            result["inference_mode"] = "local"
        return result
    if isinstance(value, (list, tuple)):
        return [localize(v) for v in value]
    return value


def run_smoke(client):
    r = client.generate(PROMPT, system_prompt=SYSTEM_PROMPT, max_tokens=64)
    valid = False
    observed = None
    try:
        observed = validate_model_output(r.text, {"T01", "T02"})
        valid = r.stop_reason in ("end_turn", "stop_sequence")
    except OutputValidationError:
        pass
    return {"evaluation_type": "local_model_smoke", "execution_status": "completed",
            "inference_mode": "local", "text": r.text, "expected_topic_id": "T02",
            "observed_topic_id": observed if valid else None, "valid_structured_output": valid,
            "classification_correct": valid and observed == "T02",
            "input_tokens": r.input_tokens, "output_tokens": r.output_tokens,
            "latency_ms": r.latency_ms, "stop_reason": r.stop_reason}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--experiment", choices=("smoke", "classification", "security", "stability"), required=True)
    p.add_argument("--model", choices=MODELS, required=True)
    p.add_argument("--max-calls", type=int, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--fixtures", type=Path, default=Path(__file__).resolve().parent / "fixtures")
    p.add_argument("--start-case", type=int)
    p.add_argument("--max-cases", type=int)
    p.add_argument("--case-ids", nargs="+")
    p.add_argument("--repeats", type=int)
    args = p.parse_args(argv)
    if not 1 <= args.max_calls <= MAX_CALLS:
        p.error("Choose a generation budget between 1 and 24.")
    if args.output.exists():
        p.error("Choose a new output path to preserve previous evidence.")
    if args.experiment == "smoke":
        if args.max_calls != 1 or any(v is not None for v in (
                args.start_case, args.max_cases, args.case_ids, args.repeats)):
            p.error("Smoke test requires exactly one call and no case selection.")
    elif args.experiment == "classification":
        if (args.start_case is None or args.max_cases is None or args.case_ids or args.repeats
                or not 1 <= args.max_cases <= 4 or not 1 <= args.start_case <= 30
                or args.max_calls < 6 * args.max_cases):
            p.error("Classification requires start-case 1–30, max-cases 1–4, and six calls per case.")
    elif not args.case_ids or args.start_case is not None or args.max_cases is not None:
        p.error("Robustness runs require explicit case IDs; no start/max-cases.")
    try:
        inputs = load_inputs(args.fixtures) if args.experiment != "smoke" else None
        plan = None
        if args.experiment in ("security", "stability"):
            plan = create_plan(inputs, args.experiment, args.case_ids, args.repeats)
            if args.max_calls < plan["worst_case_model_calls"]:
                raise ValueError("Reserve the entire worst-case request budget.")
        client = OllamaClient(args.model, args.max_calls)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        meta = {"provider": "ollama_local", "model_id": args.model, "synthetic_input": True,
                "aws_bedrock_invocation_count": 0, "aws_requests": 0,
                "request_budget": args.max_calls, "temperature": 0, "context_tokens": CONTEXT,
                "output_token_limit_per_request": MAX_OUTPUT}
        if inputs:
            meta["fixture_fingerprints"] = {k+".json": fingerprint(v) for k,v in inputs.items()}
            meta["fingerprint_format"] = "canonical_json_sha256"
        with args.output.open("x", encoding="utf-8") as f:
            json.dump({**meta, "execution_status": "started",
                       "attempted_local_model_calls": None, "local_model_invocation_count": None}, f)
    except (OSError, ValueError) as exc:
        p.exit(2, f"Local experiment not started: {exc}\n")
    try:
        client.preflight()
        if args.experiment == "smoke":
            result = run_smoke(client)
        elif args.experiment == "classification":
            report = evaluate_live(inputs["ground_truth"], inputs["syllabus"], inputs["prompt_dev_examples"],
                                   inputs["veritas_aliases"], client, start_case=args.start_case,
                                   max_cases=args.max_cases, max_calls=args.max_calls)
            result = {**localize(report), "evaluation_type":"local_model_classification",
                      "execution_status":"completed"}
        else:
            result = {**localize(execute(inputs, plan, client, args.max_calls)),
                      "evaluation_type":"local_model_robustness"}
        client.preflight()
    except Exception as exc:
        result = {"evaluation_type": "local_model_" + args.experiment, "execution_status": "aborted",
                  "error_code": type(exc).__name__, "error": str(exc),
                  "note": "No aggregate comparison from an incomplete run. No retry or provider fallback."}
    report = {**result, **meta, "model_digest": client.digest, "ollama_version": client.server_version,
              "attempted_local_model_calls": client.attempts, "local_model_invocation_count": client.returned,
              "scope": "Real local-model inference only if a local model returned a response; not Bedrock evaluation.",
              "interpretation": "Synthetic provisional labels. No inference about AWS Nova Micro accuracy or latency."}
    with args.output.open("w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=True)
        f.write("\n")
    print(json.dumps({k:v for k,v in report.items() if k not in ("runs","observations","tasks")}, indent=2))
    return 1 if report["execution_status"] != "completed" else (2 if args.experiment == "smoke" and not report["classification_correct"] else 0)


if __name__ == "__main__":
    raise SystemExit(main())
