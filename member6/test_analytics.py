import json
import unittest
from copy import deepcopy
from pathlib import Path

from analytics import summarize

class AnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(Path(__file__).with_name("fixture.json").read_text())
        self.result = summarize(self.data)
        self.topics = {t["topic_id"]: t for t in self.result["topics"]}

    def test_totals(self):
        self.assertEqual(self.result["published_paper_count"], 2)
        self.assertEqual(self.result["approved_question_count"], 4)
        self.assertEqual(self.result["coverage"], {"observed": 2, "syllabus_total": 4})

    def test_distinct_papers_and_recency(self):
        row = self.topics["T02"]
        self.assertEqual((row["question_count"], row["paper_count"], row["latest_year"]),
                         (3, 2, 2025))
        self.assertEqual(self.topics["T01"]["question_count"], 1)

    def test_published_sources(self):
        self.assertEqual([(q["paper_id"], q["page"], q["question_id"])
                          for q in self.topics["T02"]["sources"]],
                         [("P24", 1, "Q2"), ("P25", 1, "Q1"), ("P25", 2, "Q2")])

    def test_annual_numbers(self):
        self.assertEqual(self.topics["T02"]["questions_by_year"],
                         [{"year": 2024, "count": 1}, {"year": 2025, "count": 2}])
        self.assertEqual(self.result["papers_by_year"],
                         [{"year": 2024, "count": 1}, {"year": 2025, "count": 1}])

    def test_pending_and_draft_are_hidden(self):
        for key in ("T03", "T04"):
            self.assertEqual(self.topics[key]["sources"], [])
            self.assertIsNone(self.topics[key]["latest_year"])

    def test_empty(self):
        self.data.update(papers=[], questions=[])
        result = summarize(self.data)
        self.assertEqual(result["coverage"], {"observed": 0, "syllabus_total": 4})
        self.assertEqual(result["approved_question_count"], 0)

    def test_conflicting_question_revision(self):
        q = dict(self.data["questions"][0], page=8)
        self.data["questions"].append(q)
        with self.assertRaisesRegex(ValueError, "Conflicting question"):
            summarize(self.data)

    def test_conflicting_publication_revision(self):
        self.data["papers"].append(dict(self.data["papers"][0], status="draft"))
        with self.assertRaisesRegex(ValueError, "Conflicting paper"):
            summarize(self.data)

    def test_unknown_approved_topic(self):
        self.data["questions"][0]["topic_id"] = "UNKNOWN"
        with self.assertRaisesRegex(ValueError, "Unknown approved topic"):
            summarize(self.data)

    def test_page_is_one_based(self):
        self.data["questions"][0]["page"] = 0
        with self.assertRaisesRegex(ValueError, "one-based page"):
            summarize(self.data)

    def test_published_paper_with_no_approved_questions_is_still_in_denominator(self):
        self.data["papers"].append({"id": "P26", "status": "published", "year": 2026})
        result = summarize(self.data)
        self.assertEqual((result["published_paper_count"], result["approved_question_count"]),
                         (3, 4))

    def test_reordering_replays_does_not_change_result(self):
        data = deepcopy(self.data)
        data["papers"].reverse()
        data["questions"].reverse()
        self.assertEqual(summarize(data), self.result)

if __name__ == "__main__":
    unittest.main()

