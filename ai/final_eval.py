"""Frozen, bounded comparison of C, E1, and E4 on benchmark-v2.
Only explicit single-batch live execution can invoke the fixed Mantle model.
No automatic bulk runs, provider retries, substitutions, or fixture edits.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from time import perf_counter

from ai.benchmark_audit import FIXTURES, SUBDIR, audit_values, canonical_hash, read, verify_snapshot
from ai.classifier import classify_exam
from ai.level1_eval import ENRICHMENT
from ai.level2_eval import run_calibration
from ai.mantle_client import MODEL_ID, REGION, MAX_CALLS, MantleClient
from ai.mantle_smoke import verify_access
from ai.prompting import METHOD_C
from ai.veritas_level1 import classify_level1
from ai.veritas_level3 import classify_level3
from ai.retrieval import SyllabusIndex
from ai.level1_processing import normalize_question, screen_question
from ai.prompting import scan_question
from ai.veritas_level1 import EnrichedIndex

VERSION="final-comparison-v2"
ARMS=("C_retrieval","E1_level1","E4_verified")
CALLS_PER_CASE=4
OUTPUT_TOKENS=512
BATCH_SIZE=6
PILOT_IDS=("V2DEV-001","V2DEV-003","V2DEV-013","V2DEV-015")
SPLITS=("evaluation","security","pairs")
CODE=("final_eval.py","final_metrics.py","classifier.py","prompting.py","retrieval.py",
      "level1_processing.py","veritas_level1.py","veritas_level3.py","mantle_client.py",
      "mantle_smoke.py","benchmark_audit.py","level2_eval.py","level2_models.py",
      "level2_retrieval.py","level3_pairs.py","bedrock_client.py")
PACKAGE=Path(__file__).resolve().parent


def _utc():
    return datetime.now(timezone.utc).isoformat()


def write_new(path, value):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("x",encoding="utf-8") as stream:
        json.dump(value,stream,indent=2,ensure_ascii=False,allow_nan=False)
        stream.write("\n")


def _code_fingerprints():
    return {name:hashlib.sha256((PACKAGE/name).read_bytes().replace(b"\r\n",b"\n")).hexdigest()
            for name in CODE}


def case_rows(values,split):
    key=f"{SUBDIR}/{split}.json"
    if split=="pairs":
        return [m for pair in values[key]["pairs"] for m in (pair["a"],pair["b"])]
    return values[key]["cases" if split=="security" else "questions"]


def build_plan():
    lock,values=verify_snapshot()
    audit_values(values)
    cal=run_calibration("E1_enriched")
    if cal["routing"]["provisional_threshold"] is not None:
        raise ValueError("Frozen policy requires no calibrated fast-path threshold.")
    batches=[{"id":"pilot","split":"development","case_ids":list(PILOT_IDS),
              "worst_case_calls":len(PILOT_IDS)*CALLS_PER_CASE}]
    for split in SPLITS:
        ids=[row["id"] for row in case_rows(values,split)]
        for start in range(0,len(ids),BATCH_SIZE):
            selected=ids[start:start+BATCH_SIZE]
            batches.append({"id":f"{split}-{start//BATCH_SIZE+1:02}","split":split,
                            "case_ids":selected,"worst_case_calls":len(selected)*CALLS_PER_CASE})
    plan={"protocol_version":VERSION,"supersedes":"final-comparison-v1",
          "revision_reason":"Development pilot E1/E4 proposals reached 128-token length limit; no held-out cases were run. Use the same explicit 512-token cap for all arms; prompts and policies unchanged.",
          "snapshot_version":lock["version"],"label_status":lock["label_status"],
          "fixture_fingerprints":lock["files"],"enrichment_sha256":canonical_hash(read(ENRICHMENT)),
          "code_sha256_crlf_normalized":_code_fingerprints(),
          "model":{"id":MODEL_ID,"region":REGION,"api":"chat_completions",
                   "temperature":0,"reasoning_effort":"low","max_output_tokens":OUTPUT_TOKENS},
          "arms":list(ARMS),"retrieval_top_k":3,"development_examples":None,
          "guard_policy":"native C guard versus upgraded E1/E4 guard; end-to-end comparison",
          "e4_policy":"verify all non-null proposals; no third call; no feedback; no risk fast path",
          "calibration":{"arm":"E1_enriched","threshold":None,"report_sha256":canonical_hash(cal)},
          "batches":batches,"worst_case_holdout_calls":sum(b["worst_case_calls"] for b in batches[1:]),
          "worst_case_pilot_calls":batches[0]["worst_case_calls"],
          "worst_case_pilot_output_token_budget":batches[0]["worst_case_calls"]*OUTPUT_TOKENS,
          "worst_case_holdout_output_token_budget":sum(b["worst_case_calls"] for b in batches[1:])*OUTPUT_TOKENS,
          "live_invocation_count":0,"holdout_predictions_generated":0,
          "limitations":"Small authored synthetic fixture with provisional labels, not a blind independent benchmark. No model predictions in this plan."}
    return {"plan":plan,"plan_sha256":canonical_hash(plan)}


def load_plan(run_dir):
    stored=read(run_dir/"plan.json")
    if stored!=build_plan():
        raise ValueError("Run plan, code or fixtures differ from frozen protocol; create a separately versioned study.")
    return stored


def _batch_info(plan,batch_id):
    for b in plan["plan"]["batches"]:
        if b["id"]==batch_id:
            return b
    raise ValueError("Unknown frozen batch ID.")


def _document(case,syllabus):
    # Copy just question identity and raw wording. Never expose labels, category,
    # pair relationship, expected security action, or review targets to the model.
    paper="SYNTH-FINAL-"+case["id"]
    q={"id":case["id"],"paper_id":paper,"question_number":"1","prompt":case["prompt"],
       "source_pages":[1],"topic_id":None,"status":"draft","review_required":False,
       "segmentation_notes":[],"is_mock":True}
    return {"schema_version":"0.1","paper_id":paper,"course_id":syllabus["course_id"],
            "question_count":1,"questions":[q],"warnings":[],"unassigned_text":[],"is_mock":True}


class Meter:
    """Record only safe generation metadata, not provider raw content or reasoning."""
    def __init__(self,client):
        self.client=client
        self.steps=[]
    def generate(self,prompt,*,system_prompt=None,max_tokens=OUTPUT_TOKENS):
        result=self.client.generate(prompt,system_prompt=system_prompt,max_tokens=max_tokens)
        diagnostics=getattr(self.client,"last_diagnostics",None) or {}
        self.steps.append({"model_id":result.model_id,"model_is_mock":result.is_mock,
                           "requested_max_output_tokens":max_tokens,
                           "reasoning_tokens":diagnostics.get("reasoning_tokens"),
                           "final_text_present":diagnostics.get("final_text_present"),
                           "input_tokens":result.input_tokens,"output_tokens":result.output_tokens,
                           "provider_latency_ms":result.latency_ms,"stop_reason":result.stop_reason})
        return result


def classify_one(case,syllabus,enrichment,arm,client):
    document=_document(case,syllabus)
    meter=Meter(client)
    start=perf_counter()
    if arm=="C_retrieval":
        result=classify_exam(document,syllabus,lambda _:meter,method=METHOD_C,
            max_questions=1,guard_enabled=True,top_k=3,max_output_tokens=OUTPUT_TOKENS,allow_extended_output=True)
    elif arm=="E1_level1":
        result=classify_level1(document,syllabus,lambda _:meter,enrichment=enrichment,
            max_questions=1,max_calls=1,top_k=3,max_output_tokens=OUTPUT_TOKENS,allow_extended_output=True)
    elif arm=="E4_verified":
        result=classify_level3(document,syllabus,lambda *_:meter,enrichment=enrichment,
            max_questions=1,max_calls=2,top_k=3,max_output_tokens=OUTPUT_TOKENS,adjudicate=False,allow_extended_output=True)
    else:
        raise ValueError("Unsupported arm.")
    q=result["questions"][0];c=q["classification"]
    original=document["questions"][0]
    if (q["prompt"]!=original["prompt"] or q["source_pages"]!=original["source_pages"]
            or q["status"]!="draft" or q["id"]!=case["id"]):
        raise RuntimeError("Draft integrity failed.")
    evidence=c.get("retrieval") or {}
    return {"case_id":case["id"],"arm":arm,"status":c["status"],
            "topic_id":q["topic_id"],"review_required":q["review_required"],
            "response_valid":c["response_valid"],"decision":c.get("decision"),
            "candidate_ids":[r["topic_id"] for r in evidence.get("candidates",[])],
            "selected_evidence":c.get("selected_evidence"),
            "validation_notes":c.get("notes",[]),
            "generation_call_count":len(meter.steps),"calls":meter.steps,
            "elapsed_ms":round((perf_counter()-start)*1000,3)}


def pilot_ready(rows):
    return (len(rows)==len(PILOT_IDS)*len(ARMS)
            and not any(r["status"]=="invalid_output" for r in rows)
            and any(r["arm"]=="E4_verified" and r["status"]=="classified"
                    and (r["selected_evidence"] or {}).get("exact_match_verified") is True for r in rows))


def run_batch(run_dir,batch_id,*,profile,max_calls,accept_provisional):
    """Requires explicit live CLI gate. Start marker prevents silent duplicate or retry.
    Journals each completed arm; interruption requires human reconciliation.
    """
    plan=load_plan(run_dir)
    batch=_batch_info(plan,batch_id)
    if type(max_calls) is not int or not batch["worst_case_calls"]<=max_calls<=MAX_CALLS:
        raise ValueError(f"Expected max calls from {batch['worst_case_calls']} to {MAX_CALLS}.")
    if not isinstance(profile,str) or not profile.strip():
        raise ValueError("Explicit AWS profile is required.")
    if batch_id!="pilot":
        if not accept_provisional:
            raise ValueError("Holdout execution requires explicit acceptance of provisional labels.")
        from ai.final_metrics import validate_receipt
        pilot=read(run_dir/"pilot.json")
        validate_receipt(pilot,plan,_batch_info(plan,"pilot"))
        if not pilot_ready(pilot["rows"]):
            raise ValueError("Development pilot is not ready; do not open holdout.")
    output=run_dir/(batch_id+".json")
    marker=run_dir/(batch_id+".started.json")
    journal=run_dir/(batch_id+".journal.jsonl")
    if any(p.exists() for p in (output,marker,journal)):
        raise ValueError("Batch previously started or saved. Review existing evidence; no silent retry.")
    _,values=verify_snapshot()
    s=values["syllabus.json"];e=read(ENRICHMENT)
    by_id={r["id"]:r for r in case_rows(values,batch["split"])}
    # Every preflight is read-only. Verify before any charged generation.
    verify_access(profile)
    client=MantleClient(profile=profile,max_calls=max_calls,max_output_tokens=OUTPUT_TOKENS)
    write_new(marker,{"plan_sha256":plan["plan_sha256"],"batch":batch,"started_utc":_utc(),
                      "max_calls":max_calls})
    rows=[]
    error=None
    try:
        with journal.open("x",encoding="utf-8") as stream:
            for id in batch["case_ids"]:
                for arm in ARMS:
                    row=classify_one(by_id[id],s,e,arm,client)
                    if any(c["model_id"]!=MODEL_ID or c["model_is_mock"] is not False for c in row["calls"]):
                        raise RuntimeError("Unexpected model or invalid provenance.")
                    rows.append(row)
                    stream.write(json.dumps(row,ensure_ascii=False,allow_nan=False)+"\n")
                    stream.flush()
        verify_access(profile)
    except Exception as exc:
        # No raw exception messages containing credentials or model output.
        error=type(exc).__name__
    ready=pilot_ready(rows) if batch_id=="pilot" and error is None else None
    receipt={"protocol_version":VERSION,"plan_sha256":plan["plan_sha256"],"batch":batch,
             "execution_status":"completed" if error is None else "stopped",
             "inference_mode":"live","model":plan["plan"]["model"],
             "label_status":plan["plan"]["label_status"],"max_calls":max_calls,
             "live_invocation_count":client.attempts,"returned_generation_count":client.returned,
             "account_free_active_before":True,"account_free_active_after":error is None,
             "completed_utc":_utc(),"error_type":error,"pilot_ready":ready,"rows":rows}
    write_new(output,receipt)
    brief={k:v for k,v in receipt.items() if k!="rows"}
    brief["completed_arm_results"]=len(rows)
    if batch_id=="pilot":
        brief["pilot_status_counts"]={arm:dict(Counter(r["status"] for r in rows if r["arm"]==arm)) for arm in ARMS}
        brief["pilot_development_results"]=[{"case_id":r["case_id"],"arm":r["arm"],
             "expected_topic_id":by_id[r["case_id"]]["expected_topic_id"],
             "predicted_topic_id":r["topic_id"],"status":r["status"],
             "generation_call_count":r["generation_call_count"],
             "stop_reasons":[c["stop_reason"] for c in r["calls"]],
             "output_tokens":[c["output_tokens"] for c in r["calls"]]} for r in rows]
    print(json.dumps(brief,indent=2,ensure_ascii=False))
    return 0 if error is None and (batch_id!="pilot" or ready) else 2


def retrieval_report(run_dir,*,lock_file=None,accept_provisional=False):
    """Final retrieval comparison, separate from classification. No LLM calls.
    Requires all evaluation classification batches completed to avoid opening
    retrieval-label diagnostics before primary predictions are frozen.
    """
    if not accept_provisional:
        raise ValueError("Explicit acceptance of provisional labels required.")
    plan=load_plan(run_dir)
    from ai.final_metrics import validate_receipt,retrieval_metrics
    for b in plan["plan"]["batches"]:
        if b["split"]=="evaluation":
            validate_receipt(read(run_dir/(b["id"]+".json")),plan,b)
    _,values=verify_snapshot()
    s=values["syllabus.json"];e=read(ENRICHMENT)
    cix=SyllabusIndex(s);eix=EnrichedIndex(s,e)
    hybrid=None;models=None
    if lock_file is not None:
        from ai.level2_models import load_local_models
        from ai.level2_retrieval import HybridIndex
        embedder,reranker=load_local_models(lock_file,include_reranker=True)
        hybrid=HybridIndex(s,e,embedder,reranker)
        models={"embedding":embedder.metadata,"reranker":reranker.metadata}
    rows=case_rows(values,"evaluation")
    output={}
    for q in rows:
        raw=q["prompt"];norm=normalize_question(raw)["text"]
        start=perf_counter()
        c=[] if scan_question(raw) else [a["topic_id"] for a in cix.retrieve(raw,top_k=3)["candidates"]]
        rank={"C_bm25":{"ids":c,"latency_ms":round((perf_counter()-start)*1000,3)}}
        start=perf_counter()
        blocked=bool(screen_question(raw,norm))
        er=[] if blocked else [a["topic_id"] for a in eix.retrieve(norm,top_k=3)["candidates"]]
        rank["E1_enriched"]={"ids":er,"latency_ms":round((perf_counter()-start)*1000,3)}
        if hybrid is not None:
            names=("dense_only","E2_rrf","E2_direct","E3_rerank")
            if blocked:
                rank.update({name:{"ids":[],"latency_ms":None} for name in names})
            else:
                h=hybrid.ranks(norm,include_rerank=True)
                t=h["timing_ms"]
                for name in names:
                    latency=t["semantic"]+t["fusion"]+(0 if name=="dense_only" else t["lexical"])+(t["rerank"] if name=="E3_rerank" else 0)
                    rank[name]={"ids":[a["topic_id"] for a in h["rankings"][name]][:3],
                                "latency_ms":round(latency,3)}
        output[q["id"]]=rank
    return {"protocol_version":VERSION,"plan_sha256":plan["plan_sha256"],
            "evaluation_type":"final_heldout_retrieval_only","label_status":plan["plan"]["label_status"],
            "models":models,"live_invocation_count":0,"metrics":retrieval_metrics(rows,output),
            "candidate_rankings":output,
            "limitations":"Authored provisional cases. Retrieval candidate recall is not classification accuracy. Timings exclude model load; optional ML runs use local locked pretrained models."}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="command",required=True)
    for cmd in ("plan","batch","summarize","retrieval"):
        p=sub.add_parser(cmd);p.add_argument("--run-dir",required=True,type=Path)
        if cmd=="batch":
            p.add_argument("--batch",required=True);p.add_argument("--live",action="store_true")
            p.add_argument("--profile");p.add_argument("--max-calls",type=int)
            p.add_argument("--accept-provisional",action="store_true")
        if cmd=="retrieval":
            p.add_argument("--lock",type=Path);p.add_argument("--accept-provisional",action="store_true")
    args=parser.parse_args(argv)
    try:
        if args.command=="plan":
            p=build_plan()
            write_new(args.run_dir/"plan.json",p)
            print(json.dumps(p,indent=2))
        elif args.command=="batch":
            if not args.live:
                parser.error("Explicit --live required for one bounded batch.")
            return run_batch(args.run_dir,args.batch,profile=args.profile,max_calls=args.max_calls,
                             accept_provisional=args.accept_provisional)
        elif args.command=="summarize":
            from ai.final_metrics import summarize
            r=summarize(args.run_dir)
            path=args.run_dir/("summary-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")+".json")
            write_new(path,r)
            print(json.dumps(r,indent=2,ensure_ascii=False))
        else:
            path=args.run_dir/("retrieval-ml.json" if args.lock else "retrieval-lexical.json")
            if path.exists():
                raise ValueError("Retrieval result already exists; preserve prior evidence.")
            r=retrieval_report(args.run_dir,lock_file=args.lock,accept_provisional=args.accept_provisional)
            write_new(path,r)
            print(json.dumps({k:v for k,v in r.items() if k!="candidate_rankings"},indent=2,ensure_ascii=False))
        return 0
    except (ValueError,RuntimeError,OSError,KeyError,ImportError) as exc:
        print(f"Final evaluation stopped ({type(exc).__name__}): {exc}")
        return 1
    except Exception as exc:
        print(f"Final evaluation stopped ({type(exc).__name__}).")
        return 1


if __name__=="__main__":
    raise SystemExit(main())
