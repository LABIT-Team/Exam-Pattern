"""How often instructors changed AI labels. For Role 4, never shown to students."""
import json
from collections import Counter
from pathlib import Path

from analytics import published_questions


def label_report(questions, course_id):
    rows = [q for q in published_questions(questions, course_id) if "ai_topic_id" in q]
    changed = [q for q in rows if q["ai_topic_id"] != q["topic_id"]]
    wrong = Counter(q["ai_topic_id"] for q in changed)
    pairs = Counter((q["ai_topic_id"], q["topic_id"]) for q in changed)
    return {
        "reviewed": len(rows), "changed": len(changed),
        "change_rate": round(len(changed) / len(rows), 4) if rows else None,
        "per_ai_topic": [{"topic_id": t, "changed": wrong[t], "total": n}
                         for t, n in Counter(q["ai_topic_id"] for q in rows).items()],
        "most_confused": [{"ai": a, "instructor": b, "count": n} for (a, b), n in pairs.most_common(5)],
    }


if __name__ == "__main__":
    data = json.loads(Path(__file__).with_name("fixture.json").read_text())
    print(json.dumps(label_report(data["questions"], data["course_id"]), indent=2))
