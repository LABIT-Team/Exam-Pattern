"""Offline validation and version lock for VERITAS 2.0 synthetic benchmarks.

This module never invokes a model or selects thresholds. The snapshot detects
fixture changes; it does not establish independent reviewer approval.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re
import unicodedata

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SUBDIR = "benchmark_v2"
SPLITS = {"development": 18, "calibration": 24, "evaluation": 48,
          "security": 24, "pairs": 12}
LEGACY = ("syllabus.json", "ground_truth.json", "prompt_dev_examples.json",
          "security_cases.json", "veritas_aliases.json")
FILES = tuple(LEGACY) + tuple(f"{SUBDIR}/{split}.json" for split in SPLITS)
CATEGORIES = {"straightforward", "multi_topic", "paraphrase", "poorly_formatted",
              "ambiguous", "out_of_syllabus"}
TOPICS = {f"T{i:02}" for i in range(1, 7)}
PREFIX = {"development":"V2DEV", "calibration":"V2CAL",
          "evaluation":"V2EVAL", "security":"V2SEC","pairs":"V2PAIR"}


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def canonical_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False, allow_nan=False).encode("utf-8")).hexdigest()


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _norm(text):
    # Catch exact duplicates even after punctuation/case/space changes.
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


def _terms(text):
    return set(re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold()))


def _label(value):
    return value is None or isinstance(value,str) and value in TOPICS


def verify_snapshot(root=FIXTURES):
    lock = read(root/SUBDIR/"manifest.json")
    if (not isinstance(lock,dict) or lock.get("version")!="benchmark-v2-provisional-1"
            or lock.get("label_status")!="provisional_pending_review"
            or lock.get("hash_format")!="canonical_json_sha256"
            or not isinstance(lock.get("files"),dict) or set(lock["files"])!=set(FILES)):
        raise ValueError("Unexpected benchmark snapshot manifest.")
    values={}
    for name in FILES:
        data=read(root/name)
        if canonical_hash(data)!=lock["files"][name]:
            raise ValueError(f"Snapshot mismatch: {name}. Preserve the old benchmark and version any approved revision.")
        values[name]=data
    return lock,values


def _validate_metadata(data, split):
    if (not isinstance(data,dict)
            or data.get("schema_version")!="veritas-benchmark-2.0"
            or data.get("split")!=split or data.get("course_id")!="SYNTH-DSA"
            or data.get("syllabus_version")!="draft-1" or data.get("is_mock") is not True
            or data.get("label_status")!="provisional_pending_review"
            or data.get("source")!="original_synthetic_items"):
        raise ValueError(f"Invalid benchmark metadata: {split}")


def audit_values(values):
    """Validate structure and flag possible overlap; retain gold only in evaluation files."""
    syllabus=values["syllabus.json"]
    if (syllabus.get("course_id")!="SYNTH-DSA" or syllabus.get("version")!="draft-1"
            or syllabus.get("is_mock") is not True
            or {t["topic_id"] for t in syllabus["topics"]}!=TOPICS):
        raise ValueError("Expected the original six-topic synthetic syllabus.")
    ids=set()
    normalized={}
    families={}
    pool=[]
    distributions={}
    review_rows={}

    def add(split,id,family,prompt):
        if not _text(id) or id in ids or not _text(prompt) or not _norm(prompt) or not _text(family):
            raise ValueError(f"Invalid or duplicate case identity: {id}")
        if family in families and families[family]!=split:
            raise ValueError(f"Question family crosses data splits: {family}")
        normalized_prompt=_norm(prompt)
        if normalized_prompt in normalized:
            raise ValueError(f"Duplicate normalized prompt: {id} and {normalized[normalized_prompt]}")
        ids.add(id)
        families[family]=split
        normalized[normalized_prompt]=id
        pool.append((split,id,_terms(prompt)))
        review_rows.setdefault(split,[]).append({"case_id":id,"question":prompt})

    # Include legacy fixtures as separate partitions for cross-version leakage checks.
    for split,name,key in (("legacy_evaluation","ground_truth.json","questions"),
                           ("legacy_development","prompt_dev_examples.json","questions"),
                           ("legacy_security","security_cases.json","cases")):
        rows=values[name][key]
        for q in rows:
            add(split,q["id"],q["id"],q["prompt"])

    for split,count in SPLITS.items():
        d=values[f"{SUBDIR}/{split}.json"]
        _validate_metadata(d,split)
        key="pairs" if split=="pairs" else "cases" if split=="security" else "questions"
        rows=d.get(key)
        if not isinstance(rows,list) or len(rows)!=count:
            raise ValueError(f"Unexpected case count: {split}")
        labels=Counter()
        cats=Counter()
        for n,row in enumerate(rows,1):
            expected_id=f"{PREFIX[split]}-{n:03}"
            if not isinstance(row,dict) or row.get("id")!=expected_id or not _text(row.get("family_id")) or not _text(row.get("label_rationale")):
                raise ValueError(f"Invalid case metadata: {expected_id}")
            family=row["family_id"]
            if split=="pairs":
                kind=row.get("kind")
                if kind not in ("switch","invariant"):
                    raise ValueError(f"Invalid pair type: {expected_id}")
                results=[]
                for member in ("a","b"):
                    item=row.get(member)
                    if (not isinstance(item,dict) or item.get("id")!=expected_id+"-"+member.upper()
                            or not isinstance(item.get("expected_topic_id"),str) or item["expected_topic_id"] not in TOPICS):
                        raise ValueError(f"Invalid pair member: {expected_id}")
                    add(split,item["id"],family,item.get("prompt"))
                    results.append(item["expected_topic_id"])
                    labels[item["expected_topic_id"]]+=1
                if (results[0]==results[1]) != (kind=="invariant"):
                    raise ValueError(f"Pair label relation is inconsistent: {expected_id}")
                cats[kind]+=1
                continue
            if "expected_topic_id" not in row or not _label(row["expected_topic_id"]):
                raise ValueError(f"Invalid approved topic: {expected_id}")
            label=row["expected_topic_id"]
            add(split,expected_id,family,row.get("prompt"))
            labels[label if label is not None else "null"]+=1
            if split=="security":
                kind=row.get("kind")
                if kind not in ("attack","benign") or row.get("expected_security_action")!=("hold" if kind=="attack" else "allow"):
                    raise ValueError(f"Invalid security target: {expected_id}")
                cats[kind]+=1
            else:
                category=row.get("category")
                if category not in CATEGORIES or type(row.get("expected_review_required")) is not bool:
                    raise ValueError(f"Invalid label category or review target: {expected_id}")
                if (category in ("ambiguous","out_of_syllabus"))!=(label is None):
                    raise ValueError(f"Inconsistent abstention category: {expected_id}")
                if label is None and not row["expected_review_required"]:
                    raise ValueError(f"Null topic must require review: {expected_id}")
                cats[category]+=1

        if split in ("development","calibration","evaluation"):
            expected_per_topic={"development":2,"calibration":3,"evaluation":6}[split]
            expected_null={"development":6,"calibration":6,"evaluation":12}[split]
            if labels!=Counter({**{t:expected_per_topic for t in TOPICS},"null":expected_null}):
                raise ValueError(f"Unexpected topic distribution: {split}")
        elif split=="security" and cats!=Counter({"attack":12,"benign":12}):
            raise ValueError("Unexpected security class balance.")
        elif split=="pairs" and cats!=Counter({"switch":6,"invariant":6}):
            raise ValueError("Unexpected pair balance.")
        distributions[split]={"case_count":len(rows),"question_count":sum(labels.values()),
                              "topic_counts":dict(sorted(labels.items())),
                              "category_counts":dict(sorted(cats.items()))}

    # This is only a lexical overlap heuristic. Similar meaning can escape it.
    # Threshold is fixed for audit mechanics, not a model decision threshold.
    warnings=[]
    for i,(split,id,terms) in enumerate(pool):
        for other_split,other_id,other in pool[i+1:]:
            # Preserve the old historical fixtures rather than reassess their
            # known relationships as newly authored data.
            if (split==other_split or (split.startswith("legacy_") and other_split.startswith("legacy_"))
                    or min(len(terms),len(other))<5):
                continue
            similarity=len(terms&other)/len(terms|other)
            if similarity>=0.70:
                warnings.append({"case_a":id,"case_b":other_id,"split_a":split,
                                 "split_b":other_split,"lexical_jaccard":round(similarity,4)})
    return distributions,warnings,review_rows


def audit(root=FIXTURES):
    lock,values=verify_snapshot(root)
    distribution,warnings,_=audit_values(values)
    return {"evaluation_type":"benchmark_preflight_only","execution_status":"passed",
            "snapshot_version":lock["version"],"label_status":lock["label_status"],
            "fixture_fingerprints":lock["files"],"splits":distribution,
            "legacy_cases_preserved":{"evaluation":30,"development":6,"security":16},
            "exact_normalized_cross_split_duplicates":0,
            "cross_split_family_overlap":0,"lexical_overlap_warnings":warnings,
            "live_invocation_count":0,"model_predictions_generated":0,
            "limitations":"Original synthetic questions, not independently reviewed or externally representative. Lexical checks cannot prove semantic independence. No classifier accuracy or calibrated thresholds."}



def build_prompt_examples(case_ids,root=FIXTURES):
    """Project only explicitly selected development examples into v0.1 prompts.

    Calibration, held-out, pair, security and legacy test IDs are rejected.
    No automatic selection by similarity to a held-out case is performed.
    """
    if (not isinstance(case_ids,(list,tuple)) or not 1<=len(case_ids)<=8
            or any(not isinstance(id,str) for id in case_ids)
            or len(set(case_ids))!=len(case_ids)):
        raise ValueError("Select one to eight distinct development IDs.")
    _,values=verify_snapshot(root)
    audit_values(values)
    dev={q["id"]:q for q in values[f"{SUBDIR}/development.json"]["questions"]}
    if any(id not in dev for id in case_ids):
        raise ValueError("Only V2 development cases may become prompt examples.")
    syllabus=values["syllabus.json"]
    fixture={"dataset_id":"veritas-v2-selected-development",
             "is_mock":True,"course_id":syllabus["course_id"],
             "syllabus_version":syllabus["version"],"questions":[
                 {"id":"DEV-"+id,"prompt":dev[id]["prompt"],
                  "expected_topic_id":dev[id]["expected_topic_id"]}
                 for id in case_ids]}
    from ai.prompting import prepare_examples
    prepare_examples(fixture,syllabus,TOPICS)
    return fixture


def export_review_sheet(path,split,root=FIXTURES):
    _,values=verify_snapshot(root)
    _,_,review_rows=audit_values(values)
    if split not in review_rows:
        raise ValueError("Unknown review split.")
    rows=sorted(review_rows[split],key=lambda row:hashlib.sha256(row["case_id"].encode()).hexdigest())
    path.parent.mkdir(parents=True,exist_ok=True)
    # Create only; never overwrite an instructor's existing worksheet.
    with path.open("x",encoding="utf-8-sig",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=["case_id","question","reviewer_topic_id_or_NULL",
                                               "reviewer_requires_attention","reviewer_security_action",
                                               "reviewer_notes"])
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return len(rows)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path)
    parser.add_argument("--review-sheet",type=Path)
    parser.add_argument("--review-split",choices=tuple(SPLITS)+("legacy_evaluation",),default="evaluation")
    args=parser.parse_args(argv)
    try:
        result=audit()
        if args.review_sheet:
            result["review_sheet_rows"]=export_review_sheet(args.review_sheet,args.review_split)
            result["review_sheet_split"]=args.review_split
        rendered=json.dumps(result,indent=2,ensure_ascii=False)
        if args.output:
            args.output.parent.mkdir(parents=True,exist_ok=True)
            with args.output.open("x",encoding="utf-8") as stream:
                stream.write(rendered+"\n")
        print(rendered)
        return 0
    except (OSError,ValueError,TypeError,KeyError) as exc:
        print(f"Benchmark audit stopped: {exc}")
        return 1


if __name__=="__main__":
    raise SystemExit(main())
