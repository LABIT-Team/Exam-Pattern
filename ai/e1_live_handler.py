"""Separate, private E1 pilot candidate. No database write or publication.

Real inputs are disabled by default. A deployment-owned, hash-pinned approved
pilot registry is required; clients cannot supply syllabus, model or settings.
The existing mock handler remains untouched. AWS invocation permissions and
paper authorization are the responsibility of the authorized backend/Role 1.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path

from ai.benchmark_audit import canonical_hash
from ai.classifier import _validate_syllabus
from ai.extraction_adapter import prepare_document
from ai.page_normalization import normalize_pages
from ai.segmentation import segment_exam
from ai.e1_release_handler import FIXTURES, classify_selected_draft
from ai.level1_processing import screen_question
from ai.mantle_client import MantleClient, MantleInferenceError, MODEL_ID, REGION
from ai.veritas_level1 import (EnrichedIndex, METHOD, PROMPT_VERSION, SYSTEM_PROMPT_E1,
                               _classify_with_index, validate_enrichment)

SCHEMA = "e1-pilot-v1"
RELEASE = "e1-live-pilot-candidate-v1"
REGISTRY = Path(__file__).resolve().parent / "pilot_registry.json"
MAX_BYTES = 256_000
MAX_QUESTIONS = 100
OUTPUT_LIMIT = 512


def _error(code, message, **details):
    return {"ok": False, "schema_version": SCHEMA,
            "error": {"code": code, "message": message, **details}}


def _ok(operation, result):
    return {"ok": True, "schema_version": SCHEMA, "operation": operation, "result": result}


def _read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def _text(value, limit=120):
    return isinstance(value, str) and 0 < len(value.strip()) <= limit and len(value) <= limit


def validate_registry(registry):
    """Validate exactly one authorized pilot course. Approval is a deployment decision."""
    if (not isinstance(registry, dict)
            or set(registry) != {"schema_version", "approval_reference", "course_code", "syllabus", "enrichment"}
            or registry.get("schema_version") != "e1-pilot-registry-v1"
            or not _text(registry.get("approval_reference"), 240)
            or not _text(registry.get("course_code"))):
        raise ValueError("Invalid approved pilot registry.")
    syllabus, enrichment = registry["syllabus"], registry["enrichment"]
    _validate_syllabus(syllabus)
    if (syllabus["is_mock"] is not False or syllabus.get("status") != "approved"
            or not _text(syllabus["course_id"]) or not _text(syllabus["version"])
            or not 1 <= len(syllabus["topics"]) <= 100
            or syllabus["course_id"].upper().startswith(("SYNTH", "SYN-"))):
        raise ValueError("Expected a real approved syllabus and bounded topic catalog.")
    for topic in syllabus["topics"]:
        for key, limit in (("topic_id", 120), ("name", 240), ("description", 1800)):
            if not _text(topic[key], limit) or screen_question(topic[key]):
                raise ValueError("Invalid or suspicious syllabus fields.")
    validate_enrichment(syllabus, enrichment, approved_live=True)
    return registry


def load_registry(path, env):
    """Read deployment configuration; pin exact bytes, not caller-supplied metadata."""
    expected = env.get("E1_REGISTRY_SHA256", "")
    if len(expected) != 64 or any(x not in "0123456789abcdef" for x in expected):
        raise ValueError("A lowercase SHA-256 pin is required.")
    raw = Path(path).read_bytes()
    if len(raw) > MAX_BYTES or sha256(raw).hexdigest() != expected:
        raise ValueError("Registry size or hash mismatch.")
    return validate_registry(json.loads(raw.decode("utf-8-sig")))


def _flags(result):
    result.update({"release_version": RELEASE, "publication_allowed": False,
                   "instructor_approval_required_for_all": True})
    # Mark ALL returned real and synthetic candidate records for human review.
    for q in result.get("questions", []):
        q["review_required"] = True
    return result


def _segment(extraction, *, course_code, course_id, is_mock):
    ready = prepare_document(extraction, expected_course_code=course_code,
                             course_id=course_id, is_mock=is_mock)
    if not ready["ready"]:
        return None
    normalized = normalize_pages(ready["document"], expected_course_code=course_code)
    draft = segment_exam(normalized["document"])
    if not 1 <= draft["question_count"] <= MAX_QUESTIONS:
        raise ValueError("Unexpected question count.")
    return draft


def _client():
    return MantleClient(max_calls=1, max_output_tokens=OUTPUT_LIMIT)


def _live_only_client(client):
    """Reject a mock/fallback before returning a classification to the backend."""
    class LiveOnly:
        def generate(self, *args, **kwargs):
            result = client.generate(*args, **kwargs)
            if result.is_mock is not False or result.model_id != MODEL_ID:
                raise MantleInferenceError("Unexpected model or mock provenance.")
            return result
    return LiveOnly()


def _fixed_smoke(client_factory):
    extraction = _read_json(FIXTURES / "team_synthetic_extraction.json")
    syllabus = _read_json(FIXTURES / "team_synthetic_syllabus.json")
    enrichment = _read_json(FIXTURES / "team_synthetic_enrichment.json")
    draft = _segment(extraction, course_code="SYN101", course_id=syllabus["course_id"], is_mock=True)
    q = next(q for q in draft["questions"] if q["question_number"] == "1(a)")
    result = classify_selected_draft(draft, q["id"], syllabus, enrichment,
                                     lambda _: _live_only_client(client_factory()))
    result = _flags(result)
    observed = result["questions"][0]["topic_id"]
    passed = (result["live_invocation_count"] == 1 and result["mock_invocation_count"] == 0
              and observed == "I01" and result["questions"][0]["classification"]["status"] == "classified")
    return {"passed": passed, "expected_topic_id": "I01", "observed_topic_id": observed,
            "result": result}


def _classify_real(draft, selection, registry, client_factory):
    matches = [q for q in draft["questions"] if q["id"] == selection]
    if len(matches) != 1:
        raise ValueError("Expected one exact draft ID.")
    original = matches[0]
    selected = {**deepcopy(draft), "question_count": 1, "questions": [deepcopy(original)]}
    syllabus, enrichment = registry["syllabus"], registry["enrichment"]
    result = _classify_with_index(
        selected, syllabus, lambda _: _live_only_client(client_factory()),
        index_factory=lambda: EnrichedIndex(syllabus, enrichment, approved_live=True),
        method=METHOD, prompt_version=PROMPT_VERSION, system_prompt=SYSTEM_PROMPT_E1,
        max_questions=1, max_calls=1, top_k=3, max_output_tokens=OUTPUT_LIMIT,
        allow_extended_output=True, approved_live=True)
    q = result["questions"][0]
    if (any(q[k] != original[k] for k in ("id", "paper_id", "prompt", "source_pages"))
            or q["status"] != "draft" or q["is_mock"] is not False
            or result["mock_invocation_count"] != 0 or result["live_invocation_count"] > 1):
        raise RuntimeError("Draft integrity violated.")
    result.update({"selected_question_id": selection, "source_question_count": len(draft["questions"]),
                   "unprocessed_question_count": len(draft["questions"]) - 1,
                   "registry_approval_reference": registry["approval_reference"]})
    return _flags(result)


def process_event(event, *, env=None, registry_path=REGISTRY, client_factory=_client):
    # env/registry/client_factory are test-only dependency injection arguments;
    # the Lambda entrypoint never accepts them from its event.
    env = os.environ if env is None else env
    try:
        if (not isinstance(event, dict) or event.get("schema_version") != SCHEMA
                or len(json.dumps(event, ensure_ascii=True, allow_nan=False).encode()) > MAX_BYTES):
            return _error("INVALID_EVENT", "Expected bounded pilot event schema.")
    except (TypeError, ValueError, RecursionError):
        return _error("INVALID_EVENT", "Expected valid bounded JSON.")
    op = event.get("operation")
    if op == "health":
        if set(event) != {"schema_version", "operation"}:
            return _error("INVALID_EVENT", "Unexpected event fields.")
        return _ok(op, {"release_version": RELEASE, "provider_model": MODEL_ID,
                        "provider_region": REGION, "real_requested": env.get("E1_ENABLE_REAL") == "1",
                        "smoke_enabled": env.get("E1_ENABLE_LIVE_SMOKE") == "1",
                        "publication_allowed": False, "registry_valid": _registry_available(registry_path, env),
                        "inference_invoked": False})
    if op == "live_smoke":
        if set(event) != {"schema_version", "operation"}:
            return _error("INVALID_EVENT", "The fixed synthetic smoke accepts no extra fields.")
        if env.get("E1_ENABLE_LIVE_SMOKE") != "1":
            return _error("LIVE_SMOKE_DISABLED", "Deployment has not enabled fixed synthetic smoke.")
        try:
            smoke = _fixed_smoke(client_factory)
            if not smoke["passed"]:
                return _error("SMOKE_NOT_PASSED", "Live response differed from fixed synthetic expectation.",
                              expected_topic_id=smoke["expected_topic_id"],
                              observed_topic_id=smoke["observed_topic_id"])
            return _ok(op, smoke["result"])
        except Exception:
            return _error("PROVIDER_OR_SMOKE_FAILURE", "Live synthetic smoke failed; no fallback or retry.")
    if op not in ("segment", "classify"):
        return _error("INVALID_EVENT", "Unknown pilot operation.")
    if env.get("E1_ENABLE_REAL") != "1":
        return _error("REAL_DISABLED", "Authorized real-course processing is not enabled.")
    required = {"schema_version", "operation", "course_id", "syllabus_version", "extraction_result"}
    if op == "classify":
        required |= {"question_id", "extraction_sha256"}
    if set(event) != required:
        return _error("INVALID_EVENT", "Unexpected or missing pilot event fields.")
    try:
        registry = load_registry(registry_path, env)
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        return _error("REGISTRY_UNAVAILABLE", "Approved, version-pinned pilot syllabus and enrichment are required.")
    syllabus = registry["syllabus"]
    if event["course_id"] != syllabus["course_id"] or event["syllabus_version"] != syllabus["version"]:
        return _error("COURSE_MISMATCH", "Requested course or syllabus version is not registered.")
    extraction = event["extraction_result"]
    try:
        if not isinstance(extraction, dict) or not isinstance(extraction.get("paper"), dict):
            raise ValueError("Missing paper.")
        pages = extraction.get("pages")
        if (extraction.get("is_mock") is True or extraction["paper"].get("is_mock") is True
                or isinstance(pages, list) and any(
                    isinstance(page, dict) and isinstance(page.get("text"), str)
                    and "SYNTHETIC SAMPLE EXAM - NOT A REAL EXAM" in page["text"]
                    for page in pages)):
            return _error("SYNTHETIC_INPUT_REJECTED", "Known synthetic inputs cannot enter the real-course route.")
        # Authorization is supplied by the trusted backend/private IAM boundary.
        # A nonempty marker alone is not an authentication mechanism.
        if not _text(extraction["paper"].get("authorized_by"), 240):
            return _error("PAPER_AUTHORIZATION_REQUIRED", "The backend must submit an authorized paper.")
        fingerprint = canonical_hash(extraction)
        if op == "classify" and (not _text(event["question_id"], 240) or event["extraction_sha256"] != fingerprint):
            return _error("DRAFT_MISMATCH", "Submit the same extraction and exact question ID from segmentation.")
        draft = _segment(extraction, course_code=registry["course_code"],
                         course_id=syllabus["course_id"], is_mock=False)
        if draft is None:
            return _error("EXTRACTION_HELD", "Extraction quality or size gate requires review.")
    except (ValueError, KeyError, TypeError, RecursionError):
        return _error("INVALID_EXTRACTION", "Extraction, course mapping or draft records are invalid.")
    if op == "segment":
        return _ok(op, _flags({**draft, "syllabus_version": syllabus["version"],
                               "extraction_sha256": fingerprint, "inference_mode": "not_invoked",
                               "live_invocation_count": 0}))
    try:
        result = _classify_real(draft, event["question_id"], registry, client_factory)
        result["extraction_sha256"] = fingerprint
        return _ok(op, result)
    except ValueError:
        return _error("INVALID_DRAFT", "Selection or bounded classification input failed validation.")
    except Exception:
        # No raw exam text, provider response, secrets, automatic retry or mock fallback.
        return _error("PROVIDER_OR_CLASSIFICATION_FAILURE", "Classification stopped; review required.")


def _registry_available(path, env):
    try:
        load_registry(path, env)
        return True
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return False


def lambda_handler(event, context):
    return process_event(event)
