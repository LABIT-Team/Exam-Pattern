import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from analytics import summarize
import backend_data
from label_report import label_report
from lambda_function import lambda_handler

DATA = json.loads(Path(__file__).with_name("fixture.json").read_text())


os.environ["ANALYTICS_USE_SAMPLE"] = "1"


def run(questions=None, year=None):
    rows = DATA["questions"] if questions is None else questions
    return summarize(rows, DATA["syllabus"]["topics"], "C1", year)


def event(year=None, signed_in=True):
    return {"pathParameters": {"id": "C1"},
            "queryStringParameters": {"year": year} if year else None,
            "requestContext": {"authorizer": {"claims": {"sub": "x"}}} if signed_in else {}}


class Tests(unittest.TestCase):
    def test_hand_counts(self):
        r = run()
        t = r["topics"][1]
        self.assertEqual((r["paper_total"], r["question_total"], r["unclassified_count"]), (3, 6, 1))
        self.assertEqual((t["question_count"], t["question_share"], t["paper_count"], t["paper_share"]),
                         (3, 0.5, 2, 0.6667))
        self.assertEqual(r["coverage"], {"observed": 3, "total": 4, "share": 0.75})

    def test_year_filter(self):
        r = run(year=2025)
        self.assertEqual((r["paper_total"], r["question_total"]), (1, 3))

    def test_empty(self):
        r = run([])
        self.assertIsNone(r["topics"][0]["question_share"])
        self.assertEqual(r["coverage"]["observed"], 0)

    def test_duplicates(self):
        self.assertEqual(run(DATA["questions"] * 2), run())
        with self.assertRaises(ValueError):
            run(DATA["questions"] + [dict(DATA["questions"][0], page=9)])

    def test_one_paper_and_unknown_topic(self):
        self.assertEqual(run(DATA["questions"][:1])["topics"][0]["paper_share"], 1.0)
        with self.assertRaises(ValueError):
            run([dict(DATA["questions"][0], topic_id="T9")])

    def test_label_report(self):
        r = label_report(DATA["questions"], "C1")
        self.assertEqual((r["reviewed"], r["changed"]), (6, 2))

    def test_api(self):
        self.assertEqual(lambda_handler(event(signed_in=False), None)["statusCode"], 401)
        self.assertEqual(lambda_handler(event("abc"), None)["statusCode"], 400)
        body = json.loads(lambda_handler(event("2024"), None)["body"])
        self.assertEqual(body["data"]["question_total"], 2)

    def test_api_malformed_events(self):
        bad = [event(2025), dict(event(), queryStringParameters="x"),
               dict(event(), pathParameters=[1]), None]
        codes = [lambda_handler(e, None)["statusCode"] for e in bad]
        self.assertEqual(codes, [400, 400, 400, 401])

    def test_api_data_conflicts(self):
        first = DATA["questions"][0]
        for rows in ([first, dict(first, page=9)], [dict(first, topic_id="T9")]):
            with patch("lambda_function._sample", return_value=dict(DATA, questions=rows)):
                reply = lambda_handler(event(), None)
            self.assertEqual(reply["statusCode"], 409)
            self.assertFalse(json.loads(reply["body"])["ok"])

    def test_api_requires_approved_syllabus(self):
        draft = dict(DATA["syllabus"], status="draft")
        with patch("lambda_function._sample", return_value=dict(DATA, syllabus=draft)):
            self.assertEqual(lambda_handler(event(), None)["statusCode"], 409)


if __name__ == "__main__":
    unittest.main()
