"""Offline transport-double verification; no model or AWS calls."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ai.local_evaluation import OllamaClient, localize, run_smoke, main

MODEL = "qwen2.5:1.5b"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


class Transport:
    def __init__(self):
        self.calls = []
        self.digest = "a" * 64
        self.tag = MODEL
        self.remote = False
        self.reason = "stop"
        self.text = '{"topic_id":"T02"}'
        self.error = False
    def __call__(self, path, data=None):
        self.calls.append((path, data))
        if path == "/api/tags":
            return {"models":[{"name": self.tag, "digest":self.digest,
                               "remote_host":"remote" if self.remote else None}]}
        if path == "/api/version":
            return {"version":"test-double"}
        if self.error:
            raise OSError("test endpoint unavailable")
        return {"model":MODEL, "done":True, "done_reason":self.reason,
                "message":{"content":self.text}, "prompt_eval_count":25, "eval_count":8}


class LocalEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.transport = Transport()
        self.client = OllamaClient(MODEL, 1, transport=self.transport)

    def test_preflight_and_smoke(self):
        self.client.preflight()
        result = run_smoke(self.client)
        self.assertTrue(result["classification_correct"])
        self.assertEqual(self.client.attempts, 1)
        request = self.transport.calls[-1][1]
        self.assertEqual(request["options"]["num_predict"],64)
        self.assertEqual(request["options"]["temperature"],0)
        self.assertFalse(request["stream"])
        self.assertNotIn("format",request)

    def test_reject_unknown_tag(self):
        with self.assertRaises(ValueError):
            OllamaClient("cloud-model",1)

    def test_reject_missing_model(self):
        self.transport.tag = "wrong"
        with self.assertRaises(ValueError):
            self.client.preflight()
        self.assertEqual(self.client.attempts,0)

    def test_reject_remote_tag(self):
        self.transport.remote=True
        with self.assertRaises(ValueError):
            self.client.preflight()

    def test_digest_changes_rejected(self):
        self.client.preflight()
        self.transport.digest="b"*64
        with self.assertRaises(ValueError):
            self.client.preflight()

    def test_requires_preflight(self):
        with self.assertRaises(ValueError):
            self.client.generate("test")

    def test_request_budget(self):
        self.client.preflight()
        self.client.generate("test")
        with self.assertRaises(RuntimeError):
            self.client.generate("test")
        self.assertEqual(self.client.attempts,1)

    def test_output_budget(self):
        self.client.preflight()
        with self.assertRaises(ValueError):
            self.client.generate("test",max_tokens=65)
        self.assertEqual(self.client.attempts,0)

    def test_no_retry_after_transport_error(self):
        self.client.preflight()
        self.transport.error=True
        with self.assertRaises(OSError):
            self.client.generate("test")
        self.assertEqual((self.client.attempts,self.client.returned),(1,0))

    def test_incomplete_response_not_correct(self):
        self.client.preflight()
        self.transport.reason="length"
        self.assertFalse(run_smoke(self.client)["classification_correct"])

    def test_invalid_json_not_correct(self):
        self.client.preflight()
        self.transport.text="T02"
        self.assertFalse(run_smoke(self.client)["classification_correct"])

    def test_recursive_local_provenance(self):
        report = localize({"inference_mode":"live","live_invocation_count":2,
                           "runs":[{"usage":{"live_invocation_count":2}}]})
        self.assertEqual(report["inference_mode"],"local")
        self.assertEqual(report["local_model_invocation_count"],2)
        self.assertNotIn("live_invocation_count",report["runs"][0]["usage"])

    def _run(self,args,budget):
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            out=Path(tmp)/"result.json"
            client=OllamaClient(MODEL,budget,transport=self.transport)
            with patch("ai.local_evaluation.OllamaClient",return_value=client):
                code=main(args+["--model",MODEL,"--max-calls",str(budget),"--fixtures",str(FIXTURES),"--output",str(out)])
            return code,json.loads(out.read_text())

    def test_cli_smoke_provenance(self):
        code,r=self._run(["--experiment","smoke"],1)
        self.assertEqual(code,0)
        self.assertEqual(r["provider"],"ollama_local")
        self.assertEqual(r["aws_requests"],0)
        self.assertEqual(r["local_model_invocation_count"],1)

    def test_cli_classification_uses_all_four_methods(self):
        self.transport.text='{"topic_id":null}'
        code,r=self._run(["--experiment","classification","--start-case","1","--max-cases","1"],6)
        self.assertEqual(code,0)
        self.assertEqual(len(r["runs"]),4)
        self.assertEqual(r["execution_status"],"completed")
        self.assertEqual(r["aws_bedrock_invocation_count"],0)
        self.assertNotIn("live_invocation_count",json.dumps(r))

    def test_cli_security_preserves_guard_arms(self):
        code,r=self._run(["--experiment","security","--case-ids","SEC-001"],7)
        self.assertEqual(code,0)
        self.assertEqual(len(r["runs"]),5)
        self.assertEqual(r["local_model_invocation_count"],1)
        self.assertEqual(r["aws_requests"],0)

    def test_cli_records_abort_and_attempt(self):
        self.transport.error=True
        code,r=self._run(["--experiment","smoke"],1)
        self.assertEqual(code,1)
        self.assertEqual(r["execution_status"],"aborted")
        self.assertEqual(r["attempted_local_model_calls"],1)
        self.assertEqual(r["local_model_invocation_count"],0)
