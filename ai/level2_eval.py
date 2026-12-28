"""Development-only local ML experiment; optional explicitly chosen calibration.

Actual CLI execution requires pinned local model artifacts; no remote
inference, no generative calls, no automatic final-holdout execution.
"""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path
from statistics import median
from time import perf_counter

from ai.benchmark_audit import FIXTURES,SUBDIR,canonical_hash,read,verify_snapshot,_norm
from ai.level1_eval import ENRICHMENT
from ai.level1_processing import normalize_question,screen_question
from ai.level2_models import load_local_models,LocalEmbedder,LocalReranker
from ai.level2_retrieval import HybridIndex,uncertainty_features
from ai.veritas_level1 import EnrichedIndex

PROBES=FIXTURES/"level2_development_probes.json"
MARGIN_GRID=(0.0,0.03,0.06,0.10,0.15)
LEXICAL_MARGIN_GRID=(0.0,0.10,0.20,0.30,0.40,0.50)
SELECTABLE=("E1_enriched","E2_rrf","E2_direct","E3_rerank")


def _probe_rows(data,values):
    if (data.get("schema_version")!="level2-dev-probes-v1" or data.get("is_mock") is not True
            or data.get("label_status")!="provisional_pending_review"):
        raise ValueError("Invalid development-probe metadata.")
    cases=data.get("questions")
    if not isinstance(cases,list) or len(cases)!=16:
        raise ValueError("Expected sixteen Level 2 development probes.")
    old=[]
    for name in ("ground_truth.json","prompt_dev_examples.json","security_cases.json",
                 *(f"{SUBDIR}/{split}.json" for split in ("development","calibration","evaluation","security","pairs"))):
        d=values[name]
        if "pairs" in d:
            for pair in d["pairs"]:
                old.extend([pair["a"]["prompt"],pair["b"]["prompt"]])
        else:
            old.extend(x["prompt"] for x in d.get("questions",d.get("cases",[])))
    known={_norm(text) for text in old}
    for n,q in enumerate(cases,1):
        text=q.get("prompt")
        if (q.get("id")!=f"L2DEV-{n:03}" or not isinstance(text,str) or not _norm(text)
                or _norm(text) in known or "expected_topic_id" not in q
                or q["expected_topic_id"] not in {None,*[f"T{i:02}" for i in range(1,7)]}):
            raise ValueError("Development probe is invalid or duplicates a benchmark question.")
        known.add(_norm(text))
    return cases


def _latency(values):
    if not values:
        return None
    ordered=sorted(values)
    return {"median_ms":round(median(ordered),3),
            "p95_ms":round(ordered[math.ceil(.95*len(ordered))-1],3)}


def _metrics(rows,arm):
    labeled=[r for r in rows if r["expected_topic_id"] is not None]
    nulls=[r for r in rows if r["expected_topic_id"] is None]
    hit1=sum(r["arms"][arm]["ranked_ids"][:1]==[r["expected_topic_id"]] for r in labeled)
    hit3=sum(r["expected_topic_id"] in r["arms"][arm]["ranked_ids"][:3] for r in labeled)
    return {"case_count":len(rows),"labeled_cases":len(labeled),"top1_hits":hit1,"top3_hits":hit3,
            "recall_at_1":hit1/len(labeled) if labeled else None,
            "recall_at_3":hit3/len(labeled) if labeled else None,
            "null_cases":len(nulls),"null_with_candidates":sum(bool(r["arms"][arm]["ranked_ids"]) for r in nulls),
            "observed_query_ranking_latency":_latency([r["arms"][arm]["latency_ms"] for r in rows])}


def _evaluate_rows(cases,index,*,include_reranker):
    arms=("E1_enriched","dense_only","E2_rrf","E2_direct")+(("E3_rerank",) if include_reranker else ())
    rows=[]
    for case in cases:
        raw=case["prompt"]
        norm=normalize_question(raw)["text"]
        signals=screen_question(raw,norm)
        if signals:
            raise ValueError("Unexpected screening hold on academic retrieval diagnostic.")
        report=index.ranks(norm,include_rerank=include_reranker)
        times=report["timing_ms"]
        base=times["lexical"];semantic=times["semantic"];fusion=times["fusion"]
        results={}
        for arm in arms:
            time=base if arm=="E1_enriched" else semantic+fusion if arm=="dense_only" else base+semantic+fusion
            if arm=="E3_rerank":
                time+=times["rerank"]
            results[arm]={"ranked_ids":[q["topic_id"] for q in report["rankings"][arm]],
                          "ranking_scores":[round(q["score"],8) for q in report["rankings"][arm]],
                          "uncertainty":uncertainty_features(report,arm),
                          "latency_ms":round(time,3)}
        rows.append({"id":case["id"],"expected_topic_id":case["expected_topic_id"],"arms":results})
    return {"metrics":{arm:_metrics(rows,arm) for arm in arms},"cases":rows}


