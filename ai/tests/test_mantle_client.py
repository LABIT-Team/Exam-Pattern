"""Offline behavioral tests with synthetic Chat Completions responses."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from ai.classifier import OutputValidationError, validate_model_output, classify_exam
from ai.mantle_client import MantleClient, MantleInferenceError, MODEL_ID
from ai.mantle_smoke import main, run_method_c


def response(text='{"topic_id":"T02"}'):
    # Match the successful provider interface. No raw model reasoning retained.
    return {
        "object": "chat.completion", "model": MODEL_ID,
        "choices": [{"index": 0, "finish_reason": "stop",
                     "message": {"role": "assistant", "content": text}}],
        "usage": {"prompt_tokens": 544, "completion_tokens": 37, "total_tokens": 581},
    }


class Transport:
    def __init__(self, data=None, status=200):
        self.data = response() if data is None else data
        self.status = status
        self.calls = []

    def __call__(self, payload):
        self.calls.append(deepcopy(payload))
        raw = self.data if isinstance(self.data, bytes) else json.dumps(self.data).encode()
        return self.status, raw


class MantleTests(unittest.TestCase):
    def test_request_and_metadata(self):
        transport = Transport()
        client = MantleClient(transport=transport)
        result = client.generate("Question data", system_prompt="System rules", max_tokens=64)
        self.assertEqual(transport.calls, [{
            "model": MODEL_ID, "messages": [
                {"role": "system", "content": "System rules"},
                {"role": "user", "content": "Question data"}],
            "reasoning_effort": "low", "max_completion_tokens": 64,
            "temperature": 0, "stream": False,
        }])
        self.assertEqual(result.text, '{"topic_id":"T02"}')
        self.assertEqual(result.stop_reason, "end_turn")
        self.assertFalse(result.is_mock)
        self.assertEqual((result.input_tokens, result.output_tokens), (544, 37))
        self.assertEqual((client.attempts, client.returned), (1, 1))
        self.assertEqual(client.last_diagnostics["api"], "chat_completions")

    def test_observed_markdown_wrapper_is_removed(self):
        client = MantleClient(transport=Transport(response('```json\n{\n  "topic_id": "T02"\n}\n```')))
        result = client.generate("test")
        self.assertEqual(validate_model_output(result.text, {"T02"}), "T02")

    def test_fence_does_not_bypass_validation(self):
        for raw in (
            'Here is JSON: ```json\n{"topic_id":"T02"}\n```',
            '```json\n{"topic_id":"T02","extra":1}\n```',
            '```json\n{"topic_id":"T02","topic_id":"T01"}\n```',
            '```json\n{"topic_id":"T99"}\n```',
            '```json\n{"topic_id":"T02"}\n```\nTrailing prose',
        ):
            with self.subTest(raw=raw):
                text = MantleClient(transport=Transport(response(raw))).generate("test").text
                with self.assertRaises(OutputValidationError):
                    validate_model_output(text, {"T02"})

    def test_incomplete_response_abstains_even_if_text_looks_valid(self):
        data = response()
        data["choices"][0]["finish_reason"] = "length"
        result = MantleClient(transport=Transport(data)).generate("test")
        self.assertEqual(result.stop_reason, "max_tokens")
        self.assertEqual(result.text, "")

    def test_provider_error_field_rejected(self):
        data = response()
        data["error"] = {"message": "failure"}
        with self.assertRaises(MantleInferenceError):
            MantleClient(transport=Transport(data)).generate("test")

    def test_budget_counts_failed_attempt_no_retry(self):
        transport = Transport(status=429)
        client = MantleClient(transport=transport)
        for _ in range(2):
            with self.assertRaises(MantleInferenceError):
                client.generate("test")
        self.assertEqual(len(transport.calls), 1)
        self.assertEqual((client.attempts, client.returned), (1, 0))

    def test_invalid_input_does_not_call_transport(self):
        transport = Transport()
        client = MantleClient(transport=transport)
        for prompt, tokens in ((" ", 64), ("okay", 0), ("okay", 129), ("x"*16001, 64)):
            with self.assertRaises(ValueError):
                client.generate(prompt, max_tokens=tokens)
        self.assertEqual(transport.calls, [])

    def test_wrong_model_rejected(self):
        data = response()
        data["model"] = "unexpected-model"
        with self.assertRaises(MantleInferenceError):
            MantleClient(transport=Transport(data)).generate("test")

    def test_invalid_token_counts_rejected(self):
        for count in (-1, True, 65, None):
            data = response()
            data["usage"]["completion_tokens"] = count
            with self.subTest(count=count), self.assertRaises(MantleInferenceError):
                MantleClient(transport=Transport(data)).generate("test", max_tokens=64)

    def test_no_tool_call_accepted(self):
        data = response()
        data["choices"][0]["message"]["tool_calls"] = [{"type": "function"}]
        result = MantleClient(transport=Transport(data)).generate("test")
        self.assertEqual(result.stop_reason, "unsupported_message")
        self.assertEqual(result.text, "")

    def test_reasoning_only_abstains_with_safe_diagnostics(self):
        data = response("")
        data["choices"][0]["message"]["reasoning_content"] = "Internal text"
        data["usage"]["completion_tokens_details"] = {"reasoning_tokens": 32}
        client = MantleClient(transport=Transport(data))
        result = client.generate("test")
        self.assertEqual(result.stop_reason, "no_assistant_message")
        self.assertEqual(result.text, "")
        self.assertFalse(client.last_diagnostics["final_text_present"])
        self.assertEqual(client.last_diagnostics["reasoning_tokens"], 32)
        self.assertNotIn("Internal text", json.dumps(client.last_diagnostics))

    def test_multiple_choices_abstain(self):
        data = response()
        data["choices"].append(deepcopy(data["choices"][0]))
        client = MantleClient(transport=Transport(data))
        result = client.generate("test")
        self.assertEqual(result.stop_reason, "multiple_choices")
        self.assertEqual(result.text, "")
        self.assertEqual(client.last_diagnostics["choice_count"], 2)

    def test_missing_message_preserves_review_flag_and_call_count(self):
        data = response()
        data["choices"] = []
        report = run_method_c(MantleClient(transport=Transport(data)))
        self.assertFalse(report["classification_correct"])
        self.assertTrue(report["result"]["questions"][0]["review_required"])
        self.assertIsNone(report["result"]["questions"][0]["topic_id"])
        self.assertEqual(report["result"]["live_invocation_count"], 1)
        self.assertEqual(report["provider_diagnostics"]["choice_count"], 0)

    def test_classifier_rejects_invalid_configurable_output_budget(self):
        for n in (False, 0, 129):
            with self.subTest(n=n), self.assertRaisesRegex(ValueError, "max_output_tokens"):
                classify_exam({}, {}, lambda _: None, max_output_tokens=n)

    def test_malformed_provider_response_rejected(self):
        with self.assertRaises(MantleInferenceError):
            MantleClient(transport=Transport(b"not json")).generate("test")

    def test_wrong_message_role_abstains(self):
        data = response()
        data["choices"][0]["message"]["role"] = "user"
        result = MantleClient(transport=Transport(data)).generate("test")
        self.assertEqual(result.stop_reason, "no_assistant_message")
        self.assertEqual(result.text, "")

    def test_method_c_adapter_compatible_with_synthetic_draft(self):
        transport = Transport(response('```json\n{"topic_id":"T02"}\n```'))
        client = MantleClient(transport=transport)
        report = run_method_c(client)
        self.assertEqual(transport.calls[0]["max_completion_tokens"], 128)
        self.assertEqual(report["output_token_limit_per_request"], 128)
        self.assertTrue(report["classification_correct"])
        self.assertEqual(report["request_attempts"], 1)
        data = report["result"]
        self.assertEqual(data["live_invocation_count"], 1)
        self.assertEqual(data["mock_invocation_count"], 0)
        self.assertEqual(data["questions"][0]["status"], "draft")
        self.assertEqual(data["questions"][0]["source_pages"], [1])

    def test_method_c_incomplete_result_flagged_for_review(self):
        data = response()
        data["choices"][0]["finish_reason"] = "length"
        report = run_method_c(MantleClient(transport=Transport(data)))
        question = report["result"]["questions"][0]
        self.assertFalse(report["classification_correct"])
        self.assertIsNone(question["topic_id"])
        self.assertTrue(question["review_required"])

    def test_cli_requires_explicit_live_and_profile(self):
        with patch("ai.mantle_smoke.verify_access", side_effect=AssertionError("No network")):
            with self.assertRaises(SystemExit):
                main([])

    def test_reasoning_text_is_not_used_as_final_answer(self):
        data = response('{"topic_id":"T02"}')
        data["choices"][0]["message"]["reasoning_content"] = '{"topic_id":"T01"}'
        result = MantleClient(transport=Transport(data)).generate("test")
        self.assertEqual(validate_model_output(result.text, {"T01","T02"}), "T02")

    def test_refusal_or_content_filter_abstains(self):
        for refusal in (True, False):
            data = response()
            if refusal:
                data["choices"][0]["message"]["refusal"] = "refused"
            else:
                data["choices"][0]["finish_reason"] = "content_filter"
            result = MantleClient(transport=Transport(data)).generate("test")
            self.assertNotEqual(result.stop_reason, "end_turn")
            self.assertEqual(result.text, "")


if __name__ == "__main__":
    unittest.main()
