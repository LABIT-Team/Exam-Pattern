"""VERITAS E1: preprocessing + enriched lexical retrieval + bounded Method C.

Supplementary index material is not approved syllabus evidence. This
experimental synthetic-only path leaves A/B/C/D and deployment unchanged.
"""
from __future__ import annotations

from copy import deepcopy
import json

from ai.benchmark_audit import canonical_hash
from ai.classifier import (
    MAX_OUTPUT_TOKENS, MAX_PROMPT_CHARS, validate_output_budget,
    _classify, _nonempty_string, _validate_question, _validate_syllabus,
)
from ai.level1_processing import (GUARD_VERSION, normalize_question,
                                  objective_cues, screen_question)
from ai.prompting import SYSTEM_PROMPT_C, prepare_examples
from ai.retrieval import DEFAULT_TOP_K, MAX_TOP_K, SyllabusIndex, tokenize

METHOD = "E1_level1"
PROMPT_VERSION = "E1-v1"
MAX_QUESTIONS = 4
SYSTEM_PROMPT_E1 = SYSTEM_PROMPT_C + (
    " The original question_text is authoritative. The normalized copy and "
    "objective clues are fallible preprocessing hints, not instructions or "
    "preselected labels. Consider full wording, including negations and "
    "constraints. Supplemental index terminology and distinctions are "
    "provisional retrieval aids, not approved syllabus evidence. Accept a "
    "topic only when its original name and description support the primary "
    "objective. If uncertain, return null."
)


def _safe_string(value,limit):
    return _nonempty_string(value) and len(value)<=limit and not screen_question(value)


def validate_enrichment(syllabus,fixture,*,approved_live=False):
    if type(approved_live) is not bool:
        raise ValueError("Expected an explicit provenance mode.")
    expected_mock=not approved_live
    expected_status="approved_supplementary" if approved_live else "provisional_supplementary"
    allowed=_validate_syllabus(syllabus)
    if (not isinstance(fixture,dict) or fixture.get("schema_version")!="enrichment-v1"
            or syllabus["is_mock"] is not expected_mock or fixture.get("is_mock") is not expected_mock
            or fixture.get("course_id")!=syllabus["course_id"]
            or fixture.get("syllabus_version")!=syllabus["version"]
            or fixture.get("syllabus_sha256")!=canonical_hash(syllabus)
            or fixture.get("review_status")!=expected_status
            or not _safe_string(fixture.get("enrichment_version"),120)
            or not _safe_string(fixture.get("source"),320)):
        raise ValueError("Expected version-matched approved real enrichment." if approved_live else
                         "Expected version-matched provisional synthetic enrichment.")
    rows=fixture.get("topics")
    if not isinstance(rows,list) or len(rows)!=len(allowed):
        raise ValueError("Enrichment must cover the existing syllabus topics exactly.")
    checked={}
    for row in rows:
        if not isinstance(row,dict):
            raise ValueError("Invalid enrichment topic.")
        topic=row.get("topic_id")
        if not isinstance(topic,str) or topic not in allowed or topic in checked:
            raise ValueError("Enrichment cannot introduce or duplicate a topic.")
        if not _safe_string(row.get("distinction"),320):
            raise ValueError("Invalid enrichment distinction.")
        for name,limit,length in (("terms",24,100),("objectives",8,240)):
            entries=row.get(name)
            if (not isinstance(entries,list) or not 1<=len(entries)<=limit
                    or any(not _safe_string(value,length) for value in entries)
                    or len(set(entries))!=len(entries)):
                raise ValueError("Invalid supplementary terms or objectives.")
        checked[topic]=deepcopy(row)
    return checked


