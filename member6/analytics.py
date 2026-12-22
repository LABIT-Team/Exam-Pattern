"""Pure-Python reference for one current, authorized course snapshot."""
from collections import Counter

def summarize(snapshot):
    course_id = snapshot["course_id"]
    topics = {t["id"]: t["label"] for t in snapshot["topics"]}
    if len(topics) != len(snapshot["topics"]):
        raise ValueError("Duplicate syllabus topic IDs")

    papers = {}
    for p in snapshot["papers"]:
        row = (p["status"], p["year"])
        if p["id"] in papers and papers[p["id"]] != row:
            raise ValueError("Conflicting paper revisions")
        papers[p["id"]] = row
    published = {pid: year for pid, (status, year) in papers.items()
                 if status == "published"}

    unique = {}
    for q in snapshot["questions"]:
        if q["paper_id"] not in published:
            continue
        key = (q["paper_id"], q["question_id"])
        row = (q["topic_id"], q["page"], q["review_status"])
        if key in unique and unique[key] != row:
            raise ValueError("Conflicting question revisions")
        unique[key] = row

    groups = {topic_id: [] for topic_id in topics}
    for (pid, qid), (tid, page, state) in unique.items():
        if state != "approved":
            continue
        if tid not in groups:
            raise ValueError("Unknown approved topic")
        if type(page) is not int or page < 1:
            raise ValueError("Expected a one-based page number")
        groups[tid].append(dict(paper_id=pid, question_id=qid, page=page,
                                year=published[pid]))

    def by_year(values):
        counts = Counter(values)
        return [dict(year=y, count=counts[y]) for y in sorted(counts)]

    output = []
    for tid, label in topics.items():
        sources = sorted(groups[tid], key=lambda q: (
            q["year"], q["paper_id"], q["page"], q["question_id"]))
        years = [q["year"] for q in sources]
        output.append(dict(topic_id=tid, label=label,
                           question_count=len(sources),
                           paper_count=len({q["paper_id"] for q in sources}),
                           latest_year=max(years, default=None),
                           questions_by_year=by_year(years), sources=sources))

    return dict(course_id=course_id,
                published_paper_count=len(published),
                approved_question_count=sum(t["question_count"] for t in output),
                coverage=dict(observed=sum(t["question_count"] > 0 for t in output),
                              syllabus_total=len(topics)),
                papers_by_year=by_year(published.values()),
                topics=output)

