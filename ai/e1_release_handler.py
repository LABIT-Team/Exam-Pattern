"""Separate E1 candidate release: fixed synthetic, draft-only, mock-only.
No caller-controlled model, enrichment, response, or live-inference switch.
Existing integration handler and cloud deployment are unaffected.
"""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path

from ai.extraction_adapter import prepare_document, AI_MAX_PAGES, AI_MAX_TEXT_CHARS
from ai.page_normalization import normalize_pages
from ai.segmentation import segment_exam
from ai.mock_client import MockClient
from ai.veritas_level1 import classify_level1

FIXTURES=Path(__file__).resolve().parent/"fixtures"
RELEASE_VERSION="e1-candidate-mock-v1"
OUTPUT_LIMIT=512
MAX_EVENT_BYTES=256_000
MAX_QUESTIONS=100
# Same fixed synthetic expectations as the pre-existing integration smoke.
LABELS={"1(a)":"I01","1(b)":"I01","2(a)":"I02","2(b)":"I02","3":"I01",
        "4(a)":"I03","4(b)":"I03","5":"I04","6":"I05","7":"I06","8(a)":"I07","8(b)":"I07"}
EXPECTED_PAGES={number:[1 if int(number[0])<=3 else 2 if int(number[0])<=6 else 3]
                for number in LABELS}


def _error(code,message):
    return {"ok":False,"schema_version":"0.1","error":{"code":code,"message":message}}


def _ok(operation,result):
    return {"ok":True,"schema_version":"0.1","operation":operation,"result":result}


def _segment(document):
    if not isinstance(document,dict) or document.get("is_mock") is not True:
        raise ValueError("Synthetic document required.")
    pages=document.get("pages")
    if (not isinstance(pages,list) or not 1<=len(pages)<=AI_MAX_PAGES
            or any(not isinstance(p,dict) or not isinstance(p.get("text"),str) for p in pages)
            or sum(len(p["text"]) for p in pages)>AI_MAX_TEXT_CHARS):
        raise ValueError("Document exceeds the extraction limits.")
    result=segment_exam(document)
    if result["question_count"]>MAX_QUESTIONS:
        raise ValueError("Document exceeds the question limit.")
    return result


def _read(name):
    return json.loads((FIXTURES/name).read_text(encoding="utf-8-sig"))


def classify_selected_draft(segmented,question_id,syllabus,enrichment,client_for):
    """Internal, synthetic-only selection bridge; one exact draft, at most one call.

    Trusted caller supplies the matched syllabus and supplementary configuration.
    This callable is not an event operation; the release handler uses only fixed mocks.
    """
    if (not isinstance(segmented,dict) or segmented.get("schema_version")!="0.1"
            or segmented.get("is_mock") is not True or syllabus.get("is_mock") is not True):
        raise ValueError("Synthetic segmented draft required.")
    questions=segmented.get("questions")
    if (not isinstance(questions,list) or type(segmented.get("question_count")) is not int
            or segmented["question_count"]!=len(questions)
            or not isinstance(question_id,str)):
        raise ValueError("Invalid segmented question list or selector.")
    selected=[q for q in questions if isinstance(q,dict) and q.get("id")==question_id]
    if len(selected)!=1:
        raise ValueError("Select an exact unique segmented question ID.")
    selection={**deepcopy(segmented),"questions":deepcopy(selected),"question_count":1}
    result=classify_level1(selection,syllabus,client_for,enrichment=enrichment,
                           max_questions=1,max_calls=1,top_k=3,
                           max_output_tokens=OUTPUT_LIMIT,allow_extended_output=True)
    original=selected[0]
    q=result["questions"][0]
    if (q["id"]!=original["id"] or q["paper_id"]!=original["paper_id"]
            or q["prompt"]!=original["prompt"] or q["source_pages"]!=original["source_pages"]
            or q["status"]!="draft"):
        raise RuntimeError("Draft integrity violated.")
    result["selected_question_id"]=question_id
    result["source_question_count"]=len(questions)
    result["unprocessed_question_count"]=len(questions)-1
    result["publication_allowed"]=False
    result["instructor_approval_required_for_all"]=True
    return result


