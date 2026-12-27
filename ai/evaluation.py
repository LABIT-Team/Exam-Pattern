"""Comparative retrieval diagnostics and bounded live classification evaluation."""

from __future__ import annotations

import argparse
from copy import deepcopy
import json
import math
from pathlib import Path
import sys
from time import perf_counter

from ai.bedrock_client import BedrockClient
from ai.classifier import METHOD, _validate_syllabus, classify_exam
from ai.prompting import METHOD_B, METHOD_C, prepare_examples
from ai.retrieval import DEFAULT_TOP_K, MAX_TOP_K, SyllabusIndex
from ai.veritas import METHOD as METHOD_D, classify_veritas, prepare_aliases, retrieve_with_expansion

METHODS = (METHOD, METHOD_B, METHOD_C, METHOD_D)
MAX_LIVE_CASES = 4
MAX_CALLS_PER_CASE = 6  # A/B/C one each; D at most three.
MAX_LIVE_CALLS = MAX_LIVE_CASES * MAX_CALLS_PER_CASE
_CATEGORIES = frozenset(("straightforward", "ambiguous", "multi_topic", "out_of_syllabus", "poorly_formatted"))
_VALID_ABSTENTIONS = frozenset(("unclassified", "skipped_no_evidence", "skipped_prompt_injection_review"))


def _norm(text):
    return " ".join(text.casefold().split())


def validate_evaluation(dataset, syllabus, development_examples):
    allowed_ids = _validate_syllabus(syllabus)
    # Existing fixture predates explicit course metadata. Bind its known identity
    # to the synthetic course and exact syllabus version.
    if (not isinstance(dataset, dict) or dataset.get("dataset_id") != "synthetic-dsa-evaluation"
            or dataset.get("version") != syllabus["version"]
            or syllabus["course_id"] != "SYNTH-DSA" or syllabus["is_mock"] is not True
            or dataset.get("is_mock") is not True
            or not isinstance(dataset.get("label_status"), str)
            or not dataset["label_status"].strip()):
        raise ValueError("Expected the version-matched synthetic DSA evaluation fixture.")
    dev = prepare_examples(development_examples, syllabus, allowed_ids)
    dev_prompts = {_norm(ex["question_text"]) for ex in dev}
    dev_ids = {q["id"] for q in development_examples["questions"]} if development_examples else set()
    cases = dataset.get("questions")
    if not isinstance(cases, list) or not cases:
        raise ValueError("Evaluation fixture requires a nonempty question list.")
    seen_ids, seen_prompts = set(), set()
    for case in cases:
        if (not isinstance(case, dict) or not isinstance(case.get("id"), str)
                or not case["id"].startswith("EVAL-") or case["id"] in seen_ids
                or not isinstance(case.get("prompt"), str) or not case["prompt"].strip()
                or not isinstance(case.get("paper_id"), str) or not case["paper_id"].strip()
                or not isinstance(case.get("category"), str) or case["category"] not in _CATEGORIES
                or type(case.get("expected_review_required")) is not bool
                or case.get("is_mock") is not True or "expected_topic_id" not in case):
            raise ValueError("Invalid or duplicate evaluation case.")
        expected = case["expected_topic_id"]
        if expected is not None and (not isinstance(expected, str) or expected not in allowed_ids):
            raise ValueError("Evaluation label is not an approved topic.")
        pages = case.get("source_pages")
        if (not isinstance(pages, list) or not pages
                or any(type(page) is not int or page <= 0 for page in pages)
                or pages != sorted(set(pages))):
            raise ValueError("Invalid evaluation source pages.")
        normalized = _norm(case["prompt"])
        if normalized in seen_prompts or normalized in dev_prompts or case["id"] in dev_ids:
            raise ValueError("Duplicate or development-overlapping evaluation question.")
        seen_ids.add(case["id"])
        seen_prompts.add(normalized)
    return cases


def _fraction(num, den):
    return num / den if den else None


