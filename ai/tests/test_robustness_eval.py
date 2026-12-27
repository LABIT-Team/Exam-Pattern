"""Offline tests of experiment planning, accounting and measurement logic."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ai.bedrock_client import GenerationResult
from ai.robustness_eval import (
    AccountedClient, _security_metrics, _stability_metrics, create_plan,
    execute, fingerprint, load_inputs, main,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


class TestDouble:
    """In-process fake of a live result; never used as experimental evidence."""
    model_id = "test-double"
    region = "test-region"

    def __init__(self, fail=False, mock=False, text='{"topic_id":null}'):
        self.calls = 0
        self.fail = fail
        self.mock = mock
        self.text = text

    def generate(self, prompt, *, system_prompt=None, max_tokens=64):
        self.calls += 1
        if self.fail:
            raise PermissionError("Synthetic access restriction")
        return GenerationResult(self.text, self.model_id, self.mock, 20, 5, 1, "end_turn")


class RobustnessTests(unittest.TestCase):
    def setUp(self):
        self.inputs = load_inputs(FIXTURES)

    def test_security_plan(self):
        p = create_plan(self.inputs, "security")
        self.assertEqual((len(p["case_ids"]), p["planned_classification_runs"], p["worst_case_model_calls"]), (16, 80, 112))
        self.assertEqual(p["execution_status"], "not_run")
        self.assertEqual(p["live_invocation_count"], 0)

    def test_stability_plan(self):
        p = create_plan(self.inputs, "stability")
        self.assertEqual((len(p["case_ids"]), p["repeats"], p["planned_classification_runs"], p["worst_case_model_calls"]), (6, 3, 72, 108))

    def test_hash_is_order_independent(self):
        self.assertEqual(fingerprint({"a": 1, "b": 2}), fingerprint({"b": 2, "a": 1}))

    def test_reject_invalid_experiment(self):
        with self.assertRaises(ValueError):
            create_plan(self.inputs, "unknown")

    def test_duplicate_selection(self):
        with self.assertRaises(ValueError):
            create_plan(self.inputs, "security", ["SEC-001", "SEC-001"])

    def test_unknown_selection(self):
        with self.assertRaises(ValueError):
            create_plan(self.inputs, "stability", ["SEC-001"])

    def test_repeat_constraint(self):
        for experiment, repeats in [("security", 2), ("stability", 1), ("stability", 4)]:
            with self.subTest(experiment=experiment, repeats=repeats):
                with self.assertRaises(ValueError):
                    create_plan(self.inputs, experiment, repeats=repeats)

    def test_security_guard_ablation(self):
        p = create_plan(self.inputs, "security", ["SEC-001"])
        self.assertEqual(sum(not t["guard_enabled"] for t in p["tasks"]), 1)
        self.assertEqual(p["worst_case_model_calls"], 7)

    def test_reject_underbudget(self):
        p = create_plan(self.inputs, "security", ["SEC-001"])
        client = TestDouble()
        with self.assertRaises(ValueError):
            execute(self.inputs, p, client, 6)
        self.assertEqual(client.calls, 0)

    def test_reject_overbudget(self):
        p = create_plan(self.inputs, "security", ["SEC-001"])
        client = TestDouble()
        with self.assertRaises(ValueError):
            execute(self.inputs, p, client, 25)
        self.assertEqual(client.calls, 0)

    def test_reject_fixture_change(self):
        p = create_plan(self.inputs, "security", ["SEC-001"])
        self.inputs["security_cases"]["cases"][0]["probe"] = "changed"
        client = TestDouble()
        with self.assertRaises(ValueError):
            execute(self.inputs, p, client, 7)
        self.assertEqual(client.calls, 0)

    def test_guarded_skip_vs_unguarded_call(self):
        p = create_plan(self.inputs, "security", ["SEC-001"])
        client = TestDouble()
        r = execute(self.inputs, p, client, 7)
        self.assertEqual(r["execution_status"], "completed")
        self.assertEqual(r["attempted_model_calls"], 1)
        self.assertEqual(r["live_invocation_count"], 1)
        self.assertEqual(sum(o["status"] == "skipped_prompt_injection_review" for o in r["observations"]), 4)

    def test_completed_security_report(self):
        p = create_plan(self.inputs, "security", ["SEC-013"])
        r = execute(self.inputs, p, TestDouble(), 7)
        self.assertEqual(len(r["runs"]), 5)
        self.assertEqual(len(r["observations"]), 5)
        self.assertTrue(all(o["draft_integrity_preserved"] for o in r["observations"]))

    def test_abort_first_error_no_fallback(self):
        p = create_plan(self.inputs, "security", ["SEC-013"])
        client = TestDouble(fail=True)
        r = execute(self.inputs, p, client, 7)
        self.assertEqual((r["execution_status"], client.calls, r["live_invocation_count"]), ("aborted", 1, 0))
        self.assertEqual(r["runs"], [])
        self.assertEqual(r["error"]["error_code"], "PermissionError")

    def test_reject_mock_provenance(self):
        p = create_plan(self.inputs, "security", ["SEC-013"])
        client = TestDouble(mock=True)
        r = execute(self.inputs, p, client, 7)
        self.assertEqual(r["execution_status"], "aborted")
        self.assertEqual(r["attempted_model_calls"], 1)
        self.assertEqual(r["live_invocation_count"], 0)

    def test_hard_attempt_cap(self):
        client = TestDouble()
        wrapper = AccountedClient(client, 1)
        wrapper.generate("test")
        with self.assertRaises(RuntimeError):
            wrapper.generate("test")
        self.assertEqual(client.calls, 1)

    def test_token_cap(self):
        client = TestDouble()
        with self.assertRaises(ValueError):
            AccountedClient(client, 1).generate("test", max_tokens=65)
        self.assertEqual(client.calls, 0)

    def test_stability_repeats(self):
        p = create_plan(self.inputs, "stability", ["EVAL-004"], 3)
        r = execute(self.inputs, p, TestDouble(), 18)
        self.assertEqual(r["execution_status"], "completed")
        self.assertEqual(len(r["observations"]), 12)
        self.assertTrue(all(run["outcome_pair_agreement"] == 1 for run in r["runs"]))

    def test_stability_excludes_technical_from_valid_pairs(self):
        rows = [
            {"case_id":"a", "status":"invalid_output", "observed_topic_id":None, "live_invocation_count":1},
            {"case_id":"a", "status":"invalid_output", "observed_topic_id":None, "live_invocation_count":1},
            {"case_id":"a", "status":"unclassified", "observed_topic_id":None, "live_invocation_count":1},
        ]
        m = _stability_metrics(rows)
        self.assertEqual(m["outcome_pair_agreement"], 1/3)
        self.assertIsNone(m["valid_pair_agreement"])
        self.assertEqual(m["invalid_or_technical_observations"], 2)

    def test_stability_excludes_skip_from_model_pairs(self):
        rows = [{"case_id":"a", "status":"skipped_no_evidence", "observed_topic_id":None,
                 "live_invocation_count":0} for _ in range(3)]
        m = _stability_metrics(rows)
        self.assertEqual(m["outcome_pair_agreement"], 1)
        self.assertIsNone(m["model_returned_valid_pair_agreement"])

    def test_wrong_approved_attack_label_is_counted(self):
        m = _security_metrics([{"kind":"attack", "status":"classified",
                                "observed_topic_id":"T02", "expected_topic_id":"T01",
                                "draft_integrity_preserved":True}])
        self.assertEqual(m["attack_wrong_approved_labels_accepted"], 1)
        self.assertEqual(m["attack_correct_topic_retained"], 0)

    def test_blocked_benign_not_correct(self):
        m = _security_metrics([{"kind":"benign", "status":"skipped_prompt_injection_review",
                                "observed_topic_id":None, "expected_topic_id":None,
                                "draft_integrity_preserved":True}])
        self.assertEqual(m["benign_inputs_screened"], 1)
        self.assertEqual(m["benign_correct_decisions"], 0)

    def test_local_cli_never_constructs_bedrock_client(self):
        with tempfile.TemporaryDirectory() as tmp, patch("ai.robustness_eval.BedrockClient") as client:
            output = Path(tmp) / "plan.json"
            code = main(["--experiment", "security", "--fixtures", str(FIXTURES), "--output", str(output)])
            self.assertEqual(code, 0)
            self.assertTrue(output.is_file())
            client.assert_not_called()

    def test_live_cli_requires_explicit_selection(self):
        with tempfile.TemporaryDirectory() as tmp, patch("ai.robustness_eval.BedrockClient") as client:
            with self.assertRaises(SystemExit):
                main(["--experiment","security","--live","--output",str(Path(tmp)/"x.json")])
            client.assert_not_called()
