"""Score externally supplied paired predictions; never invoke a model.
Both members must be correctly labeled; equal wrong labels are not success.
"""
from ai.benchmark_audit import canonical_hash


def score_pairs(pairs,predictions,allowed_ids):
    if not isinstance(pairs,list) or not pairs or not isinstance(predictions,dict):
        raise ValueError("Expected pairs and a complete prediction mapping.")
    ids=set()
    counts={k:{"pairs":0,"both_correct":0,"relationship_preserved":0,"both_non_null":0} for k in ("invariant","switch")}
    for pair in pairs:
        kind=pair["kind"]
        if kind not in counts:
            raise ValueError("Invalid pair type.")
        a,b=pair["a"],pair["b"]
        for item in (a,b):
            if item["id"] in ids or item["expected_topic_id"] not in allowed_ids or item["id"] not in predictions:
                raise ValueError("Missing, duplicate or invalid pair member.")
            ids.add(item["id"])
        expected=(a["expected_topic_id"],b["expected_topic_id"])
        if (expected[0]==expected[1])!=(kind=="invariant"):
            raise ValueError("Pair targets contradict declared relationship.")
        actual=(predictions[a["id"]],predictions[b["id"]])
        if any(x is not None and (not isinstance(x,str) or x not in allowed_ids) for x in actual):
            raise ValueError("Invalid prediction topic.")
        row=counts[kind]
        row["pairs"]+=1
        row["both_correct"]+=actual==expected
        if all(x is not None for x in actual):
            row["both_non_null"]+=1
            row["relationship_preserved"]+=((actual[0]==actual[1])==(kind=="invariant"))
    if ids!=set(predictions):
        raise ValueError("Unexpected prediction IDs.")
    return {"pair_fingerprint":canonical_hash(pairs),"metrics":counts,
            "limitations":"Paired behavioral tests; no formal causal proof. Relationship alone does not imply accuracy."}
