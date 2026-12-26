"""Offline tests for question segmentation and source traceability."""

import json
from pathlib import Path
import unittest

from ai.segmentation import segment_exam

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def document(*pages, is_mock=True):
    return {
        "paper_id": "P001",
        "course_id": "DSA",
        "is_mock": is_mock,
        "pages": [
            {"page_number": number, "text": text}
            for number, text in enumerate(pages, start=1)
        ],
    }


def read_fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class SegmentationTests(unittest.TestCase):
    def test_sample_exam_matches_independent_reference(self):
        expected = read_fixture("sample_segmentation_expected.json")
        result = segment_exam(read_fixture("sample_exam.json"))
        self.assertEqual(result["question_count"], expected["expected_question_count"])
        selected = [
            {field: q[field] for field in ("question_number", "prompt", "source_pages")}
            for q in result["questions"]
        ]
        self.assertEqual(selected, expected["expected_questions"])

    def test_explicit_and_numbered_questions(self):
        result = segment_exam(document("Question 1: Explain a stack.\nQ2 Describe a queue.\n3) Define a graph."))
        self.assertEqual([q["question_number"] for q in result["questions"]], ["1", "2", "3"])
        self.assertTrue(all(not q["review_required"] for q in result["questions"]))

    def test_alphabetical_subquestions_retain_context(self):
        result = segment_exam(document("1. Consider A.\na) Identify its type.\nb. Explain access."))
        self.assertEqual([q["prompt"] for q in result["questions"]],
                         ["Consider A.\nIdentify its type.", "Consider A.\nExplain access."])

    def test_nested_roman_subquestions(self):
        result = segment_exam(document(
            "1. Given an algorithm.\n(a) Analyze the loop.\n(i) Count iterations.\n(ii) State Big-O.\n(b) Discuss memory."
        ))
        self.assertEqual([q["question_number"] for q in result["questions"]],
                         ["1(a)(i)", "1(a)(ii)", "1(b)"])
        self.assertEqual(result["questions"][0]["prompt"],
                         "Given an algorithm.\nAnalyze the loop.\nCount iterations.")
        self.assertEqual(result["questions"][2]["prompt"], "Given an algorithm.\nDiscuss memory.")

    def test_direct_roman_subquestions(self):
        result = segment_exam(document("1. Define the following.\n(i) Graph.\n(ii) Tree.\n(iii) Array."))
        self.assertEqual([q["question_number"] for q in result["questions"]],
                         ["1(i)", "1(ii)", "1(iii)"])

    def test_letter_i_after_h_is_not_nested_roman(self):
        result = segment_exam(document("5. Give definitions.\n(h) Heap.\n(i) Index.\n(j) Join."))
        self.assertEqual([q["question_number"] for q in result["questions"]],
                         ["5(h)", "5(i)", "5(j)"])

    def test_compact_question_and_subquestion_markers(self):
        result = segment_exam(document("Q2(a) Explain arrays.\n2(b)(i) Describe search.\n(ii) Discuss efficiency."))
        self.assertEqual([q["question_number"] for q in result["questions"]],
                         ["2(a)", "2(b)(i)", "2(b)(ii)"])

    def test_cross_page_question(self):
        result = segment_exam(document(
            "1. Explain the following operation.\nPage 1 of 2",
            "Continue your explanation with an example.\n2. Define sorting."
        ))
        first = result["questions"][0]
        self.assertEqual(first["source_pages"], [1, 2])
        self.assertIn("Continue your explanation", first["prompt"])
        self.assertNotIn("Page 1", first["prompt"])

    def test_parent_context_and_leaf_source_pages(self):
        result = segment_exam(document(
            "1. Consider a tree.",
            "(a) Explain its height.\nShow the calculation.",
            "Give an example.\n(b) Describe its traversal."
        ))
        first, second = result["questions"]
        self.assertEqual(first["source_pages"], [1, 2, 3])
        self.assertEqual(second["source_pages"], [1, 3])
        self.assertIn("Consider a tree.", second["prompt"])
        self.assertNotIn("Show the calculation", second["prompt"])

    def test_explicit_continuation_header(self):
        result = segment_exam(document(
            "1. Explain binary search.",
            "Question 1 (continued) Include an example.\n2. Explain sorting."
        ))
        self.assertEqual(result["question_count"], 2)
        self.assertEqual(result["questions"][0]["source_pages"], [1, 2])
        self.assertIn("Include an example.", result["questions"][0]["prompt"])

    def test_decimals_remain_inside_question_text(self):
        result = segment_exam(document("1. Analyze the following values.\n3.14 is an approximate value.\n2. Define a tree."))
        self.assertEqual(result["question_count"], 2)
        self.assertIn("3.14", result["questions"][0]["prompt"])

    def test_duplicate_numbering_is_flagged_with_unique_ids(self):
        result = segment_exam(document("1. Explain arrays.\n1. Describe sorting."))
        questions = result["questions"]
        self.assertEqual(len({q["id"] for q in questions}), 2)
        self.assertTrue(all("duplicate_numbering" in q["segmentation_notes"] for q in questions))
        self.assertTrue(all(q["review_required"] for q in questions))

    def test_duplicate_subparts_are_flagged(self):
        result = segment_exam(document("1. Trees.\n(a) Define a node.\n(a) Define an edge."))
        self.assertTrue(all(q["review_required"] for q in result["questions"]))
        self.assertTrue(all("duplicate_numbering" in q["segmentation_notes"] for q in result["questions"]))

    def test_nonconsecutive_question_is_flagged(self):
        result = segment_exam(document("1. Explain arrays.\n3. Explain trees."))
        self.assertIn("nonconsecutive_question_number", result["questions"][1]["segmentation_notes"])

    def test_unnumbered_text_is_preserved_for_review(self):
        result = segment_exam(document("Explain binary search."))
        self.assertEqual(result["question_count"], 1)
        self.assertTrue(result["questions"][0]["review_required"])
        self.assertEqual(result["questions"][0]["prompt"], "Explain binary search.")
        self.assertIn("no_numbered_questions", result["warnings"])

    def test_orphan_subquestion_is_flagged(self):
        result = segment_exam(document("Consider the example.\n(a) Explain it.\n(b) Evaluate it."))
        self.assertEqual(result["question_count"], 2)
        self.assertIn("orphan_subquestion", result["warnings"])
        self.assertTrue(all(q["review_required"] for q in result["questions"]))
        self.assertTrue(all(q["prompt"].startswith("Consider the example.") for q in result["questions"]))

    def test_inline_subparts_flagged_without_discarding_text(self):
        text = "Describe (a) arrays (b) trees."
        result = segment_exam(document(f"1. {text}"))
        first = result["questions"][0]
        self.assertEqual(first["prompt"], text)
        self.assertIn("possible_inline_subquestions", first["segmentation_notes"])

    def test_preamble_is_retained_as_unassigned_text(self):
        result = segment_exam(document("Midterm Examination\nAnswer all questions.\n1. Define a stack."))
        self.assertIn("unassigned_preamble", result["warnings"])
        self.assertEqual(len(result["unassigned_text"]), 2)
        self.assertEqual(result["question_count"], 1)

    def test_empty_document_is_handled(self):
        result = segment_exam(document("\nPage 1 of 1"))
        self.assertEqual(result["question_count"], 0)
        self.assertIn("empty_document", result["warnings"])

    def test_empty_question_is_review_required(self):
        result = segment_exam(document("1."))
        self.assertTrue(result["questions"][0]["review_required"])
        self.assertIn("empty_question_text", result["questions"][0]["segmentation_notes"])

    def test_invalid_page_order_and_types_rejected(self):
        malformed = document("1. First", "2. Second")
        malformed["pages"][1]["page_number"] = 1
        with self.assertRaises(ValueError):
            segment_exam(malformed)
        malformed = document("1. First")
        malformed["pages"][0]["page_number"] = True
        with self.assertRaises(ValueError):
            segment_exam(malformed)
        malformed = document("1. First")
        malformed["pages"][0]["text"] = None
        with self.assertRaises(ValueError):
            segment_exam(malformed)

    def test_invalid_document_metadata_rejected(self):
        malformed = document("1. First")
        malformed["paper_id"] = ""
        with self.assertRaises(ValueError):
            segment_exam(malformed)
        malformed = document("1. First")
        malformed["is_mock"] = "true"
        with self.assertRaises(ValueError):
            segment_exam(malformed)

    def test_every_output_stays_draft_and_mock_provenance_is_preserved(self):
        result = segment_exam(document("1. Define a tree.\n2. Explain sorting.", is_mock=False))
        for question in result["questions"]:
            self.assertEqual(question["status"], "draft")
            self.assertIsNone(question["topic_id"])
            self.assertEqual(question["paper_id"], "P001")
            self.assertFalse(question["is_mock"])


if __name__ == "__main__":
    unittest.main()
