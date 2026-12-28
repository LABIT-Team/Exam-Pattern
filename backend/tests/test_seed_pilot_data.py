from seed.pilot_data import (
    COURSE,
    MEMBERSHIPS,
    PAPER,
    PROCESSING_JOBS,
    QUESTION_TOPIC_ASSIGNMENTS,
    QUESTIONS,
    QUESTIONS_TO_PUBLISH,
    SYLLABUS,
    SYLLABUS_TOPICS,
    build_pilot_tables,
    get_pilot_summary,
    seed_pilot_data,
)
from services.questions_service import list_published_questions_for_paper
from services.syllabus_topics_service import get_topic_for_classification


def test_seed_pilot_data_builds_consistent_dataset():
    tables = build_pilot_tables()

    seed_pilot_data(tables)
    summary = get_pilot_summary(tables)

    assert summary["course_id"] == COURSE["id"]
    assert summary["paper_id"] == PAPER["id"]
    assert summary["syllabus_id"] == SYLLABUS["id"]
    assert summary["syllabus_status"] == "approved"

    # Relationships are consistent.
    assert all(m["course_id"] == COURSE["id"] for m in MEMBERSHIPS)
    assert all(t["syllabus_id"] == SYLLABUS["id"] for t in SYLLABUS_TOPICS)
    assert PAPER["course_id"] == COURSE["id"]
    assert all(q["paper_id"] == PAPER["id"] for q in QUESTIONS)
    assert all(j["paper_id"] == PAPER["id"] for j in PROCESSING_JOBS)

    # Approved syllabus topics exist and are valid for classification.
    assert summary["topic_ids"] == [t["id"] for t in SYLLABUS_TOPICS]
    for topic in SYLLABUS_TOPICS:
        resolved = get_topic_for_classification(
            topic["id"],
            topics_table=tables["syllabus_topics"],
            syllabi_table=tables["syllabi"],
        )
        assert resolved["syllabus_id"] == SYLLABUS["id"]

    # Questions are classified using approved syllabus topics.
    assignment_topic_ids = {topic_id for _, topic_id in QUESTION_TOPIC_ASSIGNMENTS}
    assert assignment_topic_ids.issubset(set(summary["topic_ids"]))

    # Both draft and published questions exist.
    published = list_published_questions_for_paper(PAPER["id"], table=tables["questions"])
    published_ids = {q["id"] for q in published}
    assert published_ids == set(QUESTIONS_TO_PUBLISH)
    assert len(published_ids) > 0
    draft_ids = {q["id"] for q in QUESTIONS} - published_ids
    assert draft_ids == {"Q001", "Q004"}

    # Student-facing examples contain only published questions.
    assert all(q["status"] == "published" for q in published)
    assert all(q["paper_id"] == PAPER["id"] for q in published)

    # Processing jobs have representative statuses (no transitions enforced).
    statuses = {j["status"] for j in PROCESSING_JOBS}
    assert statuses == {"completed", "pending"}


def test_seed_pilot_data_is_repeatable_on_fresh_tables():
    tables1 = build_pilot_tables()
    tables2 = build_pilot_tables()

    seed_pilot_data(tables1)
    seed_pilot_data(tables2)

    assert get_pilot_summary(tables1) == get_pilot_summary(tables2)
