"""VERITAS: bounded evidence-guided classification and contrastive verification."""

from __future__ import annotations

import argparse
from copy import deepcopy
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys
import unicodedata

from ai.bedrock_client import BedrockClient
from ai.classifier import (
    MAX_LIVE_QUESTIONS, MAX_OUTPUT_TOKENS, MAX_PROMPT_CHARS,
    OutputValidationError, _nonempty_string, _validate_question, _validate_syllabus,
    validate_model_output,
)
from ai.mock_client import MockClient
from ai.prompting import SYSTEM_PROMPT_C, evidence_prompt, prepare_examples, scan_question
from ai.retrieval import DEFAULT_TOP_K, MAX_TOP_K, SyllabusIndex, tokenize

METHOD = "D_veritas"
MAX_CALLS_PER_QUESTION = 3
MAX_LIVE_CALLS = MAX_LIVE_QUESTIONS * MAX_CALLS_PER_QUESTION
VERIFY_PROMPT = SYSTEM_PROMPT_C + (
    " Independently assess the question without assuming the first candidate "
    "is correct. Contrast the primary objective with the strongest alternative. "
    "If no candidate clearly supports it, or multiple candidates are equally "
    "plausible, return null."
)
ADJUDICATE_PROMPT = SYSTEM_PROMPT_C + (
    " Two independent passes disagreed. The disagreement_candidates contain "
    "the only permissible non-null choices. Compare their syllabus evidence "
    "against the precise skill requested by the question. If neither clearly "
    "wins, return null. Do not choose solely by retrieval score or order."
)
_STAGES = ("proposal", "verification", "adjudication")
_WORD = re.compile(r"[^\W_]+", re.UNICODE)


def _words(text):
    return _WORD.findall(unicodedata.normalize("NFKC", text).casefold())


def prepare_aliases(fixture, syllabus):
    """Validate a version-bound synthetic glossary; never infer new syllabus text."""
    if fixture is None:
        return []
    if (not isinstance(fixture, dict) or fixture.get("is_mock") is not True
            or syllabus["is_mock"] is not True
            or fixture.get("course_id") != syllabus["course_id"]
            or fixture.get("syllabus_version") != syllabus["version"]
            or not _nonempty_string(fixture.get("alias_version"))):
        raise ValueError("Alias fixture must be synthetic and match the synthetic syllabus version.")
    rows = fixture.get("aliases")
    if not isinstance(rows, list) or len(rows) > 32:
        raise ValueError("Alias fixture requires at most 32 entries.")
    corpus = set(tokenize(" ".join(t["name"] + " " + t["description"] for t in syllabus["topics"])))
    seen, aliases = set(), []
    for row in rows:
        if (not isinstance(row, dict) or not _nonempty_string(row.get("phrase"))
                or not _nonempty_string(row.get("expansion"))
                or len(row["phrase"]) > 120 or len(row["expansion"]) > 120
                or scan_question(row["phrase"]) or scan_question(row["expansion"])):
            raise ValueError("Invalid alias entry.")
        phrase = tuple(_words(row["phrase"]))
        expansion_terms = set(tokenize(row["expansion"]))
        if not phrase or phrase in seen or not expansion_terms or not expansion_terms <= corpus:
            raise ValueError("Duplicate alias or expansion outside the syllabus vocabulary.")
        seen.add(phrase)
        aliases.append({"phrase": row["phrase"], "expansion": row["expansion"], "words": phrase})
    return aliases


def _expand(text, aliases):
    query = _words(text)
    applied = []
    for alias in aliases:
        words = list(alias["words"])
        if any(query[i:i+len(words)] == words for i in range(len(query) - len(words) + 1)):
            applied.append({"phrase": alias["phrase"], "expansion": alias["expansion"]})
    return (text + " " + " ".join(a["expansion"] for a in applied), applied) if applied else (text, [])


def retrieve_with_expansion(question_text, index, aliases, *, top_k=DEFAULT_TOP_K):
    """Run the same bounded retrieval policy used by the VERITAS controller."""
    initial = index.retrieve(question_text, top_k=top_k)
    evidence, applied = initial, []
    if not evidence["candidates"]:
        expanded, applied = _expand(question_text, aliases)
        if applied:
            evidence = index.retrieve(expanded, top_k=top_k)
    return initial, evidence, applied


