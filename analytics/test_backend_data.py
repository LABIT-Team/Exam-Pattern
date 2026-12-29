import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from seed.pilot_data import build_pilot_tables, seed_pilot_data

from lambda_function import lambda_handler


def call(tables, user="U_STUDENT_001"):
    event = {"pathParameters": {"id": "C001"},
             "requestContext": {"authorizer": {"claims": {"sub": user}}}}
    with patch.dict(os.environ, {"ANALYTICS_USE_SAMPLE": "0"}), \
            patch("backend_data.aws_tables", return_value=tables):
        reply = lambda_handler(event, None)
    return reply["statusCode"], json.loads(reply["body"])


class BackendDataTests(unittest.TestCase):
    def setUp(self):
        self.tables = seed_pilot_data(build_pilot_tables())
        # The backend does not save this yet; add it to the published questions.
        for key in (("Q002",), ("Q003",)):
            self.tables["questions"].items[key]["syllabus_version"] = "SYL001"

    def test_team_seed_data(self):
        status, body = call(self.tables)
        data = body["data"]
        self.assertEqual(status, 200)
        self.assertEqual((data["question_total"], data["paper_total"]), (2, 1))
        self.assertEqual(data["coverage"]["observed"], 2)
        self.assertEqual(data["missing_year_count"], 2)
        self.assertEqual(data["syllabus_version"], "SYL001")

    def test_missing_version_is_excluded_and_reported(self):
        del self.tables["questions"].items[("Q002",)]["syllabus_version"]
        data = call(self.tables)[1]["data"]
        self.assertEqual((data["question_total"], data["missing_version_count"]), (1, 1))

    def test_http_api_v2_claims(self):
        claims = {"jwt": {"claims": {"sub": "U_STUDENT_001"}}}
        event = {"pathParameters": {"id": "C001"}, "requestContext": {"authorizer": claims}}
        with patch.dict(os.environ, {"ANALYTICS_USE_SAMPLE": "0"}), \
                patch("backend_data.aws_tables", return_value=self.tables):
            self.assertEqual(lambda_handler(event, None)["statusCode"], 200)

    def test_first_source_page_is_cited(self):
        self.tables["questions"].items[("Q002",)]["source_pages"] = [3, 2]
        topics = call(self.tables)[1]["data"]["topics"]
        self.assertIn(2, [s["page"] for t in topics for s in t["sources"]])

    def test_non_member(self):
        self.assertEqual(call(self.tables, "someone")[0], 403)

    def test_unapproved_syllabus(self):
        self.tables["syllabi"].items[("SYL001",)]["status"] = "draft"
        self.assertEqual(call(self.tables)[0], 409)

    def test_wrong_syllabus_version(self):
        self.tables["questions"].items[("Q002",)]["syllabus_version"] = "OLD"
        self.assertEqual(call(self.tables)[0], 409)


if __name__ == "__main__":
    unittest.main()