def _retrieval_metrics(rows):
    labeled = [r for r in rows if r["expected_topic_id"] is not None]
    nulls = [r for r in rows if r["expected_topic_id"] is None]
    hit1 = sum(r["expected_rank"] == 1 for r in labeled)
    hitk = sum(r["expected_rank"] is not None for r in labeled)
    return {
        "case_count": len(rows), "labeled_case_count": len(labeled), "null_label_case_count": len(nulls),
        "top_1_hits": hit1, "top_k_hits": hitk,
        "recall_at_1": _fraction(hit1, len(labeled)), "recall_at_k": _fraction(hitk, len(labeled)),
        "labeled_no_match_count": sum(not r["candidate_ids"] for r in labeled),
        "null_label_no_match_count": sum(not r["candidate_ids"] for r in nulls),
        "null_label_positive_match_count": sum(bool(r["candidate_ids"]) for r in nulls),
        "query_expansion_count": sum(bool(r["query_expansion"]) for r in rows),
    }


def evaluate_retrieval(dataset, syllabus, development_examples, alias_fixture, *, top_k=DEFAULT_TOP_K):
    """Run real deterministic retrieval on held-out synthetic questions, no LLM."""
    cases = validate_evaluation(dataset, syllabus, development_examples)
    aliases = prepare_aliases(alias_fixture, syllabus)
    index = SyllabusIndex(syllabus)
    runs = {"C_retrieval": [], "D_adaptive_retrieval": []}
    for case in cases:
        initial, expanded, applied = retrieve_with_expansion(case["prompt"], index, aliases, top_k=top_k)
        for method, result, expansion in (
            ("C_retrieval", initial, []), ("D_adaptive_retrieval", expanded, applied),
        ):
            candidate_ids = [c["topic_id"] for c in result["candidates"]]
            expected = case["expected_topic_id"]
            runs[method].append({
                "id": case["id"], "category": case["category"], "expected_topic_id": expected,
                "candidate_ids": candidate_ids,
                "expected_rank": candidate_ids.index(expected) + 1 if expected in candidate_ids else None,
                "query_expansion": expansion,
            })
    baseline, adaptive = runs.values()
    recovered = [a["id"] for b, a in zip(baseline, adaptive)
                 if b["expected_rank"] is None and a["expected_rank"] is not None]
    return {
        "evaluation_type": "held_out_synthetic_retrieval",
        "dataset_id": dataset["dataset_id"], "dataset_version": dataset["version"],
        "label_status": dataset["label_status"], "syllabus_version": syllabus["version"],
        "is_mock": True, "inference_mode": "not_invoked",
        "top_k": top_k, "case_count": len(cases), "live_invocation_count": 0,
        "alias_version": alias_fixture["alias_version"] if alias_fixture else None,
        "recovered_labeled_question_ids": recovered,
        "runs": [{"method": method, "metrics": _retrieval_metrics(rows),
                  "by_category": {cat: _retrieval_metrics([r for r in rows if r["category"] == cat])
                                  for cat in sorted(_CATEGORIES)},
                  "cases": rows}
                 for method, rows in runs.items()],
        "limitations": (
            "Measured retrieval recall on a small synthetic held-out fixture with provisional labels. "
            "This is not LLM classification accuracy. A positive lexical match is not proof of semantic support. "
            "Method D here measures only its retrieval stage, not verification or correction."
        ),
    }


def _document(case, syllabus):
    """Create classification-only draft input; never pass category or gold labels."""
    q = {key: deepcopy(case[key]) for key in ("id","paper_id","prompt","source_pages","is_mock")}
    q.update(question_number=case["id"], topic_id=None, status="draft",
             review_required=False, segmentation_notes=[])
    return {"schema_version":"0.1","paper_id":case["paper_id"],"course_id":syllabus["course_id"],
            "is_mock":True,"question_count":1,"questions":[q],"warnings":[],"unassigned_text":[]}


def _metrics(rows):
    total = len(rows)
    labeled = [r for r in rows if r["expected_topic_id"] is not None]
    nulls = [r for r in rows if r["expected_topic_id"] is None]
    assigned = [r for r in rows if r["observed_topic_id"] is not None]
    valid_abstentions = [r for r in rows if r["observed_topic_id"] is None and r["status"] in _VALID_ABSTENTIONS]
    technical = [r for r in rows if r["observed_topic_id"] is None and r["status"] not in _VALID_ABSTENTIONS]
    correct_assigned = sum(r["observed_topic_id"] == r["expected_topic_id"] for r in assigned)
    correct_abstained = sum(r["expected_topic_id"] is None for r in valid_abstentions)
    return {
        "case_count": total, "expected_labeled_count": len(labeled), "expected_null_count": len(nulls),
        "assigned_count": len(assigned), "valid_abstention_count": len(valid_abstentions),
        "technical_failure_count": len(technical), "correct_assigned_count": correct_assigned,
        "correct_abstention_count": correct_abstained,
        "wrong_assigned_count": len(assigned) - correct_assigned,
        "exact_label_accuracy": _fraction(correct_assigned + correct_abstained, total),
        "assigned_accuracy": _fraction(correct_assigned, len(assigned)),
        "coverage": _fraction(len(assigned), total),
        "labeled_case_accuracy": _fraction(correct_assigned, len(labeled)),
        "null_label_recall": _fraction(correct_abstained, len(nulls)),
        "additional_review_flag_accuracy": _fraction(sum(r["review_required"] == r["expected_review_required"]
                                                         for r in rows), total),
    }