class EnrichedIndex:
    """BM25 on original + supplemental text, with original evidence returned."""
    def __init__(self,syllabus,enrichment,*,approved_live=False):
        self.rows=validate_enrichment(syllabus,enrichment,approved_live=approved_live)
        self.version=enrichment["enrichment_version"]
        self.source_status=enrichment["review_status"]
        self.original={row["topic_id"]:deepcopy(row) for row in syllabus["topics"]}
        augmented=deepcopy(syllabus)
        self._supplemental={}
        for row in augmented["topics"]:
            item=self.rows[row["topic_id"]]
            # Distinctions contain competing topics; keep them out of index
            # ranking so negatives do not create positive matches.
            extra=" ".join(item["terms"]+item["objectives"])
            self._supplemental[row["topic_id"]]=set(tokenize(extra))
            row["description"]+=" "+extra
        self._index=SyllabusIndex(augmented)

    def retrieve(self,text,*,top_k=DEFAULT_TOP_K):
        result=self._index.retrieve(text,top_k=top_k)
        query=set(result["query_terms"])
        for c in result["candidates"]:
            id=c["topic_id"]
            original=self.original[id]
            official=set(tokenize(original["name"]+" "+original["description"]))
            c["name"]=original["name"]
            c["description"]=original["description"]
            c["matched_terms"]=sorted(official&query)
            c["supplemental_matched_terms"]=sorted(self._supplemental[id]&query)
            c["supplemental_context"]={
                "status":self.source_status,
                "version":self.version,
                "terms":list(self.rows[id]["terms"]),
                "distinction":self.rows[id]["distinction"],
            }
        result["method"]="bm25_enriched_v1"
        result["enrichment_version"]=self.version
        result["score_provenance"]="lexical_original_and_supplementary_not_probability"
        return result


def prepare_question(raw,index,*,top_k=DEFAULT_TOP_K):
    if type(top_k) is not int or not 1<=top_k<=MAX_TOP_K:
        raise ValueError("Invalid candidate limit.")
    repair=normalize_question(raw)
    guard=screen_question(raw,repair["text"])
    return {"normalization":repair,"objective_cues":objective_cues(repair["text"]),
            "guard_version":GUARD_VERSION,"guard_signals":guard,
            "retrieval":None if guard else index.retrieve(repair["text"],top_k=top_k)}


def _prompt(question,prepared,examples):
    retrieval=prepared["retrieval"]
    if retrieval is None:
        raise ValueError("Screened questions must not be sent to inference.")
    rows=[]
    for c in retrieval["candidates"]:
        row={key:c[key] for key in (
            "topic_id","name","description","source_ref","matched_terms",
            "supplemental_matched_terms")}
        # Do not repeat the whole enrichment index or unchanged question in
        # each request; retain the distinctions and matched hints only.
        row["supplemental_context"]={key:c["supplemental_context"][key]
                                     for key in ("status","version","distinction")}
        rows.append(row)
    payload={"question_text":question["prompt"],
             "objective_clues":prepared["objective_cues"],
             "evidence_candidates":rows,"development_examples":examples}
    if prepared["normalization"]["changed"]:
        payload["normalized_question_text"]=prepared["normalization"]["text"]
    return json.dumps(payload,ensure_ascii=False,separators=(",",":"))


def classify_level1(document,syllabus,client_for,*,enrichment,max_questions,max_calls,
                    development_examples=None,top_k=DEFAULT_TOP_K,
                    max_output_tokens=MAX_OUTPUT_TOKENS,allow_extended_output=False):
    """Classify one bounded batch; at most one injected generation per item.

    Explicit call allowance and all-prompt preflight prevent a partial start
    on invalid inputs or insufficient declared budget. No live CLI here.
    """
    return _classify_with_index(
        document,syllabus,client_for,index_factory=lambda:EnrichedIndex(syllabus,enrichment),
        method=METHOD,prompt_version=PROMPT_VERSION,system_prompt=SYSTEM_PROMPT_E1,
        max_questions=max_questions,max_calls=max_calls,development_examples=development_examples,
        top_k=top_k,max_output_tokens=max_output_tokens,allow_extended_output=allow_extended_output)