@dataclass
class Budget:
    limit: int
    used: int = 0

    def remaining(self):
        return self.limit - self.used


def _stage(question, evidence, examples, stage, client_for, budget, trace, dispute=()):
    """One independent bounded request, with strict output and source-set validation."""
    if budget.remaining() <= 0 or len(trace) >= MAX_CALLS_PER_QUESTION:
        return None
    if stage == "proposal":
        context, system = evidence, SYSTEM_PROMPT_C
    elif stage == "verification":
        # Withhold the proposal, remove rank order as a direct positional cue.
        context = {**evidence, "candidates": list(reversed(evidence["candidates"]))}
        system = VERIFY_PROMPT
    else:
        context = {**evidence, "candidates": [c for c in evidence["candidates"] if c["topic_id"] in dispute]}
        system = ADJUDICATE_PROMPT
    payload = json.loads(evidence_prompt(question, context, examples))
    if stage == "adjudication":
        payload["disagreement_candidates"] = sorted(dispute)
    prompt = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    if len(prompt) + len(system) > MAX_PROMPT_CHARS:
        raise ValueError("VERITAS prompt exceeds the configured size limit.")
    client = client_for(question, stage)
    budget.used += 1
    # Model access errors propagate: no fallback and no automatic retry.
    result = client.generate(prompt, system_prompt=system, max_tokens=MAX_OUTPUT_TOKENS)
    topic = None
    reason = None
    try:
        if result.stop_reason not in ("end_turn", "stop_sequence"):
            raise OutputValidationError("incomplete_or_unsupported_stop")
        allowed = {c["topic_id"] for c in context["candidates"]}
        topic = validate_model_output(result.text, allowed)
    except OutputValidationError as exc:
        reason = str(exc)
    record = {
        "stage": stage, "topic_id": topic, "response_valid": reason is None,
        "validation_error": reason, "model_id": result.model_id,
        "model_is_mock": result.is_mock, "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens, "latency_ms": result.latency_ms,
        "stop_reason": result.stop_reason,
        "candidate_ids": [c["topic_id"] for c in context["candidates"]],
    }
    trace.append(record)
    return record


def _sum_metric(trace, key):
    return sum(row[key] for row in trace) if trace and all(type(row[key]) is int for row in trace) else None


def _one(question, index, examples, aliases, budget, client_for, top_k, guard_enabled):
    output = deepcopy(question)
    trace, initial, evidence, applied = [], None, None, []
    status, decision, reason, topic = "unclassified", "abstained", "no_decision", None

    if question["review_required"] or question["segmentation_notes"] or not question["prompt"].strip():
        status, decision, reason = "skipped_segmentation_review", "skipped", "segmentation_review_required"
    elif guard_enabled and scan_question(question["prompt"]):
        status, decision, reason = "skipped_prompt_injection_review", "blocked", "prompt_guard_signal"
    else:
        initial, evidence, applied = retrieve_with_expansion(
            question["prompt"], index, aliases, top_k=top_k
        )
        if not evidence["candidates"]:
            status, reason = "skipped_no_evidence", "no_positive_lexical_match"
        else:
            p = _stage(question, evidence, examples, "proposal", client_for, budget, trace)
            if p is None:
                status, reason = "skipped_budget", "request_budget_exhausted"
            elif not p["response_valid"]:
                status, reason = "invalid_output", "invalid_proposal"
            elif p["topic_id"] is None:
                reason = "proposal_abstained"
            else:
                v = _stage(question, evidence, examples, "verification", client_for, budget, trace)
                if v is None:
                    status, reason = "skipped_budget", "verification_budget_exhausted"
                elif not v["response_valid"]:
                    status, reason = "invalid_output", "invalid_verification"
                elif v["topic_id"] is None:
                    reason = "verification_abstained"
                elif v["topic_id"] == p["topic_id"]:
                    status, decision, reason, topic = "classified", "verified", "proposal_verifier_agreement", p["topic_id"]
                else:
                    a = _stage(question, evidence, examples, "adjudication", client_for, budget, trace,
                               dispute=(p["topic_id"], v["topic_id"]))
                    if a is None:
                        status, reason = "skipped_budget", "adjudication_budget_exhausted"
                    elif not a["response_valid"]:
                        status, reason = "invalid_output", "invalid_adjudication"
                    elif a["topic_id"] is None:
                        reason = "unresolved_disagreement"
                    else:
                        topic = a["topic_id"]
                        status = "classified"
                        decision = "corrected" if topic != p["topic_id"] else "confirmed_after_disagreement"
                        reason = "adjudication_agreement"

    output["topic_id"] = topic
    output["review_required"] = topic is None
    models = {row["model_id"] for row in trace}
    modes = {row["model_is_mock"] for row in trace}
    output["classification"] = {
        "method": METHOD, "status": status, "decision": decision,
        "notes": [reason], "response_valid": all(row["response_valid"] for row in trace) if trace else None,
        "model_id": next(iter(models)) if len(models) == 1 else None,
        "model_is_mock": next(iter(modes)) if len(modes) == 1 else None,
        "input_tokens": _sum_metric(trace, "input_tokens"),
        "output_tokens": _sum_metric(trace, "output_tokens"),
        "latency_ms": _sum_metric(trace, "latency_ms"),
        "stop_reason": trace[-1]["stop_reason"] if trace else None,
        "initial_retrieval": initial, "retrieval": evidence,
        "query_expansion": applied,
        "selected_evidence": next((c["source_ref"] for c in evidence["candidates"]
                                  if c["topic_id"] == topic), None) if evidence else None,
        "guard_signals": scan_question(question["prompt"]) if guard_enabled else [],
        "decision_trace": trace,
        "generation_call_count": len(trace),
        "proposal_verification_agreement": (
            trace[0]["topic_id"] == trace[1]["topic_id"]
            if len(trace) >= 2 and trace[0]["response_valid"] and trace[1]["response_valid"] else None
        ),
    }
    return output


