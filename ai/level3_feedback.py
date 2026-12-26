"""E5 experimental feedback selection: simulated approvals, no persistence/training."""
from copy import deepcopy

from ai.benchmark_audit import FIXTURES, SUBDIR, verify_snapshot, canonical_hash, read
from ai.classifier import _validate_syllabus
from ai.feedback_memory import validate_memory, _duplicate, _similarity, MIN_SIMILARITY
from ai.level1_processing import screen_question
from ai.prompting import prepare_examples
from ai.retrieval import tokenize


def prepare_feedback(syllabus,memory):
    lock,values=verify_snapshot()
    if canonical_hash(syllabus)!=lock["files"]["syllabus.json"]:
        raise ValueError("Feedback restricted to exact frozen synthetic syllabus.")
    latest=validate_memory(memory,syllabus)
    protected=[]
    for name,data in values.items():
        if name.endswith("/pairs.json"):
            protected.extend(m for p in data["pairs"] for m in (p["a"],p["b"]))
        elif isinstance(data,dict):
            protected.extend(data.get("questions",data.get("cases",[])))
    for name in ("level2_development_probes.json","veritas_demo_responses.json"):
        data=read(FIXTURES/name)
        protected.extend(data.get("questions",data.get("cases",[])))
    def overlaps(prompt,id,paper):
        return any(id==r["id"] or (r.get("paper_id") is not None and paper==r["paper_id"])
                   or _duplicate(prompt,r["prompt"]) for r in protected)
    allowed=_validate_syllabus(syllabus)
    def select(q,base,candidates):
        if overlaps(q["prompt"],q["id"],q["paper_id"]):
            # Preserve E4 behavior on frozen benchmark; no feedback context.
            return prepare_examples(base,syllabus,allowed),{"selected":[],"status":"protected_case_feedback_disabled"}
        merged=deepcopy(base) if base is not None else {
            "is_mock":True,"course_id":syllabus["course_id"],"syllabus_version":syllabus["version"],"questions":[]}
        query=set(tokenize(q["prompt"]))
        eligible=[]
        excluded=[]
        for event in latest:
            terms=set(tokenize(event["prompt"]))
            score=_similarity(query,terms)
            reason=None
            if event["review_state"]!="approved":
                reason="latest_not_approved"
            elif screen_question(event["prompt"]):
                reason="suspicious_feedback"
            elif overlaps(event["prompt"],event["question_id"],event["source_paper_id"]):
                reason="protected_overlap"
            elif event["source_paper_id"]==q["paper_id"] or event["question_id"]==q["id"] or _duplicate(event["prompt"],q["prompt"]):
                reason="same_source_or_duplicate"
            elif event["reviewed_topic_id"] is not None and event["reviewed_topic_id"] not in candidates:
                reason="outside_candidates"
            elif len(query&terms)<2 or score<MIN_SIMILARITY:
                reason="low_similarity"
            if reason:
                excluded.append({"event_id":event["event_id"],"reason":reason})
            else:
                eligible.append((score,event))
        selected=[]
        for score,event in sorted(eligible,key=lambda p:(-p[0],p[1]["event_id"])):
            if len(selected)>=2 or len(merged["questions"])>=8:
                excluded.append({"event_id":event["event_id"],"reason":"context_budget"})
            elif any(_duplicate(event["prompt"],r["prompt"]) for r in merged["questions"]):
                excluded.append({"event_id":event["event_id"],"reason":"duplicate_context"})
            else:
                merged["questions"].append({"id":"DEV-"+event["event_id"],"prompt":event["prompt"],
                                              "expected_topic_id":event["reviewed_topic_id"]})
                selected.append({"event_id":event["event_id"],"revision":event["revision"],"similarity":round(score,6)})
        return (prepare_examples(merged,syllabus,allowed) if merged["questions"] else []),{
            "status":"simulated_review_context_only","memory_version":memory["memory_version"],
            "selected":selected,"excluded":excluded}
    return select