def run_development(embedder,reranker=None,*,test_double=False):
    if not test_double and (not isinstance(embedder,LocalEmbedder)
                            or (reranker is not None and not isinstance(reranker,LocalReranker))):
        raise ValueError("Actual development evidence requires the verified local model adapters.")
    lock,values=verify_snapshot()
    syllabus=values["syllabus.json"];enrichment=read(ENRICHMENT)
    probe_data=read(PROBES);probes=_probe_rows(probe_data,values)
    index=HybridIndex(syllabus,enrichment,embedder,reranker)
    partitions={"development":values[f"{SUBDIR}/development.json"]["questions"],"authored_stress":probes}
    runs={split:_evaluate_rows(rows,index,include_reranker=reranker is not None)
          for split,rows in partitions.items()}
    count=sum(len(rows) for rows in partitions.values())
    return {"execution_status":"passed","evaluation_type":"level2_development_only",
            "execution_provenance":"unit_test_double" if test_double else "local_pretrained_models",
            "synthetic_input":True,"label_status":lock["label_status"],
            "models":{"embedding":embedder.metadata,"reranker":reranker.metadata if reranker else None},
            "fixture_fingerprints":{"syllabus":lock["files"]["syllabus.json"],
                   "development":lock["files"][f"{SUBDIR}/development.json"],
                   "enrichment":canonical_hash(enrichment),"stress_probes":canonical_hash(probe_data)},
            "topic_embedding_precompute":{"topic_count":len(index.ids),"dimension":index.dimension,
                                         "duration_ms":index.precompute_ms},
            "partitions":runs,"embedding_query_count":count,
            "reranker_pair_count":count*len(index.ids) if reranker else 0,
            "aws_invocation_count":0,"generative_llm_call_count":0,
            "holdout_predictions_generated":0,
            "limitations":"Provisional authored development questions only. Real retrieval model scores are not classification accuracy or calibrated probabilities. Latency excludes model loading and generation."}


def routing_grid(rows,*,lexical_only=False):
    """Calibrate a review routing proxy on approved calibration cases only."""
    candidates=[]
    for threshold in LEXICAL_MARGIN_GRID if lexical_only else MARGIN_GRID:
        flagged=missed=false_review=correct_clear=0
        for row in rows:
            f=row["features"]
            risk=row["expected_topic_id"] is None or row["expected_topic_id"]!=f["selected_top_topic_id"]
            margin=f["relative_lexical_margin"] if lexical_only else f["dense_top2_margin"]
            route=(not f["selected_has_lexical_support"] or margin is None or margin<=threshold
                   or (not lexical_only and (f["lexical_dense_disagreement"] is not False
                                             or f["selected_differs_from_dense"])))
            flagged+=route
            missed+=risk and not route
            false_review+=not risk and route
            correct_clear+=not risk and not route
        candidates.append({"margin_threshold":threshold,"route_to_review_count":flagged,
                           "missed_risk_count":missed,"false_review_count":false_review,
                           "correct_top_candidate_not_routed":correct_clear})
    correct_count=sum(r["expected_topic_id"] is not None and
                      r["expected_topic_id"]==r["features"]["selected_top_topic_id"] for r in rows)
    eligible=[c for c in candidates if c["missed_risk_count"]==0 and correct_count>0
              and c["correct_top_candidate_not_routed"]>=math.ceil(correct_count/2)]
    chosen=min(eligible,key=lambda c:(c["route_to_review_count"],c["margin_threshold"])) if eligible else None
    return {"risk_definition":"null expected topic or incorrect top retrieval candidate",
            "correct_top_candidate_count":correct_count,"case_count":len(rows),
            "threshold_grid":candidates,"provisional_threshold":chosen["margin_threshold"] if chosen else None,
            "selection_rule":"No missed proxy risks and at least half of correct labeled candidates not routed; otherwise no recommendation.",
            "warning":"Routing proxy only; neither automatic classification nor a calibrated probability. Threshold must be separately validated."}


