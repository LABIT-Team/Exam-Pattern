"""Reads one course from the backend's DynamoDB tables (names match backend/src)."""
import os

TABLES = {"memberships": "MEMBERSHIPS_TABLE", "papers": "PAPERS_TABLE",
          "questions": "QUESTIONS_TABLE", "syllabi": "SYLLABI_TABLE",
          "syllabus_topics": "SYLLABUS_TOPICS_TABLE"}


class DataConflict(ValueError):
    pass


def aws_tables():
    import boto3  # provided by the Lambda runtime
    resource = boto3.resource("dynamodb")
    return {name: resource.Table(os.environ[var]) for name, var in TABLES.items()}


def _scan(table):
    response = table.scan()
    items = list(response.get("Items", []))
    while "LastEvaluatedKey" in response:
        response = table.scan(ExclusiveStartKey=response["LastEvaluatedKey"])
        items += response.get("Items", [])
    return items


def is_member(tables, course_id, user_id):
    key = {"course_id": course_id, "user_id": user_id}
    return "Item" in tables["memberships"].get_item(Key=key)


def _number(value):
    return None if value is None else int(value)  # DynamoDB returns Decimal


def load_course(tables, course_id):
    """Each syllabus record is one version, so exactly one may be approved."""
    approved = [s for s in _scan(tables["syllabi"])
                if s.get("course_id") == course_id and s.get("status") == "approved"]
    if len(approved) != 1:
        raise DataConflict("Course needs exactly one approved syllabus")
    syllabus = approved[0]
    version = syllabus.get("version", syllabus["id"])
    topics = sorted(({"id": t["id"], "label": t["name"]} for t in _scan(tables["syllabus_topics"])
                     if t.get("syllabus_id") == syllabus["id"]), key=lambda t: t["id"])
    papers = {p["id"]: p for p in _scan(tables["papers"]) if p.get("course_id") == course_id}
    questions = []
    missing_version = 0
    for q in _scan(tables["questions"]):
        paper = papers.get(q.get("paper_id"))
        if paper is None or q.get("status") != "published":
            continue
        if not q.get("syllabus_version"):
            missing_version += 1  # never guess which syllabus labelled it
            continue
        if q["syllabus_version"] != version:
            raise DataConflict("Question was labelled with a different syllabus version")
        pages = q.get("source_pages") or []  # AI records list every page used
        page = q.get("page", min(pages) if pages else None)
        row = {"course_id": course_id, "paper_id": paper["id"], "question_id": q["id"],
               "topic_id": q.get("topic_id"), "status": "published",
               "year": _number(paper.get("year")), "page": _number(page)}
        if "ai_topic_id" in q:
            row["ai_topic_id"] = q["ai_topic_id"]
        questions.append(row)
    return {"syllabus": {"status": "approved", "version": version, "topics": topics},
            "questions": questions, "missing_version_count": missing_version}
