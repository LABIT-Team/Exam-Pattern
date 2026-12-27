"""Regression tests for conservative normalization and the local team handoff."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from ai.extraction_handoff import prepare_handoff
from ai.integration_smoke import FIXTURES, EXPECTED_PAGES, run
from ai.page_normalization import normalize_pages
from ai.segmentation import segment_exam
from ai.lambda_handler import process_event


def fixture():
    return json.loads((FIXTURES / "team_synthetic_extraction.json").read_text(encoding="utf-8"))


def bridge(value):
    return prepare_handoff(value, expected_course_code="SYN101",
                           course_id="SYNTH-SYN101", is_mock=True)


def raw(*pages, synthetic=False):
    return {"paper_id": "P001", "course_id": "X", "is_mock": synthetic,
            "pages": [{"page_number": i+1, "text": text} for i, text in enumerate(pages)]}


def cleaned(document):
    return normalize_pages(document, expected_course_code="SYN101")


class BoundaryTests(unittest.TestCase):
    def test_team_fixture_boundaries(self):
        result = bridge(fixture())
        self.assertTrue(result["ready"])
        questions = result["segmentation"]["questions"]
        self.assertEqual({q["question_number"]:q["source_pages"] for q in questions}, EXPECTED_PAGES)
        self.assertEqual(len(questions), 12)
        self.assertTrue(all(q["status"] == "draft" and q["topic_id"] is None for q in questions))
        self.assertFalse(any("SYNTHETIC" in q["prompt"] or "Instructions:" in q["prompt"]
                             or "Synthetic fixture" in q["prompt"] for q in questions))

    def test_original_unchanged_and_audit_exact(self):
        extraction = fixture()
        before = deepcopy(extraction)
        result = bridge(extraction)
        self.assertEqual(extraction, before)
        entries = result["normalization"]["removed_lines"]
        self.assertEqual(len(entries), 13)
        for entry in entries:
            raw_line = extraction["pages"][entry["page_number"]-1]["text"].splitlines()[entry["line_number"]-1]
            self.assertEqual(raw_line, entry["text"])
        self.assertIn("Instructions: Answer all questions.", result["document"]["pages"][0]["text"])

    def test_normalized_document_replays_same_questions(self):
        h = bridge(fixture())
        response = process_event({"schema_version":"0.1","operation":"segment","document":h["document"]})
        self.assertTrue(response["ok"])
        self.assertEqual(response["result"], h["segmentation"])

    def test_real_continuation_retains_true_page_reference(self):
        document = raw("Course: SYN101 Paper: P001\n1. Explain the algorithm\nPage 1 of 2\n",
                       "Course: SYN101 Paper: P001\nwith an example.\n2. Describe its complexity.\nPage 2 of 2\n")
        prepared = cleaned(document)
        questions = segment_exam(prepared["document"])["questions"]
        self.assertEqual(questions[0]["source_pages"], [1,2])
        self.assertEqual(questions[0]["prompt"], "Explain the algorithm\nwith an example.")
        self.assertEqual(questions[1]["source_pages"], [2])

    def test_unique_instruction_preserved(self):
        document = raw("Course: SYN101 Paper: P001\nInstructions: Answer all questions.\n1. Explain A.\n",
                       "Course: SYN101 Paper: P001\nInstructions: Use a diagram for the next question.\n2. Explain B.\n")
        self.assertIn("Instructions: Use a diagram", cleaned(document)["document"]["pages"][1]["text"])

    def test_unverified_header_preserved(self):
        document = raw("Course: SYN101 Paper: P001\n1. Explain A.\n",
                       "Course: SYN102 Paper: P001\n2. Explain B.\n")
        self.assertIn("Course: SYN102", cleaned(document)["document"]["pages"][1]["text"])

    def test_repeated_body_never_removed(self):
        document = raw("Course: SYN101 Paper: P001\n1. Explain A.\nUse a sketch.\n",
                       "Course: SYN101 Paper: P001\n2. Explain B.\nUse a sketch.\n")
        self.assertIn("Use a sketch.", cleaned(document)["document"]["pages"][1]["text"])

    def test_synthetic_footer_not_removed_from_real_input(self):
        document = raw("1. Explain A.\nSynthetic fixture for ExamPattern AI development only\n")
        self.assertEqual(cleaned(document)["document"], document)

    def test_synthetic_marker_in_body_not_removed(self):
        document = raw("1. Explain A.\nSynthetic fixture for ExamPattern AI development only\nExplain B.\n", synthetic=True)
        self.assertEqual(cleaned(document)["document"], document)

    def test_unmatched_counter_preserved_by_normalizer(self):
        document = raw("1. Explain A.\nPage 9 of 10\n")
        self.assertEqual(cleaned(document)["document"], document)

    def test_no_header_no_instruction_removal(self):
        document = raw("Instructions: Answer all questions.\n1. Explain A.\n",
                       "Instructions: Answer all questions.\n2. Explain B.\n")
        self.assertEqual(cleaned(document)["document"], document)

    def test_no_empty_page_reconstruction(self):
        document = raw("1. Explain A.\nPage 1\n", "Page 2\n")
        result = cleaned(document)
        self.assertEqual(len(result["document"]["pages"]), 2)
        self.assertEqual(result["document"]["pages"][1]["page_number"], 2)


class HandoffTests(unittest.TestCase):
    def test_held_never_segments_or_calls_aws(self):
        value = fixture()
        value["status"] = "needs_review"
        value["pages"][1]["quality_status"] = "needs_review"
        value["pages"][1]["quality_reasons"] = ["low_text"]
        value["summary"]["ok_pages"] -= 1
        value["summary"]["needs_review_pages"] += 1
        with patch("ai.extraction_handoff.process_event", side_effect=AssertionError):
            result = bridge(value)
        self.assertFalse(result["ready"])
        self.assertIsNone(result["segmentation"])
        self.assertEqual(result["blocked_pages"][0]["page_number"], 2)

    def test_course_mismatch_rejected(self):
        extraction = fixture()
        extraction["paper"]["course_code"] = "OTHER"
        with self.assertRaises(ValueError):
            bridge(extraction)

    def test_handler_rejection_stays_held(self):
        with patch("ai.extraction_handoff.process_event", return_value={"ok":False,"error":{"code":"EVENT_TOO_LARGE"}}):
            result = bridge(fixture())
        self.assertFalse(result["ready"])
        self.assertEqual(result["reasons"],["EVENT_TOO_LARGE"])
        self.assertIsNone(result["document"])

    def test_scripted_pipeline_no_live_calls(self):
        with patch("ai.lambda_handler.BedrockClient",side_effect=AssertionError):
            report = run()
        self.assertEqual(report["execution_status"],"passed")
        self.assertTrue(report["source_pages_match"])
        result = report["result"]
        self.assertEqual(result["live_invocation_count"],0)
        self.assertEqual(result["mock_invocation_count"],12)
        self.assertTrue(all(q["status"]=="draft" and q["classification"]["model_is_mock"]
                            for q in result["questions"]))

    def test_live_operation_remains_disabled(self):
        h = bridge(fixture())
        syllabus = json.loads((FIXTURES/"team_synthetic_syllabus.json").read_text(encoding="utf-8"))
        event = {"schema_version":"0.1","operation":"classify",
                 "document":h["document"],"syllabus":syllabus,
                 "method":"C","max_calls":1,"question_id":h["segmentation"]["questions"][0]["id"]}
        with patch("ai.lambda_handler.BedrockClient",side_effect=AssertionError):
            response = process_event(event)
        self.assertEqual(response["error"]["code"],"LIVE_DISABLED")