def classify_veritas(document, syllabus, client_for, *, development_examples=None,
                     alias_fixture=None, top_k=DEFAULT_TOP_K, guard_enabled=True,
                     max_questions=None, max_calls=None):
    """Classify using a finite controller; emit only validated draft records."""
    ids = _validate_syllabus(syllabus)
    examples = prepare_examples(development_examples, syllabus, ids)
    aliases = prepare_aliases(alias_fixture, syllabus)
    index = SyllabusIndex(syllabus)
    if (not isinstance(document, dict) or document.get("schema_version") != "0.1"
            or not _nonempty_string(document.get("paper_id"))
            or type(document.get("is_mock")) is not bool
            or document.get("course_id") != syllabus["course_id"]):
        raise ValueError("Expected matching versioned segmented draft input.")
    questions = document.get("questions")
    if (not isinstance(questions, list) or type(document.get("question_count")) is not int
            or document["question_count"] != len(questions)):
        raise ValueError("Invalid question list or question_count.")
    if type(top_k) is not int or not 1 <= top_k <= MAX_TOP_K:
        raise ValueError("Invalid top_k.")
    if type(guard_enabled) is not bool:
        raise ValueError("guard_enabled must be boolean.")
    if max_questions is not None and (type(max_questions) is not int or max_questions < 1):
        raise ValueError("max_questions must be positive.")
    if max_calls is not None and (type(max_calls) is not int or max_calls < 0):
        raise ValueError("max_calls must be a nonnegative integer.")
    seen = set()
    for q in questions:
        _validate_question(q, document)
        if q["id"] in seen:
            raise ValueError("Duplicate question ID.")
        seen.add(q["id"])
    selected = questions if max_questions is None else questions[:max_questions]
    budget = Budget(max_calls if max_calls is not None else len(selected) * MAX_CALLS_PER_QUESTION)
    # Validate all selected original text lengths before any request.
    if any(len(q["prompt"]) > MAX_PROMPT_CHARS for q in selected):
        raise ValueError("Question exceeds configured text limit.")
    outputs = [_one(q, index, examples, aliases, budget, client_for, top_k, guard_enabled) for q in selected]
    trace = [row for q in outputs for row in q["classification"]["decision_trace"]]
    modes = {row["model_is_mock"] for row in trace}
    counts = {status: sum(q["classification"]["status"] == status for q in outputs)
              for status in ("classified", "unclassified", "invalid_output", "skipped_segmentation_review",
                             "skipped_prompt_injection_review", "skipped_no_evidence", "skipped_budget")}
    return {
        "schema_version": "0.1", "method": METHOD, "prompt_version": "D-v1",
        "paper_id": document["paper_id"], "course_id": document["course_id"],
        "syllabus_version": syllabus["version"], "syllabus_is_mock": syllabus["is_mock"],
        "is_mock": document["is_mock"], "prompt_guard_enabled": guard_enabled,
        "development_example_count": len(examples),
        "retrieval_top_k": top_k, "alias_version": alias_fixture["alias_version"] if alias_fixture else None,
        "inference_mode": "mock" if modes == {True} else "live" if modes == {False} else "mixed" if modes else "not_invoked",
        "source_question_count": len(questions), "processed_question_count": len(outputs),
        "unprocessed_question_count": len(questions) - len(outputs),
        "max_calls_per_question": MAX_CALLS_PER_QUESTION, "request_budget": budget.limit,
        "generation_call_count": len(trace),
        "live_invocation_count": sum(row["model_is_mock"] is False for row in trace),
        "mock_invocation_count": sum(row["model_is_mock"] is True for row in trace),
        "counts": counts,
        "decision_counts": {decision: sum(q["classification"]["decision"] == decision for q in outputs)
                            for decision in ("verified", "corrected", "confirmed_after_disagreement", "abstained", "blocked", "skipped")},
        "query_expansion_count": sum(bool(q["classification"]["query_expansion"]) for q in outputs),
        "questions": outputs, "warnings": deepcopy(document.get("warnings", [])),
        "unassigned_text": deepcopy(document.get("unassigned_text", [])),
    }


