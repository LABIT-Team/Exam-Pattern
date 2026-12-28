"""Repeatable pilot seed data for ExamPattern AI.

Uses existing repository/service architecture with injected in-memory tables.
No real AWS credentials or AWS resources are required.
"""

from copy import deepcopy

from services.courses_service import create_course
from services.memberships_service import create_membership
from services.papers_service import create_paper
from services.processing_jobs_service import create_processing_job
from services.questions_service import (
    create_question,
    list_published_questions_for_paper,
    publish_question_persisted,
    set_question_topic_checked,
)
from services.syllabi_service import create_syllabus, update_syllabus_status
from services.syllabus_topics_service import create_topic


COURSE = {
    "id": "C001",
    "name": "Software Engineering",
    "description": "Pilot course for ExamPattern AI",
}

MEMBERSHIPS = [
    {"course_id": "C001", "user_id": "U_INSTRUCTOR_001", "role": "instructor"},
    {"course_id": "C001", "user_id": "U_STUDENT_001", "role": "student"},
]

SYLLABUS = {
    "id": "SYL001",
    "course_id": "C001",
    "name": "Software Engineering Syllabus (2025)",
    "status": "draft",
}

SYLLABUS_TOPICS = [
    {
        "id": "T001",
        "syllabus_id": "SYL001",
        "name": "Software Testing Fundamentals",
        "description": "Testing principles, coverage, and test design.",
    },
    {
        "id": "T002",
        "syllabus_id": "SYL001",
        "name": "Requirements Engineering",
        "description": "Elicitation, specification, and validation of requirements.",
    },
    {
        "id": "T003",
        "syllabus_id": "SYL001",
        "name": "Software Design Patterns",
        "description": "Common design patterns and their applications.",
    },
]

PAPER = {
    "id": "P001",
    "course_id": "C001",
    "filename": "SE_midterm_2025.pdf",
    "status": "uploaded",
    "course_code": "SE",
}

PROCESSING_JOBS = [
    {
        "id": "J001",
        "paper_id": "P001",
        "job_type": "pdf_extraction",
        "status": "completed",
    },
    {
        "id": "J002",
        "paper_id": "P001",
        "job_type": "ai_classification",
        "status": "completed",
    },
    {
        "id": "J003",
        "paper_id": "P001",
        "job_type": "ai_classification",
        "status": "pending",
    },
]

# Questions include draft and published; topic IDs reference approved syllabus topics.
QUESTIONS = [
    {
        "id": "Q001",
        "paper_id": "P001",
        "prompt": "Explain the role of test coverage in software quality assurance.",
        "status": "draft",
        "topic_id": None,
    },
    {
        "id": "Q002",
        "paper_id": "P001",
        "prompt": "Define functional and non-functional requirements with one example each.",
        "status": "draft",
        "topic_id": None,
    },
    {
        "id": "Q003",
        "paper_id": "P001",
        "prompt": "Describe the Observer design pattern and a practical use case.",
        "status": "draft",
        "topic_id": None,
    },
    {
        "id": "Q004",
        "paper_id": "P001",
        "prompt": "What is regression testing and when should it be performed?",
        "status": "draft",
        "topic_id": None,
    },
]

# Questions to classify with approved syllabus topics (after syllabus is approved).
QUESTION_TOPIC_ASSIGNMENTS = [
    ("Q001", "T001"),
    ("Q002", "T002"),
    ("Q003", "T003"),
    # Q004 intentionally left unclassified (topic_id None).
]

# Only draft questions that are reviewed/published by an instructor/admin.
QUESTIONS_TO_PUBLISH = ["Q002", "Q003"]

INSTRUCTOR_ACTOR = {"user_id": "U_INSTRUCTOR_001", "role": "instructor"}


