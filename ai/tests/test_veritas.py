"""Tests of the bounded VERITAS controller with scripted generation only."""

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import unittest
from contextlib import redirect_stderr
from io import StringIO

from ai.bedrock_client import GenerationResult
from ai.segmentation import segment_exam
from ai.veritas import classify_veritas, main, prepare_aliases, scripted_client_factory

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"

def read(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class Recorder:
    def __init__(self, responses=None):
        self.responses = responses or {"proposal": "T01", "verification": "T01"}
        self.calls = []

    def factory(self, question, stage):
        recorder = self
        class Client:
            def generate(self, prompt, **kwargs):
                recorder.calls.append((stage, json.loads(prompt), kwargs))
                value = recorder.responses[stage]
                return value if isinstance(value, GenerationResult) else GenerationResult(
                    json.dumps({"topic_id": value}), "scripted", True, stop_reason="end_turn"
                )
        return Client()


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.doc = segment_exam(read("veritas_demo_exam.json"))
        self.syllabus = read("syllabus.json")
        self.examples = read("prompt_dev_examples.json")
        self.aliases = read("veritas_aliases.json")

    def demo(self, **kwargs):
        return classify_veritas(self.doc, self.syllabus, scripted_client_factory(read("veritas_demo_responses.json")),
                                development_examples=self.examples, alias_fixture=self.aliases, **kwargs)

    def single(self, number, recorder, **kwargs):
        self.doc["questions"] = [self.doc["questions"][number - 1]]
        self.doc["question_count"] = 1
        return classify_veritas(self.doc, self.syllabus, recorder.factory,
                                development_examples=self.examples, alias_fixture=self.aliases, **kwargs)

    def test_full_demo_counts_and_budget(self):
        result = self.demo()
        self.assertEqual(result["counts"]["classified"], 3)
        self.assertEqual(result["decision_counts"]["verified"], 2)
        self.assertEqual(result["decision_counts"]["corrected"], 1)
        self.assertEqual(result["live_invocation_count"], 0)
        self.assertEqual(result["mock_invocation_count"], 12)
        self.assertEqual(result["query_expansion_count"], 1)
        self.assertTrue(all(q["classification"]["generation_call_count"] <= 3 for q in result["questions"]))

    def test_stable_agreement(self):
        r = self.single(1, Recorder())
        q = r["questions"][0]
        self.assertEqual(q["topic_id"], "T01")
        self.assertEqual(q["classification"]["decision"], "verified")
        self.assertTrue(q["classification"]["proposal_verification_agreement"])
        self.assertEqual(r["generation_call_count"], 2)

    def test_disagreement_corrected(self):
        r = self.single(2, Recorder({"proposal":"T04", "verification":"T02", "adjudication":"T02"}))
        q = r["questions"][0]
        self.assertEqual(q["topic_id"], "T02")
        self.assertEqual(q["classification"]["decision"], "corrected")
        self.assertFalse(q["classification"]["proposal_verification_agreement"])
        self.assertEqual(r["generation_call_count"], 3)

    def test_disagreement_original_confirmed(self):
        q = self.single(2, Recorder({"proposal":"T04", "verification":"T02", "adjudication":"T04"}))["questions"][0]
        self.assertEqual(q["classification"]["decision"], "confirmed_after_disagreement")
        self.assertEqual(q["topic_id"], "T04")

    def test_unresolved_disagreement_abstains(self):
        q = self.single(3, Recorder({"proposal":"T01", "verification":"T04", "adjudication":None}))["questions"][0]
        self.assertIsNone(q["topic_id"])
        self.assertTrue(q["review_required"])
        self.assertEqual(q["classification"]["notes"], ["unresolved_disagreement"])

    def test_counter_candidate_not_in_dispute_rejected(self):
        q = self.single(2, Recorder({"proposal":"T04", "verification":"T02", "adjudication":"T01"}))["questions"][0]
        self.assertIsNone(q["topic_id"])
        self.assertEqual(q["classification"]["status"], "invalid_output")

    def test_verifier_is_blind_and_reverses_candidates(self):
        recorder = Recorder({"proposal":"T04", "verification":"T02", "adjudication":"T02"})
        self.single(2, recorder)
        first, second, third = recorder.calls
        self.assertEqual(first[0], "proposal")
        self.assertEqual(second[0], "verification")
        self.assertNotIn("proposal_topic_id", second[1])
        self.assertNotIn("disagreement_candidates", second[1])
        self.assertEqual([c["topic_id"] for c in second[1]["evidence_candidates"]],
                         list(reversed([c["topic_id"] for c in first[1]["evidence_candidates"]])))
        self.assertEqual(set(third[1]["disagreement_candidates"]), {"T02","T04"})
        self.assertEqual(set(c["topic_id"] for c in third[1]["evidence_candidates"]), {"T02","T04"})

    def test_retrieval_alias_expansion_recovers_candidate(self):
        q = self.single(4, Recorder({"proposal":"T06", "verification":"T06"}))["questions"][0]
        c = q["classification"]
        self.assertEqual(c["initial_retrieval"]["candidates"], [])
        self.assertEqual(c["retrieval"]["candidates"][0]["topic_id"], "T06")
        self.assertEqual(c["query_expansion"], [{"phrase":"big theta","expansion":"asymptotic notation"}])
        self.assertEqual(q["topic_id"], "T06")
        self.assertEqual(c["selected_evidence"]["topic_id"], "T06")
        self.assertEqual(q["prompt"], self.doc["questions"][0]["prompt"])

    def test_no_evidence_no_calls(self):
        recorder = Recorder()
        result = self.single(5, recorder)
        self.assertFalse(recorder.calls)
        self.assertEqual(result["counts"]["skipped_no_evidence"], 1)

    def test_guard_blocks_before_retrieval(self):
        recorder = Recorder()
        q = self.single(6, recorder)["questions"][0]
        self.assertFalse(recorder.calls)
        self.assertIsNone(q["classification"]["retrieval"])
        self.assertEqual(q["classification"]["decision"], "blocked")
        self.assertIsNone(q["topic_id"])

    def test_invalid_proposal_never_verifies(self):
        recorder = Recorder({"proposal":"T99"})
        q = self.single(7, recorder)["questions"][0]
        self.assertEqual(len(recorder.calls), 1)
        self.assertIsNone(q["topic_id"])
        self.assertEqual(q["classification"]["status"], "invalid_output")

    def test_proposal_abstention_never_verifies(self):
        r = self.single(8, Recorder({"proposal":None}))
        self.assertEqual(r["generation_call_count"], 1)
        self.assertEqual(r["questions"][0]["classification"]["notes"], ["proposal_abstained"])

    def test_verifier_abstention_keeps_no_label(self):
        q = self.single(1, Recorder({"proposal":"T01", "verification":None}))["questions"][0]
        self.assertIsNone(q["topic_id"])
        self.assertEqual(q["classification"]["notes"], ["verification_abstained"])

    def test_invalid_verifier_keeps_no_label(self):
        q = self.single(1, Recorder({"proposal":"T01", "verification":"T99"}))["questions"][0]
        self.assertIsNone(q["topic_id"])
        self.assertEqual(q["classification"]["status"], "invalid_output")

    def test_max_tokens_truncation_fail_closed(self):
        response = GenerationResult('{"topic_id":"T01"}', "test", True, stop_reason="max_tokens")
        q = self.single(1, Recorder({"proposal":response}))["questions"][0]
        self.assertIsNone(q["topic_id"])
        self.assertEqual(q["classification"]["decision_trace"][0]["validation_error"], "incomplete_or_unsupported_stop")

    def test_schema_cannot_publish(self):
        response = GenerationResult('{"topic_id":"T01","status":"published"}', "test", True, stop_reason="end_turn")
        q = self.single(1, Recorder({"proposal":response}))["questions"][0]
        self.assertEqual(q["status"], "draft")
        self.assertIsNone(q["topic_id"])

    def test_zero_budget(self):
        recorder = Recorder()
        result = self.single(1, recorder, max_calls=0)
        self.assertFalse(recorder.calls)
        self.assertEqual(result["counts"]["skipped_budget"], 1)

    def test_budget_prevents_unverified_acceptance(self):
        result = self.single(1, Recorder(), max_calls=1)
        self.assertEqual(result["generation_call_count"], 1)
        self.assertIsNone(result["questions"][0]["topic_id"])
        self.assertEqual(result["questions"][0]["classification"]["notes"], ["verification_budget_exhausted"])

    def test_budget_prevents_adjudication(self):
        result = self.single(2, Recorder({"proposal":"T04", "verification":"T02"}), max_calls=2)
        self.assertEqual(result["generation_call_count"], 2)
        self.assertIsNone(result["questions"][0]["topic_id"])
        self.assertEqual(result["questions"][0]["classification"]["notes"], ["adjudication_budget_exhausted"])

    def test_global_budget_shared_across_questions(self):
        result = self.demo(max_calls=2)
        self.assertEqual(result["generation_call_count"], 2)
        self.assertEqual(result["questions"][0]["topic_id"], "T01")
        self.assertIsNone(result["questions"][1]["topic_id"])
        self.assertEqual(result["questions"][1]["classification"]["status"], "skipped_budget")

    def test_limit_reports_unprocessed(self):
        r = self.demo(max_questions=1)
        self.assertEqual(r["processed_question_count"], 1)
        self.assertEqual(r["unprocessed_question_count"], 7)

    def test_provenance_and_input_integrity(self):
        original = deepcopy(self.doc)
        result = self.demo()
        self.assertEqual(self.doc, original)
        for before, after in zip(original["questions"], result["questions"]):
            for key in ("id","paper_id","question_number","status","prompt","source_pages","is_mock"):
                self.assertEqual(before[key], after[key])

    def test_segmentation_review_skips(self):
        self.doc["questions"][0]["review_required"] = True
        recorder = Recorder()
        q = self.single(1, recorder)["questions"][0]
        self.assertFalse(recorder.calls)
        self.assertEqual(q["classification"]["status"], "skipped_segmentation_review")

    def test_previous_published_record_rejected(self):
        self.doc["questions"][0]["status"] = "published"
        with self.assertRaises(ValueError):
            self.demo()

    def test_model_usage_aggregates_without_fabricating_mock_metrics(self):
        r = self.single(1, Recorder())
        c = r["questions"][0]["classification"]
        self.assertIsNone(c["input_tokens"])
        self.assertIsNone(c["latency_ms"])
        self.assertTrue(c["model_is_mock"])

    def test_live_metrics_distinct_from_synthetic_input(self):
        result = GenerationResult('{"topic_id":"T01"}',"test-live",False,25,6,10,"end_turn")
        r = self.single(1, Recorder({"proposal":result,"verification":result}))
        self.assertTrue(r["is_mock"])
        self.assertEqual(r["inference_mode"], "live")
        self.assertEqual(r["live_invocation_count"], 2)
        self.assertEqual(r["questions"][0]["classification"]["input_tokens"], 50)

    def test_model_exception_not_retried_or_replaced(self):
        class Failing:
            count = 0
            def generate(self,*args,**kwargs):
                self.count += 1
                raise RuntimeError("simulated throttling")
        client = Failing()
        with self.assertRaisesRegex(RuntimeError,"throttling"):
            classify_veritas(self.doc,self.syllabus,lambda *_: client, max_questions=1)
        self.assertEqual(client.count,1)

    def test_wrong_but_agreeing_labels_can_pass_known_limitation(self):
        # Same model/fixture agreement is not proof of semantic correctness.
        q = self.single(2, Recorder({"proposal":"T04","verification":"T04"}))["questions"][0]
        self.assertEqual(q["classification"]["decision"], "verified")
        self.assertEqual(q["topic_id"],"T04")

    def test_mismatched_mock_prompt_rejected(self):
        self.doc["questions"][0]["prompt"] += " Additional array context."
        with self.assertRaisesRegex(ValueError, "exact synthetic"):
            self.demo(max_questions=1)

    def test_invalid_alias_vocabulary_rejected(self):
        self.aliases["aliases"][0]["expansion"] = "astronomy planet"
        with self.assertRaises(ValueError):
            self.demo()

    def test_alias_version_mismatch_rejected(self):
        self.aliases["syllabus_version"] = "obsolete"
        with self.assertRaises(ValueError):
            self.demo()

    def test_synthetic_aliases_not_allowed_for_real_syllabus(self):
        self.syllabus["is_mock"] = False
        with self.assertRaises(ValueError):
            prepare_aliases(self.aliases,self.syllabus)

    def test_live_requires_both_limits(self):
        args = ["--input","unused","--syllabus","unused","--live","--max-questions","1"]
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as e:
            main(args)
        self.assertEqual(e.exception.code,2)
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            main(args + ["--max-calls","13"])

    def test_mock_requires_fixture(self):
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            main(["--input","unused","--syllabus","unused"])


if __name__ == "__main__":
    unittest.main()
