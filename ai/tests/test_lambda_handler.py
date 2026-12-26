"""Offline tests of the internal Lambda entry point and deployment archive."""

from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from ai.bedrock_client import GenerationResult
from ai.build_lambda import FILES, build
from ai.lambda_handler import lambda_handler, process_event
from ai.segmentation import segment_exam

FIXTURES=Path(__file__).resolve().parents[1]/"fixtures"

def read(name):
    return json.loads((FIXTURES/name).read_text(encoding="utf-8"))


class Context:
    def __init__(self, remaining=120000):
        self.remaining=remaining
    def get_remaining_time_in_millis(self):
        return self.remaining


class FakeClient:
    """A local test double exercising the live-configured code path."""
    def __init__(self, text='{"topic_id":"T01"}', mock=False):
        self.text, self.mock=text,mock
        self.calls=[]
    def generate(self,prompt,**kwargs):
        self.calls.append((prompt,kwargs))
        return GenerationResult(self.text,"unit-test-only",self.mock,20,7,5,"end_turn")


class HandlerTests(unittest.TestCase):
    def setUp(self):
        self.smoke=read("lambda_smoke_event.json")
        self.segment=read("lambda_segment_event.json")
        self.document=self.segment["document"]
        self.event={"schema_version":"0.1","operation":"classify","document":self.document,
                    "syllabus":read("syllabus.json"),"method":"D","max_calls":3,
                    "question_id":segment_exam(self.document)["questions"][0]["id"]}
    
    def test_smoke_result(self):
        response=process_event(self.smoke)
        self.assertTrue(response["ok"])
        r=response["result"]
        self.assertTrue(r["is_mock"])
        self.assertEqual(r["method"],"D_veritas")
        self.assertEqual(r["processed_question_count"],8)
        self.assertEqual(r["counts"]["classified"],3)
        self.assertEqual(r["mock_invocation_count"],12)
        self.assertEqual(r["live_invocation_count"],0)

    def test_smoke_never_constructs_bedrock_client(self):
        with patch("ai.lambda_handler.BedrockClient",side_effect=AssertionError("unexpected live client")):
            self.assertTrue(process_event(self.smoke,live_enabled=True)["ok"])

    def test_smoke_rejects_injected_fields(self):
        response=process_event({**self.smoke,"document":self.document})
        self.assertEqual(response["error"]["code"],"INVALID_EVENT")

    def test_segment_result_matches_reference(self):
        response=process_event(self.segment)
        self.assertTrue(response["ok"])
        self.assertEqual(response["result"]["question_count"],4)
        self.assertEqual(response["result"]["inference_mode"],"not_invoked")
        self.assertEqual(response["result"]["live_invocation_count"],0)
        for q in response["result"]["questions"]:
            self.assertEqual(q["status"],"draft")
            self.assertIsNone(q["topic_id"])

    def test_core_contract_fields_preserved(self):
        q=process_event(self.segment)["result"]["questions"][0]
        self.assertTrue({"id","paper_id","prompt","status","topic_id"}<=set(q))
        self.assertEqual(q["source_pages"],[1])
        self.assertEqual(q["question_number"],"1(a)")

    def test_nonmock_segmentation_does_not_become_mock(self):
        self.segment["document"]["is_mock"]=False
        self.assertFalse(process_event(self.segment)["result"]["is_mock"])

    def test_no_input_mutation(self):
        before=deepcopy(self.segment)
        process_event(self.segment)
        self.assertEqual(self.segment,before)

    def test_invalid_root(self):
        self.assertEqual(process_event([])["error"]["code"],"INVALID_EVENT")

    def test_invalid_schema_version(self):
        self.smoke["schema_version"]="9"
        self.assertEqual(process_event(self.smoke)["error"]["code"],"INVALID_EVENT")

    def test_unknown_operation(self):
        self.smoke["operation"]="publish"
        self.assertEqual(process_event(self.smoke)["error"]["code"],"INVALID_EVENT")

    def test_oversized_event(self):
        self.segment["document"]["pages"][0]["text"]="x"*260000
        self.assertEqual(process_event(self.segment)["error"]["code"],"EVENT_TOO_LARGE")

    def test_document_text_limit(self):
        self.segment["document"]["pages"][0]["text"]="x"*65000
        self.assertEqual(process_event(self.segment)["error"]["code"],"INVALID_DOCUMENT")

    def test_nonmonotonic_pages(self):
        self.segment["document"]["pages"][1]["page_number"]=1
        self.assertEqual(process_event(self.segment)["error"]["code"],"INVALID_DOCUMENT")

    def test_mock_provenance_required(self):
        self.segment["document"].pop("is_mock")
        self.assertEqual(process_event(self.segment)["error"]["code"],"INVALID_DOCUMENT")

    def test_live_disabled_by_default(self):
        client=FakeClient()
        response=process_event(self.event,Context(),client=client)
        self.assertEqual(response["error"]["code"],"LIVE_DISABLED")
        self.assertEqual(client.calls,[])

    def test_event_cannot_enable_live(self):
        self.event["AI_ENABLE_LIVE"]=True
        self.assertEqual(process_event(self.event)["error"]["code"],"INVALID_EVENT")

    def test_lambda_env_default_disabled(self):
        with patch.dict(os.environ,{"AI_ENABLE_LIVE":"false"}):
            self.assertEqual(lambda_handler(self.event,Context())["error"]["code"],"LIVE_DISABLED")

    def test_live_requires_deadline(self):
        r=process_event(self.event,live_enabled=True,client=FakeClient())
        self.assertEqual(r["error"]["code"],"INSUFFICIENT_TIME")

    def test_live_remaining_time_checked(self):
        client=FakeClient()
        r=process_event(self.event,Context(15000),live_enabled=True,client=client)
        self.assertEqual(r["error"]["code"],"INSUFFICIENT_TIME")
        self.assertFalse(client.calls)

    def test_invalid_budget_rejected(self):
        self.event["max_calls"]=4
        r=process_event(self.event,Context(),live_enabled=True,client=FakeClient())
        self.assertEqual(r["error"]["code"],"INVALID_EVENT")

    def test_syllabus_course_mismatch(self):
        self.event["syllabus"]["course_id"]="OTHER"
        r=process_event(self.event,Context(),live_enabled=True,client=FakeClient())
        self.assertEqual(r["error"]["code"],"INVALID_SYLLABUS")

    def test_syllabus_mock_mismatch(self):
        self.event["syllabus"]["is_mock"]=False
        r=process_event(self.event,Context(),live_enabled=True,client=FakeClient())
        self.assertEqual(r["error"]["code"],"INVALID_SYLLABUS")

    def test_live_question_id_required_and_valid(self):
        self.event["question_id"]="unknown"
        r=process_event(self.event,Context(),live_enabled=True,client=FakeClient())
        self.assertEqual(r["error"]["code"],"QUESTION_NOT_FOUND")

    def test_live_configured_targeted_veritas_with_fake_adapter(self):
        client=FakeClient()
        r=process_event(self.event,Context(),live_enabled=True,client=client)
        self.assertTrue(r["ok"])
        self.assertEqual(r["result"]["live_invocation_count"],2)
        self.assertEqual(r["result"]["processed_question_count"],1)
        self.assertEqual(r["result"]["source_question_count"],4)
        self.assertEqual(r["result"]["unprocessed_question_count"],3)
        self.assertEqual(r["result"]["selected_question_id"],self.event["question_id"])
        self.assertEqual(len(client.calls),2)

    def test_live_rejects_mock_provenance(self):
        r=process_event(self.event,Context(),live_enabled=True,client=FakeClient(mock=True))
        self.assertEqual(r["error"]["code"],"INFERENCE_PROVENANCE_ERROR")

    def test_live_short_budget_abstains(self):
        self.event["max_calls"]=1
        r=process_event(self.event,Context(45000),live_enabled=True,client=FakeClient())
        self.assertTrue(r["ok"])
        q=r["result"]["questions"][0]
        self.assertIsNone(q["topic_id"])
        self.assertEqual(q["classification"]["status"],"skipped_budget")

    def test_live_error_no_retry_or_sensitive_message(self):
        class ServiceFailure(Exception):
            response={"Error":{"Code":"ThrottlingException","Message":"sensitive request context"}}
        class FailureClient:
            calls=0
            def generate(self,*args,**kwargs):
                self.calls+=1
                raise ServiceFailure("sensitive request context")
        client=FailureClient()
        r=process_event(self.event,Context(),live_enabled=True,client=client)
        self.assertEqual(client.calls,1)
        self.assertEqual(r["error"]["code"],"INFERENCE_FAILED")
        self.assertEqual(r["error"]["service_error"],"ThrottlingException")
        self.assertNotIn("sensitive",json.dumps(r))

    def test_baseline_live_one_call(self):
        self.event["method"]="A"
        client=FakeClient()
        r=process_event(self.event,Context(45000),live_enabled=True,client=client)
        self.assertTrue(r["ok"])
        self.assertEqual(len(client.calls),1)