def run_calibration(arm,*,embedder=None,reranker=None,test_double=False):
    if arm not in SELECTABLE:
        raise ValueError("Select one predeclared experimental arm.")
    lock,values=verify_snapshot()
    s=values["syllabus.json"];e=read(ENRICHMENT)
    lexical_only=arm=="E1_enriched"
    if not lexical_only and not test_double and (not isinstance(embedder,LocalEmbedder)
                                  or (arm=="E3_rerank" and not isinstance(reranker,LocalReranker))):
        raise ValueError("Actual calibration requires the verified local model adapters.")
    ix=EnrichedIndex(s,e) if lexical_only else HybridIndex(s,e,embedder,reranker)
    rows=[]
    for q in values[f"{SUBDIR}/calibration.json"]["questions"]:
        text=normalize_question(q["prompt"])["text"]
        if screen_question(q["prompt"],text):
            raise ValueError("Calibration contains unexpected guard hold.")
        if lexical_only:
            ranked=ix.retrieve(text,top_k=3)["candidates"]
            top=ranked[0] if ranked else None
            margin=((top["score"]-(ranked[1]["score"] if len(ranked)>1 else 0))/top["score"]) if top else None
            features={"selected_top_topic_id":top["topic_id"] if top else None,
                      "selected_has_lexical_support":bool(top),"relative_lexical_margin":margin}
        else:
            report=ix.ranks(text,include_rerank=arm=="E3_rerank")
            features=uncertainty_features(report,arm)
        rows.append({"id":q["id"],"expected_topic_id":q["expected_topic_id"],"features":features})
    return {"execution_status":"passed","evaluation_type":"level2_calibration_only","arm":arm,
            "execution_provenance":"unit_test_double" if test_double else "lexical_only" if lexical_only else "local_pretrained_models",
            "label_status":lock["label_status"],"fixture_fingerprints":{
                "calibration":lock["files"][f"{SUBDIR}/calibration.json"],
                "syllabus":lock["files"]["syllabus.json"],"enrichment":canonical_hash(e)},
            "models":{"embedding":embedder.metadata if embedder else None,"reranker":reranker.metadata if reranker else None},
            "routing":routing_grid(rows,lexical_only=lexical_only),"cases":rows,
            "aws_invocation_count":0,"generative_llm_call_count":0,"holdout_predictions_generated":0}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lock",type=Path)
    parser.add_argument("--include-reranker",action="store_true")
    parser.add_argument("--calibration-arm",choices=SELECTABLE)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args(argv)
    if args.output.exists():
        parser.error("Choose a new output path; historical reports are preserved.")
    if args.calibration_arm=="E1_enriched" and args.include_reranker:
        parser.error("Lexical calibration does not use a reranker.")
    if args.calibration_arm!="E1_enriched" and args.lock is None:
        parser.error("A verified local model lock is required for actual ML evaluation.")
    try:
        embedding=reranker=None
        if args.calibration_arm!="E1_enriched":
            embedding,reranker=load_local_models(args.lock,
                   include_reranker=args.include_reranker or args.calibration_arm=="E3_rerank")
        if args.calibration_arm:
            r=run_calibration(args.calibration_arm,embedder=embedding,reranker=reranker)
            brief={k:v for k,v in r.items() if k!="cases"}
        else:
            r=run_development(embedding,reranker)
            brief={**{k:v for k,v in r.items() if k!="partitions"},
                   "partitions":{k:v["metrics"] for k,v in r["partitions"].items()}}
        args.output.parent.mkdir(parents=True,exist_ok=True)
        with args.output.open("x",encoding="utf-8") as f:
            json.dump(r,f,indent=2,ensure_ascii=False);f.write("\n")
        print(json.dumps(brief,indent=2,ensure_ascii=False))
        return 0
    except (OSError,ValueError,ImportError,RuntimeError,KeyError) as exc:
        print(f"Level 2 diagnostic stopped: {exc}")
        return 1


if __name__=="__main__":
    raise SystemExit(main())
