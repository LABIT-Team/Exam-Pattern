import unittest

from ai.bedrock_client import BedrockClient
from ai.demo_inference import evaluate_smoke
from ai.mock_client import MockClient


class FakeRuntime:
    def __init__(self, response):
        self.response = response
        self.requests = []

    def converse(self, **kwargs):
        self.requests.append(kwargs)
        return self.response


class ClientTests(unittest.TestCase):
    def test_live_request_shape_and_metadata(self):
        runtime = FakeRuntime({
            "output": {"message": {"content": [{"text": '{"topic_id":"T02"}'}]}},
            "usage": {"inputTokens": 16, "outputTokens": 7},
            "metrics": {"latencyMs": 20},
            "stopReason": "end_turn",
        })
        client = BedrockClient(model_id="test-model", runtime=runtime)
        result = evaluate_smoke(client)
        self.assertEqual(len(runtime.requests), 1)
        self.assertEqual(runtime.requests[0]["modelId"], "test-model")
        self.assertEqual(runtime.requests[0]["inferenceConfig"],
                         {"maxTokens": 64, "temperature": 0})
        self.assertTrue(result["classification_correct"])
        self.assertFalse(result["is_mock"])
        self.assertEqual(result["input_tokens"], 16)
        self.assertEqual(result["latency_ms"], 20)

    def test_mock_result_is_explicit_and_has_no_real_usage(self):
        result = evaluate_smoke(MockClient())
        self.assertTrue(result["is_mock"])
        self.assertTrue(result["classification_correct"])
        self.assertIsNone(result["input_tokens"])
        self.assertIsNone(result["latency_ms"])

    def test_malformed_mock_output(self):
        result = evaluate_smoke(MockClient("invalid JSON"))
        self.assertFalse(result["valid_json"])
        self.assertFalse(result["classification_correct"])

    def test_wrong_topic(self):
        result = evaluate_smoke(MockClient('{"topic_id":"T01"}'))
        self.assertTrue(result["valid_json"])
        self.assertFalse(result["classification_correct"])

    def test_empty_prompt_and_invalid_token_limit(self):
        client = BedrockClient(runtime=FakeRuntime({}))
        with self.assertRaises(ValueError):
            client.generate(" ")
        with self.assertRaises(ValueError):
            client.generate("test", max_tokens=513)

    def test_empty_model_response(self):
        client = BedrockClient(runtime=FakeRuntime({"output": {"message": {"content": []}}}))
        with self.assertRaises(ValueError):
            client.generate("test")


if __name__ == "__main__":
    unittest.main()