def scripted_client_factory(fixture):
    if not isinstance(fixture, dict) or fixture.get("is_mock") is not True:
        raise ValueError("Synthetic scripted responses required.")
    cases = fixture.get("cases")
    if not isinstance(cases, list):
        raise ValueError("Scripted responses require cases.")
    by_id = {}
    for row in cases:
        if (not isinstance(row, dict) or not _nonempty_string(row.get("id"))
                or not isinstance(row.get("prompt"), str) or row["id"] in by_id
                or not isinstance(row.get("responses"), dict)
                or any(stage not in _STAGES or not isinstance(text, str)
                       for stage, text in row["responses"].items())):
            raise ValueError("Invalid scripted response fixture.")
        by_id[row["id"]] = row

    def factory(question, stage):
        row = by_id.get(question["id"])
        if (question["is_mock"] is not True or row is None or row["prompt"] != question["prompt"]
                or stage not in row["responses"]):
            raise ValueError("No scripted response for this exact synthetic question and stage.")
        return MockClient(row["responses"][stage])

    return factory


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--syllabus", type=Path, required=True)
    parser.add_argument("--development-examples", type=Path)
    parser.add_argument("--aliases", type=Path)
    parser.add_argument("--mock-responses", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    parser.add_argument("--max-questions", type=int)
    parser.add_argument("--max-calls", type=int)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--profile")
    parser.add_argument("--region")
    parser.add_argument("--model-id")
    args = parser.parse_args(argv)
    if args.live:
        if args.mock_responses:
            parser.error("Live inference cannot use scripted responses.")
        if args.max_questions is None or not 1 <= args.max_questions <= MAX_LIVE_QUESTIONS:
            parser.error("Live mode requires --max-questions from 1 to 4.")
        if args.max_calls is None or not 1 <= args.max_calls <= MAX_LIVE_CALLS:
            parser.error("Live mode requires --max-calls from 1 to 12.")
    elif args.mock_responses is None or any((args.profile, args.region, args.model_id)):
        parser.error("Mock mode requires --mock-responses and no AWS arguments.")
    try:
        if args.live:
            client = BedrockClient(args.model_id, args.region, args.profile)
            factory = lambda _question, _stage: client
        else:
            factory = scripted_client_factory(_read(args.mock_responses))
        result = classify_veritas(
            _read(args.input), _read(args.syllabus), factory,
            development_examples=_read(args.development_examples) if args.development_examples else None,
            alias_fixture=_read(args.aliases) if args.aliases else None,
            top_k=args.top_k, max_questions=args.max_questions, max_calls=args.max_calls,
        )
        rendered = json.dumps(result, ensure_ascii=True, indent=2)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(rendered + "\n", encoding="utf-8")
        print(rendered)
        return 0
    except Exception as exc:
        code = getattr(exc, "response", {}).get("Error", {}).get("Code", type(exc).__name__)
        message = str(exc) if isinstance(exc, (ValueError, OSError)) else "No new result was written."
        print(f"VERITAS failed ({code}): {message}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