def _sum_known(rows, key):
    return sum(r[key] for r in rows) if all(type(r[key]) is int for r in rows) else None


def _usage(rows, rates):
    actual = [r for r in rows if r["live_invocation_count"] > 0]
    inputs, outputs = _sum_known(actual,"input_tokens"), _sum_known(actual,"output_tokens")
    estimated = None
    if rates is not None and inputs is not None and outputs is not None:
        estimated = (inputs * rates[0] + outputs * rates[1]) / 1_000_000
    return {
        "live_invocation_count": sum(r["live_invocation_count"] for r in rows),
        "input_tokens": inputs, "output_tokens": outputs,
        "model_latency_ms": _sum_known(actual,"model_latency_ms"),
        "total_elapsed_ms": round(sum(r["elapsed_ms"] for r in rows),3),
        "estimated_model_cost_usd": estimated,
    }


def evaluate_live(dataset, syllabus, development_examples, alias_fixture, client, *,
                  start_case, max_cases, max_calls, top_k=DEFAULT_TOP_K, rates=None):
    """Compare all methods on identical cases, with explicit worst-case live budget."""
    cases = validate_evaluation(dataset, syllabus, development_examples)
    prepare_aliases(alias_fixture, syllabus)
    if type(start_case) is not int or not 1 <= start_case <= len(cases):
        raise ValueError("start_case must be a valid one-based case index.")
    if type(max_cases) is not int or not 1 <= max_cases <= MAX_LIVE_CASES:
        raise ValueError("max_cases must be from 1 to 4.")
    if type(max_calls) is not int or not MAX_CALLS_PER_CASE * max_cases <= max_calls <= MAX_LIVE_CALLS:
        raise ValueError("Reserve six calls per requested case; live cap is 24.")
    if type(top_k) is not int or not 1 <= top_k <= MAX_TOP_K:
        raise ValueError("Invalid top_k.")
    if rates is not None and (not isinstance(rates, (tuple,list)) or len(rates) != 2
                              or any(type(r) not in (int,float) or not math.isfinite(r) or r < 0 for r in rates)):
        raise ValueError("Provide two finite nonnegative model token rates.")
    selected = cases[start_case-1:start_case-1+max_cases]
    outcomes = {method: [] for method in METHODS}

    for case in selected:
        source = _document(case, syllabus)
        for method in METHODS:
            t = perf_counter()
            if method == METHOD_D:
                report = classify_veritas(
                    source, syllabus, lambda _q, _stage: client,
                    development_examples=development_examples, alias_fixture=alias_fixture,
                    guard_enabled=True, top_k=top_k, max_questions=1, max_calls=3,
                )
            else:
                report = classify_exam(
                    source, syllabus, lambda _q: client, method=method,
                    development_examples=development_examples if method != METHOD else None,
                    guard_enabled=True, top_k=top_k if method == METHOD_C else DEFAULT_TOP_K, max_questions=1,
                )
            elapsed = (perf_counter() - t) * 1000
            if report["mock_invocation_count"] != 0 or report["live_invocation_count"] != report["generation_call_count"]:
                raise ValueError("Live evaluation received mock or inconsistent inference provenance.")
            q = report["questions"][0]
            for field in ("id","paper_id","prompt","source_pages","status","is_mock"):
                if q[field] != source["questions"][0][field]:
                    raise ValueError("Classification violated draft provenance.")
            c = q["classification"]
            outcomes[method].append({
                "id": case["id"], "category": case["category"],
                "expected_topic_id": case["expected_topic_id"], "observed_topic_id": q["topic_id"],
                "expected_review_required": case["expected_review_required"],
                "review_required": q["review_required"], "status": c["status"], "decision": c.get("decision"),
                "live_invocation_count": report["live_invocation_count"],
                "input_tokens": c["input_tokens"], "output_tokens": c["output_tokens"],
                "model_latency_ms": c["latency_ms"], "elapsed_ms": round(elapsed,3),
                "model_id": c["model_id"],
            })
    actual_calls = sum(row["live_invocation_count"] for rows in outcomes.values() for row in rows)
    if actual_calls > max_calls:
        raise RuntimeError("Request budget invariant violated.")
    return {
        "evaluation_type": "live_model_classification",
        "dataset_id": dataset["dataset_id"], "dataset_version": dataset["version"],
        "label_status": dataset["label_status"], "synthetic_input": True, "inference_mode": "live" if actual_calls else "not_invoked",
        "case_ids": [case["id"] for case in selected], "start_case":start_case,
        "case_count": len(selected), "total_dataset_count": len(cases), "request_budget": max_calls,
        "live_invocation_count": actual_calls, "model_id": getattr(client,"model_id",None),
        "top_k": top_k, "guard_enabled": True,
        "input_usd_per_million": rates[0] if rates else None,
        "output_usd_per_million": rates[1] if rates else None,
        "runs": [{"method":method, "metrics":_metrics(rows), "usage":_usage(rows,rates),
                  "by_category": {cat:_metrics([r for r in rows if r["category"] == cat])
                                  for cat in sorted({r["category"] for r in rows})},
                  "cases":rows} for method,rows in outcomes.items()],
        "limitations": (
            "Provisional synthetic labels; selected case window only. Technical failures are counted as incorrect, "
            "not correct abstentions. Estimated cost uses supplied rates and token usage, not billing records. "
            "Method D changes both retrieval and verification; observed differences do not isolate those effects."
        ),
    }


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--syllabus", type=Path, required=True)
    parser.add_argument("--development-examples", type=Path, required=True)
    parser.add_argument("--aliases", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--start-case", type=int)
    parser.add_argument("--max-cases", type=int)
    parser.add_argument("--max-calls", type=int)
    parser.add_argument("--profile")
    parser.add_argument("--region")
    parser.add_argument("--model-id")
    parser.add_argument("--input-usd-per-million", type=float)
    parser.add_argument("--output-usd-per-million", type=float)
    args = parser.parse_args(argv)
    live_args = (args.start_case,args.max_cases,args.max_calls,args.profile,args.region,args.model_id,
                 args.input_usd_per_million,args.output_usd_per_million)
    if not args.live and any(arg is not None for arg in live_args):
        parser.error("Live-only options require --live.")
    if args.live and (args.max_cases is None or args.max_calls is None):
        parser.error("Live evaluation requires --max-cases and --max-calls.")
    if (args.input_usd_per_million is None) != (args.output_usd_per_million is None):
        parser.error("Supply both token rates or neither.")
    try:
        inputs = [_read(path) for path in (args.dataset,args.syllabus,args.development_examples,args.aliases)]
        if args.live:
            result = evaluate_live(*inputs,BedrockClient(args.model_id,args.region,args.profile),
                                   start_case=args.start_case if args.start_case is not None else 1,
                                   max_cases=args.max_cases,max_calls=args.max_calls,top_k=args.top_k,
                                   rates=(args.input_usd_per_million,args.output_usd_per_million)
                                   if args.input_usd_per_million is not None else None)
        else:
            result = evaluate_retrieval(*inputs,top_k=args.top_k)
        rendered = json.dumps(result,indent=2,ensure_ascii=True)
        if args.output:
            args.output.parent.mkdir(parents=True,exist_ok=True)
            args.output.write_text(rendered+"\n",encoding="utf-8")
        summary = {**result,"runs":[{k:v for k,v in run.items() if k not in ("cases","by_category")}
                                    for run in result["runs"]]}
        print(json.dumps(summary,indent=2))
        return 0
    except Exception as exc:
        code = getattr(exc,"response",{}).get("Error",{}).get("Code",type(exc).__name__)
        msg = str(exc) if isinstance(exc,(ValueError,OSError)) else "No new result was written."
        print(f"Evaluation failed ({code}): {msg}",file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
