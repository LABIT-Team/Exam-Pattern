"""Provisional extraction-contract tests; no network or model calls."""
from copy import deepcopy
import unittest

from ai.extraction_adapter import prepare_document
from ai.segmentation import segment_exam
from ai.lambda_handler import process_event


def page(number, text, quality="ok"):
    return {
        "page_number": number, "text": text, "method": "pymupdf",
        "char_count": len(text.strip()),
        "line_count": len([line for line in text.splitlines() if line.strip()]),
        "quality_status": quality,
        "quality_reasons": [] if quality == "ok" else ["broken_question_numbers"],
        "question_numbers": [],
    }


def extraction(pages=None, status="extracted"):
    pages = pages if pages is not None else [
        page(1, "1. Explain binary search."),
        page(2, "Continue by describing its termination condition."),
    ]
    return {
        "schema_version": "1.0",
        "paper": {"paper_id": "SYNTH-01", "course_code": "DSA101", "source_type": "digital"},
        "status": status, "methods": ["pymupdf"], "pages": pages,
        "summary": {"page_count": len(pages),
                    "ok_pages": sum(p["quality_status"] == "ok" for p in pages),
                    "needs_review_pages": sum(p["quality_status"] == "needs_review" for p in pages),
                    "rejected_pages": sum(p["quality_status"] == "rejected" for p in pages),
                    "ocr_pages": sum(p["method"] != "pymupdf" for p in pages)},
    }


def prepare(data, **overrides):
    args = {"expected_course_code": "DSA101", "course_id": "SYNTH-DSA", "is_mock": True}
    args.update(overrides)
    return prepare_document(data, **args)


class ExtractionAdapterTests(unittest.TestCase):
    def test_ready_preserves_exact_text_identity_and_source_pages(self):
        data = extraction()
        original = deepcopy(data)
        result = prepare(data)
        self.assertTrue(result["ready"])
        self.assertEqual(data, original)
        self.assertEqual(result["document"]["pages"],
                         [{"page_number": p["page_number"], "text": p["text"]} for p in data["pages"]])
        segmented = segment_exam(result["document"])
        self.assertEqual(segmented["questions"][0]["source_pages"], [1, 2])
        self.assertEqual(segmented["questions"][0]["status"], "draft")

    def test_pipeline_document_works_with_lambda_segmentation(self):
        result = prepare(extraction())
        response = process_event({"schema_version": "0.1", "operation": "segment",
                                  "document": result["document"]})
        self.assertTrue(response["ok"])
        self.assertEqual(response["result"]["live_invocation_count"], 0)
        self.assertEqual(response["result"]["questions"][0]["topic_id"], None)

    def test_needs_review_pages_are_held(self):
        data = extraction([page(1, "1. Explain search."),
                           page(2, "Corrupted continuation", "needs_review")], "needs_review")
        result = prepare(data)
        self.assertFalse(result["ready"])
        self.assertIsNone(result["document"])
        self.assertEqual(result["blocked_pages"][0]["page_number"], 2)

    def test_failed_extraction_held(self):
        result = prepare(extraction([page(1, "", "rejected")], "failed"))
        self.assertFalse(result["ready"])
        self.assertIsNone(result["document"])

    def test_bad_quality_even_if_upstream_says_extracted_is_held(self):
        result = prepare(extraction([page(1, "broken", "rejected")]))
        self.assertFalse(result["ready"])
        self.assertIn("page_quality_review", result["reasons"])

    def test_needs_review_status_without_bad_pages_is_held(self):
        result = prepare(extraction(status="needs_review"))
        self.assertFalse(result["ready"])
        self.assertIn("upstream_needs_review", result["reasons"])

    def test_gap_is_held_no_joining_across_missing_pages(self):
        result = prepare(extraction([page(1, "1. Explain search"), page(3, "continued")]))
        self.assertIsNone(result["document"])
        self.assertIn("missing_or_unordered_pages", result["reasons"])

    def test_duplicate_page_number_rejected(self):
        with self.assertRaises(ValueError):
            prepare(extraction([page(1, "text"), page(1, "text")]))
    
    def test_wrong_course_mapping_rejected(self):
        with self.assertRaises(ValueError):
            prepare(extraction(), expected_course_code="OTHER")

    def test_mock_provenance_must_be_explicit_bool(self):
        with self.assertRaises(ValueError):
            prepare(extraction(), is_mock=None)
        self.assertFalse(prepare(extraction(), is_mock=False)["document"]["is_mock"])

    def test_invalid_summary_rejected(self):
        data = extraction()
        data["summary"]["ok_pages"] = 999
        with self.assertRaises(ValueError):
            prepare(data)

    def test_larger_document_held_without_truncation(self):
        result = prepare(extraction([page(i, f"{i}. Explain search.") for i in range(1,22)]))
        self.assertEqual(result["source_page_count"], 21)
        self.assertIn("exceeds_current_ai_page_limit", result["reasons"])
        self.assertIsNone(result["document"])

    def test_text_limit_held(self):
        result = prepare(extraction([page(1,"x"*64001)]))
        self.assertIn("exceeds_current_ai_text_limit", result["reasons"])

    def test_empty_ok_page_held(self):
        self.assertIn("empty_page_text", prepare(extraction([page(1, "")]))["reasons"])

    def test_unknown_schema_rejected(self):
        data = extraction()
        data["schema_version"] = "2.0"
        with self.assertRaises(ValueError):
            prepare(data)


if __name__ == "__main__":
    unittest.main()
