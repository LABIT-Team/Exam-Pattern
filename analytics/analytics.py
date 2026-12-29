"""Historical counts over published questions. No predictions."""
from collections import Counter


def published_questions(questions, course_id):
    """Published, de-duplicated questions for one course."""
    unique = {}
    for q in questions:
        if q.get("course_id") != course_id or q.get("review_status", q.get("status")) != "published":
            continue
        key = (q["paper_id"], q["question_id"])
        if key in unique and unique[key] != q:
            raise ValueError(f"Conflicting copies of question {key}")
        unique[key] = q
    return list(unique.values())


def _share(part, total):
    return round(part / total, 4) if total else None


def summarize(questions, topics, course_id, year=None, recent_years=3):
    every = published_questions(questions, course_id)
    years = sorted({q["year"] for q in every if q.get("year") is not None})
    recent = years[-recent_years:]
    rows = [q for q in every if year is None or q.get("year") == year]
    labels = {t["id"]: t["label"] for t in topics}
    if any(q["topic_id"] is not None and q["topic_id"] not in labels for q in rows):
        raise ValueError("Published question has a topic outside the syllabus")
    papers = {q["paper_id"] for q in rows}
    out = []
    for tid, label in labels.items():
        mine = sorted((q for q in rows if q["topic_id"] == tid),
                      key=lambda q: (q.get("year") or 0, q["paper_id"], q.get("page") or 0, q["question_id"]))
        in_papers = len({q["paper_id"] for q in mine})
        out.append({
            "topic_id": tid, "label": label,
            "question_count": len(mine), "question_share": _share(len(mine), len(rows)),
            "paper_count": in_papers, "paper_share": _share(in_papers, len(papers)),
            "recent_count": sum(q.get("year") in recent for q in mine),
            "sources": [{k: q.get(k) for k in ("paper_id", "question_id", "page", "year")} for q in mine],
        })
    observed = sum(t["question_count"] > 0 for t in out)
    return {
        "course_id": course_id, "year": year, "available_years": years,
        "recent_years": recent, "paper_total": len(papers), "question_total": len(rows),
        "missing_year_count": sum(q.get("year") is None for q in rows),
        "unclassified_count": sum(q["topic_id"] is None for q in rows),
        "coverage": {"observed": observed, "total": len(labels), "share": _share(observed, len(labels))},
        "topics": out,
    }