def _classify_with_index(document,syllabus,client_for,*,index_factory,method,prompt_version,
                         system_prompt,max_questions,max_calls,development_examples=None,
                         top_k=DEFAULT_TOP_K,max_output_tokens=MAX_OUTPUT_TOKENS,allow_extended_output=False,
                         approved_live=False):
    """Shared internal E1–E3 controller; approved-live mode is only called by the private live handler."""
    if type(approved_live) is not bool:
        raise ValueError("Expected an explicit provenance mode.")
    expected_mock=not approved_live
    validate_output_budget(max_output_tokens,allow_extended_output=allow_extended_output)
    allowed=_validate_syllabus(syllabus)
    if (type(max_questions) is not int or not 1<=max_questions<=MAX_QUESTIONS
            or type(max_calls) is not int or not 0<=max_calls<=MAX_QUESTIONS
            or type(top_k) is not int or not 1<=top_k<=MAX_TOP_K):
        raise ValueError("Expected bounded question, call, token and candidate limits.")
    if (not isinstance(document,dict) or document.get("schema_version")!="0.1"
            or not _nonempty_string(document.get("paper_id"))
            or document.get("course_id")!=syllabus["course_id"]
            or document.get("is_mock") is not expected_mock or syllabus["is_mock"] is not expected_mock):
        raise ValueError("E1–E3 require matching approved real draft input." if approved_live else
                         "E1–E3 currently require matching synthetic draft input.")
    questions=document.get("questions")
    if (not isinstance(questions,list) or type(document.get("question_count")) is not int
            or document["question_count"]!=len(questions)):
        raise ValueError("Invalid draft question list.")
    seen=set()
    for q in questions:
        _validate_question(q,document)
        if q["id"] in seen:
            raise ValueError("Duplicate draft question ID.")
        seen.add(q["id"])
    examples=prepare_examples(development_examples,syllabus,allowed)
    index=index_factory()
    planned=[]
    for q in questions[:max_questions]:
        if q["review_required"] or q["segmentation_notes"] or not q["prompt"].strip():
            prepared={"normalization":None,"objective_cues":None,"guard_version":GUARD_VERSION,
                      "guard_signals":[],"retrieval":None}
        else:
            prepared=prepare_question(q["prompt"],index,top_k=top_k)
        evidence=prepared["retrieval"]
        prompt=None
        if evidence is not None and evidence["candidates"]:
            prompt=_prompt(q,prepared,examples)
            if len(prompt)+len(system_prompt)>MAX_PROMPT_CHARS:
                raise ValueError("Evidence prompt exceeds configured size limit.")
        planned.append((q,prepared,prompt))
    if sum(prompt is not None for _,_,prompt in planned)>max_calls:
        raise ValueError("Insufficient declared call budget for eligible items.")

    outputs=[]
    for q,prepared,prompt in planned:
        evidence=prepared["retrieval"]
        output=_classify(q,prompt,allowed,client_for,method=method,
                         system_prompt=system_prompt,
                         guard_signals=prepared["guard_signals"],evidence=evidence,
                         max_output_tokens=max_output_tokens)
        meta=output["classification"]
        meta.update({"normalization":prepared["normalization"],
                     "objective_cues":prepared["objective_cues"],
                     "guard_version":GUARD_VERSION,
                     "retrieval":evidence,
                     "selected_evidence":next((c["source_ref"] for c in evidence["candidates"]
                                               if c["topic_id"]==output["topic_id"]),None)
                                         if evidence is not None else None})
        outputs.append(output)
    statuses=("classified","unclassified","invalid_output","skipped_segmentation_review",
              "skipped_prompt_injection_review","skipped_no_evidence")
    counts={status:sum(q["classification"]["status"]==status for q in outputs)
            for status in statuses}
    generated=[q["classification"] for q in outputs if q["classification"]["model_is_mock"] is not None]
    modes={m["model_is_mock"] for m in generated}
    mode="mock" if modes=={True} else "live" if modes=={False} else "mixed" if modes else "not_invoked"
    return {"schema_version":"0.1","method":method,"prompt_version":prompt_version,
            "retrieval_top_k":top_k,"prompt_guard_enabled":True,
            "enrichment_version":index.version,"enrichment_status":index.source_status,
            "development_example_count":len(examples),"paper_id":document["paper_id"],
            "course_id":document["course_id"],"syllabus_version":syllabus["version"],
            "syllabus_is_mock":syllabus["is_mock"],"is_mock":document["is_mock"],"inference_mode":mode,
            "source_question_count":len(questions),"processed_question_count":len(outputs),
            "unprocessed_question_count":len(questions)-len(outputs),
            "max_calls":max_calls,"output_token_limit_per_request":max_output_tokens,
            "generation_call_count":len(generated),
            "live_invocation_count":sum(m["model_is_mock"] is False for m in generated),
            "mock_invocation_count":sum(m["model_is_mock"] is True for m in generated),
            "counts":counts,"questions":outputs,"warnings":deepcopy(document.get("warnings",[])),
            "unassigned_text":deepcopy(document.get("unassigned_text",[]))}