def run_smoke():
    """Exercise actual E1 controller with the existing fixed team synthetic extraction."""
    s=_read("team_synthetic_syllabus.json")
    e=_read("team_synthetic_enrichment.json")
    extraction=_read("team_synthetic_extraction.json")
    source=deepcopy(extraction)
    handoff=prepare_document(extraction,expected_course_code="SYN101",course_id=s["course_id"],is_mock=True)
    if not handoff["ready"] or extraction!=source:
        raise ValueError("Fixed extraction did not pass quality gate or was modified.")
    normalized=normalize_pages(handoff["document"],expected_course_code="SYN101")
    document=_segment(normalized["document"])
    original=deepcopy(document)
    pages={q["question_number"]:q["source_pages"] for q in document["questions"]}
    if pages!=EXPECTED_PAGES or len(document["questions"])!=len(LABELS):
        raise ValueError("Team fixture segmentation or provenance differs.")
    outputs=[];counts=Counter();calls=0
    for question in document["questions"]:
        expected=LABELS[question["question_number"]]
        response=classify_selected_draft(document,question["id"],s,e,
             lambda q:MockClient(json.dumps({"topic_id":LABELS[q["question_number"]]})))
        result=response["questions"][0]
        if (result["topic_id"]!=expected or response["live_invocation_count"]!=0
                or response["mock_invocation_count"]!=response["generation_call_count"]
                or response["inference_mode"]!="mock"):
            raise RuntimeError("Fixed scripted response or provenance failed.")
        counts.update(response["counts"])
        calls+=response["mock_invocation_count"]
        outputs.append(result)
    if document!=original or calls!=len(LABELS):
        raise RuntimeError("Original draft records or mock request accounting changed.")
    return {"schema_version":"0.1","release_version":RELEASE_VERSION,"method":"E1_level1",
            "prompt_version":"E1-v1","inference_mode":"mock","is_mock":True,
            "syllabus_is_mock":True,"paper_id":document["paper_id"],"course_id":s["course_id"],
            "syllabus_version":s["version"],"enrichment_version":e["enrichment_version"],
            "enrichment_status":e["review_status"],"source_page_count":len(extraction["pages"]),
            "source_question_count":len(outputs),"processed_question_count":len(outputs),
            "unprocessed_question_count":0,"counts":dict(counts),"generation_call_count":calls,
            "mock_invocation_count":calls,"live_invocation_count":0,
            "output_token_limit_per_request":OUTPUT_LIMIT,"max_calls_per_selected_question":1,
            "source_pages_match":True,"raw_draft_integrity_preserved":True,
            "normalization":{"version":normalized["version"],"removed_lines":normalized["removed_lines"]},
            "publication_allowed":False,"instructor_approval_required_for_all":True,
            "questions":outputs,"warnings":deepcopy(document.get("warnings",[])),
            "unassigned_text":deepcopy(document.get("unassigned_text",[])),
            "limitations":"Fixed synthetic team extraction, provisional supplementary terminology and scripted labels. Not measured model accuracy or production authorization."}


def process_event(event,context=None):
    """Mock release operations only; no live path even if environment variables are set."""
    if not isinstance(event,dict) or event.get("schema_version")!="0.1":
        return _error("INVALID_EVENT","Expected internal event schema 0.1.")
    try:
        if len(json.dumps(event,ensure_ascii=True,allow_nan=False).encode("utf-8"))>MAX_EVENT_BYTES:
            return _error("EVENT_TOO_LARGE","Event exceeds configured size limit.")
    except (TypeError,ValueError,RecursionError):
        return _error("INVALID_EVENT","Event must contain valid JSON.")
    op=event.get("operation")
    if op=="classify":
        return _error("LIVE_DISABLED","Candidate release is mock-only; live classification is not enabled.")
    if op=="smoke_test":
        if set(event)!={"schema_version","operation"}:
            return _error("INVALID_EVENT","Fixed smoke accepts no additional fields.")
        try:
            return _ok(op,run_smoke())
        except (ValueError,TypeError,KeyError,OSError,RuntimeError):
            return _error("SMOKE_FAILED","Fixed E1 synthetic candidate smoke failed.")
    if op=="segment":
        document=event.get("document")
        if not isinstance(document,dict) or document.get("is_mock") is not True:
            return _error("SYNTHETIC_ONLY","Candidate release accepts synthetic documents only.")
        if set(event)!={"schema_version","operation","document"}:
            return _error("INVALID_EVENT","Unexpected segmentation event fields.")
        try:
            draft=_segment(document)
        except (ValueError,TypeError,KeyError,RecursionError):
            return _error("INVALID_DOCUMENT","Extracted pages or document metadata are invalid.")
        return _ok(op,{**draft,"inference_mode":"not_invoked","live_invocation_count":0,
                       "publication_allowed":False,"instructor_approval_required_for_all":True})
    return _error("INVALID_EVENT","Unknown candidate release operation.")


def lambda_handler(event,context):
    return process_event(event,context)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args(argv)
    try:
        if args.output.exists():
            raise ValueError("Choose a fresh output path.")
        response=process_event(json.loads(args.event.read_text(encoding="utf-8-sig")))
        args.output.parent.mkdir(parents=True,exist_ok=True)
        with args.output.open("x",encoding="utf-8") as f:
            json.dump(response,f,indent=2,ensure_ascii=False,allow_nan=False)
            f.write("\n")
        if not response["ok"]:
            print(json.dumps(response,indent=2))
            return 2
        brief={**response,"result":{k:v for k,v in response["result"].items() if k not in ("questions","normalization","unassigned_text")}}
        print(json.dumps(brief,indent=2,ensure_ascii=False))
        return 0
    except (OSError,ValueError) as exc:
        print(f"Candidate smoke stopped: {exc}")
        return 1


if __name__=="__main__":
    raise SystemExit(main())