class PackagingTests(unittest.TestCase):
    def test_allowlist_excludes_sensitive_or_development_files(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"lambda.zip"
            build(path)
            with zipfile.ZipFile(path) as z:
                self.assertEqual(tuple(z.namelist()),FILES)
                self.assertNotIn("ai/fixtures/ground_truth.json",z.namelist())
                self.assertNotIn("ai/tests/test_veritas.py",z.namelist())
                self.assertFalse(any("results/" in name or "__pycache__" in name for name in z.namelist()))

    def test_repeatable_package(self):
        with tempfile.TemporaryDirectory() as temp:
            first=build(Path(temp)/"one.zip")
            second=build(Path(temp)/"two.zip")
            self.assertEqual(first["sha256"],second["sha256"])

    def test_extracted_artifact_imports_and_smoke_runs(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"lambda.zip"
            output=Path(temp)/"extracted"
            build(path)
            with zipfile.ZipFile(path) as z:
                z.extractall(output)
            env={k:v for k,v in os.environ.items() if k!="PYTHONPATH"}
            command=[sys.executable,"-c",
                     "import json; from ai.lambda_handler import lambda_handler; "
                     "r=lambda_handler({'schema_version':'0.1','operation':'smoke_test'},None); "
                     "print(json.dumps([r['ok'],r['result']['mock_invocation_count'],r['result']['live_invocation_count']]))"]
            run=subprocess.run(command,cwd=output,env=env,capture_output=True,text=True,check=True,timeout=15)
            self.assertEqual(json.loads(run.stdout),[True,12,0])


if __name__=="__main__":
    unittest.main()
