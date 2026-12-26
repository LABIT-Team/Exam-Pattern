"""Synthetic revisioned instructor-feedback retrieval and prompt-context demonstration.

No AWS integration, real instructor authorization, model training or database
writes are performed. Only the fixed synthetic CLI demonstration can generate.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path
import re
import unicodedata

from ai.classifier import _validate_syllabus
from ai.mock_client import MockClient
from ai.prompting import prepare_examples, scan_question
from ai.retrieval import SyllabusIndex, tokenize
from ai.robustness_eval import load_fixtures, validate_fixtures
from ai.segmentation import segment_exam
from ai.veritas import classify_veritas, prepare_aliases, retrieve_with_expansion

FIXTURES = Path(__file__).resolve().parent / "fixtures"
MAX_MEMORY_EXAMPLES = 2
MAX_EVENTS = 100
MIN_SIMILARITY = 0.18
NEAR_DUPLICATE = 0.85
_FIELDS = {"event_id", "question_id", "revision", "source_paper_id", "prompt",
           "previous_topic_id", "reviewed_topic_id", "review_state",
           "reviewer_id", "source_partition"}


def _read(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8-sig"))


def _normalized(text):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold()))


def _similarity(a, b):
    return len(a & b) / len(a | b) if a or b else 0.0


def _duplicate(a, b):
    if _normalized(a) == _normalized(b):
        return True
    x, y = set(tokenize(a)), set(tokenize(b))
    return len(x & y) >= 3 and _similarity(x, y) >= NEAR_DUPLICATE


def validate_memory(memory, syllabus):
    allowed = _validate_syllabus(syllabus)
    if (not isinstance(memory, dict) or memory.get("schema_version") != "0.1"
            or memory.get("is_mock") is not True or syllabus["is_mock"] is not True
            or memory.get("approval_provenance") != "simulated_instructor_review"
            or memory.get("course_id") != syllabus["course_id"]
            or memory.get("syllabus_version") != syllabus["version"]
            or not isinstance(memory.get("memory_version"), str)
            or not memory["memory_version"].strip()):
        raise ValueError("Expected synthetic feedback with matching course and syllabus version.")
    events = memory.get("events")
    if not isinstance(events, list) or not 1 <= len(events) <= MAX_EVENTS:
        raise ValueError("Memory must contain one to 100 review events.")
    seen, latest = set(), {}
    for event in events:
        if not isinstance(event, dict) or set(event) != _FIELDS:
            raise ValueError("Invalid review event fields.")
        qid, eid = event["question_id"], event["event_id"]
        rev, state = event["revision"], event["review_state"]
        if (not isinstance(qid, str) or not re.fullmatch(r"FB-Q-[0-9]{3}", qid)
                or not isinstance(eid, str) or not re.fullmatch(r"FB-EVT-[0-9]{3}-[0-9]+", eid)
                or eid in seen or type(rev) is not int or rev < 1
                or eid != f"FB-EVT-{qid[-3:]}-{rev}"
                or state not in ("approved", "pending", "rejected", "revoked")
                or event["source_partition"] != "feedback_development"
                or not isinstance(event["source_paper_id"], str)
                or not event["source_paper_id"].startswith("SYNTH-")
                or not isinstance(event["prompt"], str)
                or not 1 <= len(event["prompt"].strip()) <= 1000):
            raise ValueError("Invalid synthetic review event.")
        for key in ("previous_topic_id", "reviewed_topic_id"):
            label = event[key]
            if label is not None and (not isinstance(label, str) or label not in allowed):
                raise ValueError("Review references a topic outside the syllabus.")
        reviewer = event["reviewer_id"]
        if (state == "pending" and reviewer is not None
                or state != "pending" and (not isinstance(reviewer, str)
                    or not re.fullmatch(r"SYNTH-INSTRUCTOR-[0-9]{2}", reviewer))
                or state != "approved" and event["reviewed_topic_id"] is not None):
            raise ValueError("Invalid review state, reviewer or label.")
        prior = latest.get(qid)
        if rev != (prior["revision"] + 1 if prior else 1):
            raise ValueError("Missing or nonmonotonic review revision.")
        if prior and any(prior[k] != event[k] for k in
                         ("source_paper_id", "prompt", "previous_topic_id", "source_partition")):
            raise ValueError("Review revision changed immutable question provenance.")
        latest[qid] = deepcopy(event)
        seen.add(eid)
    return list(latest.values())


def protected_examples(fixtures, demo_responses):
    """Protect all evaluation, development, security and prior smoke cases."""
    validate_fixtures(fixtures)
    rows = (fixtures["ground_truth.json"]["questions"]
            + fixtures["prompt_dev_examples.json"]["questions"]
            + fixtures["security_cases.json"]["cases"]
            + demo_responses["cases"])
    return [{"id": r["id"], "prompt": r["prompt"], "paper_id": r.get("paper_id")}
            for r in rows]


def _protected(prompt, paper_id, question_id, reserved):
    return (paper_id == "SYNTH-VERITAS"
            or any(question_id == r["id"] or
                   (r["paper_id"] is not None and paper_id == r["paper_id"]) or
                   _duplicate(prompt, r["prompt"]) for r in reserved))


def select_memory(question, syllabus, memory, base_examples, aliases, reserved, *, limit=2):
    """Retrieve bounded reviewed examples; never relabel the target directly."""
    allowed = _validate_syllabus(syllabus)
    prepare_examples(base_examples, syllabus, allowed)
    latest = validate_memory(memory, syllabus)
    if (type(limit) is not int or not 0 <= limit <= MAX_MEMORY_EXAMPLES
            or not isinstance(question, dict) or question.get("is_mock") is not True
            or question.get("status") != "draft" or question.get("topic_id") is not None
            or not isinstance(question.get("id"), str) or not isinstance(question.get("paper_id"), str)
            or not isinstance(question.get("prompt"), str) or not question["prompt"].strip()):
        raise ValueError("Expected an unlabelled synthetic draft and a bounded selection limit.")
    if _protected(question["prompt"], question["paper_id"], question["id"], reserved):
        raise ValueError("Feedback mode is excluded from the frozen evaluation and smoke fixtures.")
    prepared_aliases = prepare_aliases(aliases, syllabus)
    _, evidence, _ = retrieve_with_expansion(question["prompt"], SyllabusIndex(syllabus), prepared_aliases)
    candidate_ids = {c["topic_id"] for c in evidence["candidates"]}
    blocked = bool(scan_question(question["prompt"]) or question.get("review_required")
                   or question.get("segmentation_notes"))
    capacity = min(limit, 8 - len(base_examples["questions"]))
    query = set(tokenize(question["prompt"]))
    eligible, excluded = [], []
    for event in latest:
        terms = set(tokenize(event["prompt"]))
        score = _similarity(query, terms)
        reason = None
        if event["review_state"] != "approved":
            reason = "latest_review_not_approved"
        elif scan_question(event["prompt"]):
            reason = "feedback_guard_signal"
        elif _protected(event["prompt"], event["source_paper_id"], event["question_id"], reserved):
            reason = "protected_fixture_overlap"
        elif (event["source_paper_id"] == question["paper_id"] or event["question_id"] == question["id"]
              or _duplicate(event["prompt"], question["prompt"])):
            reason = "same_source_or_duplicate_query"
        elif blocked or not candidate_ids:
            reason = "query_requires_review_or_no_evidence"
        elif event["reviewed_topic_id"] is not None and event["reviewed_topic_id"] not in candidate_ids:
            reason = "reviewed_topic_outside_candidates"
        elif len(query & terms) < 2 or score < MIN_SIMILARITY:
            reason = "insufficient_lexical_similarity"
        if reason:
            excluded.append({"event_id": event["event_id"], "question_id": event["question_id"], "reason": reason})
        else:
            eligible.append((score, event))
    eligible.sort(key=lambda item: (-item[0], item[1]["event_id"]))
    merged = deepcopy(base_examples)
    selected = []
    for score, event in eligible:
        # Also prevent multiple selected feedback examples with near-identical text.
        if any(_duplicate(event["prompt"], r["prompt"]) for r in merged["questions"]):
            reason = "duplicate_context_example"
        elif len(selected) >= capacity:
            reason = "context_budget"
        else:
            record = {"id": "DEV-" + event["event_id"], "prompt": event["prompt"],
                      "expected_topic_id": event["reviewed_topic_id"]}
            merged["questions"].append(record)
            selected.append({"event_id": event["event_id"], "question_id": event["question_id"],
                             "revision": event["revision"], "similarity": round(score, 6),
                             "previous_topic_id": event["previous_topic_id"],
                             "reviewed_topic_id": event["reviewed_topic_id"]})
            continue
        excluded.append({"event_id": event["event_id"], "question_id": event["question_id"], "reason": reason})
    prepare_examples(merged, syllabus, allowed)
    return merged, {"memory_version": memory["memory_version"], "approval_provenance": memory["approval_provenance"],
                    "candidate_ids": sorted(candidate_ids), "base_example_count": len(base_examples["questions"]),
                    "effective_example_count": len(merged["questions"]), "selected": selected,
                    "excluded": excluded, "event_count": len(memory["events"]), "latest_record_count": len(latest)}


class _RecordingMock(MockClient):
    def __init__(self):
        super().__init__('{"topic_id":"T02"}')
        self.contexts = []

    def generate(self, prompt, **kwargs):
        payload = json.loads(prompt)
        self.contexts.append(payload["development_examples"])
        return super().generate(prompt, **kwargs)


def demo():
    fixtures = load_fixtures()
    syllabus = fixtures["syllabus.json"]
    base = fixtures["prompt_dev_examples.json"]
    aliases = fixtures["veritas_aliases.json"]
    memory = _read("feedback_reviews.json")
    reserved = protected_examples(fixtures, _read("veritas_demo_responses.json"))
    source = segment_exam(_read("feedback_demo_exam.json"))
    if source["question_count"] != 1:
        raise ValueError("Feedback demonstration requires one fixed synthetic draft.")
    merged, audit = select_memory(source["questions"][0], syllabus, memory, base, aliases, reserved)
    client = _RecordingMock()
    result = classify_veritas(source, syllabus, lambda _q, _stage: client, development_examples=merged,
                              alias_fixture=aliases, guard_enabled=True, max_questions=1, max_calls=3)
    expected_context = prepare_examples(merged, syllabus, _validate_syllabus(syllabus))
    if any(context != expected_context for context in client.contexts):
        raise RuntimeError("Feedback context was not forwarded to the controller.")
    return {"evaluation_type": "synthetic_feedback_memory_demo", "inference_mode": "mock",
            "synthetic_input": True, "live_invocation_count": result["live_invocation_count"],
            "mock_invocation_count": result["mock_invocation_count"], "retrieval_audit": audit,
            "context_forwarded_to_model_stages": len(client.contexts), "result": result,
            "limitations": ("All review approvals and generation responses are synthetic. "
                            "Selection uses lexical similarity and duplicate heuristics, not semantic proof. "
                            "No model training, live accuracy improvement, real instructor authentication, "
                            "production feedback persistence or publication is demonstrated.")}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    result = demo()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "result"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
