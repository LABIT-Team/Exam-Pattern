"""Verify metrics, leakage checks, evaluation provenance and live call bounds."""

from contextlib import redirect_stderr
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import unittest

from ai.bedrock_client import GenerationResult
from ai.evaluation import (
    _document, _metrics, _usage, evaluate_live, evaluate_retrieval,
    main, validate_evaluation,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"

def read(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class FakeRuntimeClient:
    """Synthetic test double; the false flag exercises the live provenance path.

    No network exists here. Its output is never saved as an evaluation artifact.
    """
    model_id = "unit-test-only"

    def __init__(self, response="T01", mock=False):
        self.response, self.mock = response, mock
        self.calls = []

    def generate(self, prompt, **kwargs):
        self.calls.append((json.loads(prompt), kwargs))
        return GenerationResult(json.dumps({"topic_id": self.response}),
                                self.model_id, self.mock, 40, 8, 5, "end_turn")


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.data = read("ground_truth.json")
        self.syllabus = read("syllabus.json")
        self.dev = read("prompt_dev_examples.json")
        self.aliases = read("veritas_aliases.json")

    def offline(self, **kwargs):
        return evaluate_retrieval(self.data,self.syllabus,self.dev,self.aliases,**kwargs)

    def live(self, client, **kwargs):
        options = dict(start_case=1,max_cases=1,max_calls=6)
        options.update(kwargs)
        return evaluate_live(self.data,self.syllabus,self.dev,self.aliases,client,**options)

    def test_heldout_retrieval_counts(self):
        report = self.offline()
        self.assertEqual(report["case_count"],30)
        self.assertEqual(report["inference_mode"],"not_invoked")
        self.assertEqual(report["live_invocation_count"],0)
        for run in report["runs"]:
            self.assertEqual(run["metrics"]["labeled_case_count"],20)
            self.assertEqual(run["metrics"]["null_label_case_count"],10)
            self.assertEqual(run["metrics"]["top_1_hits"],18)
            self.assertEqual(run["metrics"]["top_k_hits"],19)

    def test_actual_recall_not_classification_accuracy(self):
        report = self.offline()
        for run in report["runs"]:
            self.assertEqual(run["metrics"]["recall_at_1"],0.90)
            self.assertEqual(run["metrics"]["recall_at_k"],0.95)
            self.assertNotIn("exact_label_accuracy",run["metrics"])

    def test_heldout_no_adaptive_recovery_reported(self):
        report = self.offline()
        self.assertEqual(report["recovered_labeled_question_ids"],[])
        self.assertEqual(report["runs"][1]["metrics"]["query_expansion_count"],0)

    def test_null_and_ambiguous_metrics(self):
        metrics = self.offline()["runs"][0]["metrics"]
        self.assertEqual(metrics["null_label_no_match_count"],6)
        self.assertEqual(metrics["null_label_positive_match_count"],4)

    def test_category_breakdown(self):
        bycat = self.offline()["runs"][0]["by_category"]
        self.assertEqual(bycat["multi_topic"]["top_1_hits"],4)
        self.assertEqual(bycat["multi_topic"]["top_k_hits"],5)
        self.assertIsNone(bycat["out_of_syllabus"]["recall_at_1"])
        self.assertEqual(bycat["out_of_syllabus"]["null_label_no_match_count"],4)

    def test_provisional_label_status_retained(self):
        report = self.offline()
        self.assertEqual(report["label_status"],"provisional_pending_review")

    def test_duplicate_case_rejected(self):
        self.data["questions"].append(deepcopy(self.data["questions"][0]))
        with self.assertRaises(ValueError):
            self.offline()

    def test_development_overlap_rejected(self):
        self.data["questions"][0]["prompt"] = self.dev["questions"][0]["prompt"].upper()
        with self.assertRaisesRegex(ValueError,"development-overlapping"):
            self.offline()

    def test_unapproved_gold_topic_rejected(self):
        self.data["questions"][0]["expected_topic_id"] = "NO_SUCH_TOPIC"
        with self.assertRaises(ValueError):
            self.offline()

    def test_wrong_syllabus_version_rejected(self):
        self.syllabus["version"] = "other"
        with self.assertRaises(ValueError):
            self.offline()

    def test_invalid_pages_rejected(self):
        self.data["questions"][0]["source_pages"] = [True]
        with self.assertRaises(ValueError):
            self.offline()

    def test_document_omits_labels_and_category(self):
        row = self.data["questions"][0]
        q = _document(row,self.syllabus)["questions"][0]
        self.assertNotIn("expected_topic_id",q)
        self.assertNotIn("label_rationale",q)
        self.assertNotIn("category",q)
        self.assertFalse(q["review_required"])
        self.assertIsNone(q["topic_id"])

    def test_live_comparison_identical_cases_and_same_client(self):
        client = FakeRuntimeClient()
        report = self.live(client)
        self.assertEqual(report["case_ids"],["EVAL-001"])
        self.assertEqual(len(report["runs"]),4)
        self.assertEqual(report["live_invocation_count"],5)
        self.assertEqual(len(client.calls),5)
        for run in report["runs"]:
            self.assertEqual(run["cases"][0]["id"],"EVAL-001")
            self.assertEqual(run["metrics"]["exact_label_accuracy"],1)
        for prompt, kwargs in client.calls:
            self.assertEqual(prompt["question_text"],self.data["questions"][0]["prompt"])
            self.assertNotIn("expected_topic_id",prompt)
            self.assertEqual(kwargs["max_tokens"],64)

    def test_live_budget_preflight(self):
        client=FakeRuntimeClient()
        with self.assertRaisesRegex(ValueError,"Reserve six"):
            self.live(client,max_calls=5)
        self.assertFalse(client.calls)

    def test_live_max_cases_preflight(self):
        client=FakeRuntimeClient()
        with self.assertRaises(ValueError):
            self.live(client,max_cases=5,max_calls=24)
        self.assertFalse(client.calls)

    def test_live_mock_output_rejected(self):
        client=FakeRuntimeClient(mock=True)
        with self.assertRaisesRegex(ValueError,"mock"):
            self.live(client)

    def test_live_window_selection(self):
        client=FakeRuntimeClient(response="T02")
        r=self.live(client,start_case=3)
        self.assertEqual(r["case_ids"],["EVAL-003"])

    def test_live_no_match_skips_inference_for_c_and_d(self):
        r=self.live(FakeRuntimeClient(response=None),start_case=24)
        self.assertEqual(r["live_invocation_count"],2)
        self.assertEqual(r["runs"][2]["usage"]["live_invocation_count"],0)
        self.assertEqual(r["runs"][3]["metrics"]["correct_abstention_count"],1)

    def test_usage_rates_optional(self):
        r=self.live(FakeRuntimeClient())
        self.assertIsNone(r["runs"][0]["usage"]["estimated_model_cost_usd"])
        r=self.live(FakeRuntimeClient(),rates=(1.0,2.0))
        self.assertAlmostEqual(r["runs"][0]["usage"]["estimated_model_cost_usd"],0.000056)
        self.assertEqual(r["runs"][3]["usage"]["input_tokens"],80)

    def test_invalid_rates_rejected_before_calls(self):
        client=FakeRuntimeClient()
        with self.assertRaises(ValueError):
            self.live(client,rates=(float("nan"),1))
        self.assertFalse(client.calls)

    def test_failure_is_not_a_correct_abstention(self):
        r={"expected_topic_id":None,"observed_topic_id":None,"status":"invalid_output",
           "review_required":True,"expected_review_required":True}
        m=_metrics([r])
        self.assertEqual(m["exact_label_accuracy"],0)
        self.assertEqual(m["technical_failure_count"],1)
        self.assertIsNone(m["assigned_accuracy"])

    def test_valid_abstention_counts_and_coverage(self):
        rows=[
            {"expected_topic_id":None,"observed_topic_id":None,"status":"unclassified",
             "review_required":True,"expected_review_required":True},
            {"expected_topic_id":"T01","observed_topic_id":"T01","status":"classified",
             "review_required":False,"expected_review_required":False},
            {"expected_topic_id":"T02","observed_topic_id":"T01","status":"classified",
             "review_required":False,"expected_review_required":False},
        ]
        m=_metrics(rows)
        self.assertAlmostEqual(m["exact_label_accuracy"],2/3)
        self.assertEqual(m["assigned_accuracy"],0.5)
        self.assertAlmostEqual(m["coverage"],2/3)
        self.assertEqual(m["null_label_recall"],1)

    def test_unknown_usage_not_reported_as_zero(self):
        m=_usage([{"live_invocation_count":1,"input_tokens":None,"output_tokens":2,
                   "model_latency_ms":None,"elapsed_ms":3}],(1,1))
        self.assertIsNone(m["input_tokens"])
        self.assertIsNone(m["estimated_model_cost_usd"])

    def test_cli_rejects_missing_live_limits(self):
        args=["--dataset","x","--syllabus","x","--development-examples","x","--aliases","x"]
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            main(args+["--live"])
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            main(args+["--max-calls","1"])

    def test_data_unchanged(self):
        before=deepcopy(self.data)
        self.offline()
        self.assertEqual(self.data,before)


if __name__ == "__main__":
    unittest.main()