class InMemoryTable:
    """Minimal in-memory DynamoDB-like table for local seed/tests (no AWS)."""

    def __init__(self, key_names):
        self.key_names = tuple(key_names)
        self.items = {}

    def _key(self, key):
        return tuple(key[name] for name in self.key_names)

    def put_item(self, Item, ConditionExpression=None, **kwargs):
        if ConditionExpression:
            # Supports attribute_not_exists checks used by repositories.
            parts = [p.strip() for p in ConditionExpression.split("AND")]
            for part in parts:
                if part.startswith("attribute_not_exists(") and part.endswith(")"):
                    attr = part[len("attribute_not_exists("):-1]
                    if attr in self.key_names and self._key(Item) in self.items:
                        class ConditionalCheckFailedException(Exception):
                            def __init__(self):
                                self.response = {
                                    "Error": {"Code": "ConditionalCheckFailedException"}
                                }

                        raise ConditionalCheckFailedException()
        self.items[self._key(Item)] = dict(Item)

    def get_item(self, Key):
        item = self.items.get(self._key(Key))
        return {"Item": dict(item)} if item else {}

    def scan(self, **kwargs):
        return {"Items": [dict(item) for item in self.items.values()]}

    def update_item(self, Key, UpdateExpression, ExpressionAttributeValues, ExpressionAttributeNames=None, ConditionExpression=None, **kwargs):
        key = self._key(Key)
        if ConditionExpression:
            if ConditionExpression.startswith("attribute_exists(") and ConditionExpression.endswith(")"):
                attr = ConditionExpression[len("attribute_exists("):-1]
                if attr in self.key_names and key not in self.items:
                    class ConditionalCheckFailedException(Exception):
                        def __init__(self):
                            self.response = {"Error": {"Code": "ConditionalCheckFailedException"}}

                    raise ConditionalCheckFailedException()
            else:
                raise NotImplementedError(f"Unsupported condition: {ConditionExpression}")
        if key not in self.items:
            raise KeyError("Item not found")
        item = self.items[key]
        names = ExpressionAttributeNames or {}
        if UpdateExpression.startswith("SET "):
            for assignment in UpdateExpression[len("SET "):].split(","):
                left, right = [part.strip() for part in assignment.split("=", 1)]
                item[names.get(left, left)] = ExpressionAttributeValues[right]
        self.items[key] = item
        return {"Attributes": dict(item)}


def build_pilot_tables():
    """Create fresh in-memory tables for local pilot seeding/testing."""
    return {
        "courses": InMemoryTable(["id"]),
        "memberships": InMemoryTable(["course_id", "user_id"]),
        "syllabi": InMemoryTable(["id"]),
        "syllabus_topics": InMemoryTable(["id"]),
        "papers": InMemoryTable(["id"]),
        "questions": InMemoryTable(["id"]),
        "processing_jobs": InMemoryTable(["id"]),
    }


def seed_pilot_data(tables):
    """Seed pilot data into injected tables using existing services.

    Repeatable when called against fresh tables. Does not contact AWS.
    """
    create_course(deepcopy(COURSE), table=tables["courses"])

    for membership in MEMBERSHIPS:
        create_membership(deepcopy(membership), table=tables["memberships"])

    create_syllabus(deepcopy(SYLLABUS), table=tables["syllabi"])
    for topic in SYLLABUS_TOPICS:
        create_topic(deepcopy(topic), table=tables["syllabus_topics"])

    # Approve syllabus so topics become valid for classification (business rule).
    update_syllabus_status(SYLLABUS["id"], "approved", table=tables["syllabi"])

    create_paper(deepcopy(PAPER), table=tables["papers"])

    for job in PROCESSING_JOBS:
        create_processing_job(deepcopy(job), table=tables["processing_jobs"])

    for question in QUESTIONS:
        create_question(deepcopy(question), table=tables["questions"])

    for question_id, topic_id in QUESTION_TOPIC_ASSIGNMENTS:
        set_question_topic_checked(
            question_id,
            topic_id,
            questions_table=tables["questions"],
            topics_table=tables["syllabus_topics"],
            syllabi_table=tables["syllabi"],
        )

    for question_id in QUESTIONS_TO_PUBLISH:
        publish_question_persisted(
            question_id,
            INSTRUCTOR_ACTOR,
            questions_table=tables["questions"],
            memberships_table=tables["memberships"],
        )

    return tables


def get_pilot_summary(tables):
    """Return a small summary useful for local verification."""
    published = list_published_questions_for_paper(PAPER["id"], table=tables["questions"])
    return {
        "course_id": COURSE["id"],
        "syllabus_id": SYLLABUS["id"],
        "syllabus_status": "approved",
        "topic_ids": [t["id"] for t in SYLLABUS_TOPICS],
        "paper_id": PAPER["id"],
        "question_ids": [q["id"] for q in QUESTIONS],
        "published_question_ids": [q["id"] for q in published],
        "draft_question_ids": [
            q["id"] for q in QUESTIONS if q["id"] not in set(QUESTIONS_TO_PUBLISH)
        ],
        "processing_job_ids": [j["id"] for j in PROCESSING_JOBS],
    }
