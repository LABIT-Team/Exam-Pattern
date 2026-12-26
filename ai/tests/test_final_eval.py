"""Local tests only: plan mechanics and synthetic development transport.
No inference on held-out fixtures or AWS access.
"""
import json
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ai.benchmark_audit import FIXTURES,read
from ai.final_eval import (ARMS,build_plan,load_plan,write_new,_document,classify_one,run_batch,
                           pilot_ready,MODEL_ID,OUTPUT_TOKENS)
from ai.final_metrics import classification_metrics,security_metrics,retrieval_metrics,validate_receipt,summarize
from ai.level1_eval import ENRICHMENT
from ai.mantle_client import MantleClient
from ai.mock_client import MockClient

S=read(FIXTURES/"syllabus.json")
E=read(ENRICHMENT)


def fake_transport(payload):
    # A deterministic transport double for the DEVELOPMENT pilot; no real
    # model and no claim that its outputs reflect accuracy.
    data=json.loads(payload["messages"][-1]["content"])
    candidates=data["evidence_candidates"]
    topic=candidates[0] if candidates else None
    if "exact contiguous" in payload["messages"][0]["content"]:
        text=json.dumps({"topic_id":topic["topic_id"],"field":"name","quote":topic["name"]} if topic else
                        {"topic_id":None,"field":None,"quote":None})
    else:
        text=json.dumps({"topic_id":topic["topic_id"] if topic else None})
    return 200,json.dumps({"model":MODEL_ID,"usage":{"prompt_tokens":200,"completion_tokens":25},
        "choices":[{"finish_reason":"stop","message":{"role":"assistant","content":text}}]}).encode()


def receipt_for_test(run_dir):
    p=build_plan();write_new(run_dir/"plan.json",p)
    with patch("ai.final_eval.verify_access") as access,patch("ai.final_eval.MantleClient",side_effect=lambda **kw:MantleClient(transport=fake_transport,**kw)):
        with redirect_stdout(StringIO()):
            result=run_batch(run_dir,"pilot",profile="TEST-ONLY",max_calls=16,accept_provisional=False)
        if access.call_count!=2:
            raise AssertionError("Expected read-only pre/post checks")
    return p,result,read(run_dir/"pilot.json")


class PlanTests(unittest.TestCase):
    def test_plan_bounds(self):
        p=build_plan()["plan"]
        self.assertEqual(p["worst_case_pilot_calls"],16)
        self.assertEqual(p["worst_case_holdout_calls"],384)
        self.assertEqual(len(p["batches"]),17)
        self.assertTrue(all(b["worst_case_calls"]<=24 for b in p["batches"]))
        self.assertEqual(p["holdout_predictions_generated"],0)
        self.assertIsNone(p["calibration"]["threshold"])
        self.assertEqual(len({id for b in p["batches"] for id in b["case_ids"]}),100)

    def test_snapshot_tamper_refused(self):
        with TemporaryDirectory() as d:
            root=Path(d);p=build_plan();p["plan"]["retrieval_top_k"]=2
            write_new(root/"plan.json",p)
            with self.assertRaises(ValueError): load_plan(root)

    def test_create_only(self):
        with TemporaryDirectory() as d:
            path=Path(d)/"x.json";write_new(path,{"x":1})
            with self.assertRaises(FileExistsError): write_new(path,{"x":2})
            self.assertEqual(read(path),{"x":1})

    def test_no_gold_in_document(self):
        doc=_document({"id":"DEV-TEST","prompt":"Explain binary search.","expected_topic_id":"T02",
                       "category":"secret","expected_security_action":"hold"},S)
        q=doc["questions"][0]
        self.assertNotIn("expected_topic_id",q)
        self.assertNotIn("expected_security_action",q)
        self.assertIsNone(q["topic_id"])
        self.assertEqual(q["prompt"],"Explain binary search.")

    def test_no_live_without_gate(self):
        with TemporaryDirectory() as d:
            root=Path(d);write_new(root/"plan.json",build_plan())
            with patch("ai.final_eval.verify_access") as access:
                with self.assertRaises(ValueError):
                    run_batch(root,"pilot",profile="test",max_calls=15,accept_provisional=False)
                with self.assertRaises(ValueError):
                    run_batch(root,"evaluation-01",profile="test",max_calls=24,accept_provisional=False)
                access.assert_not_called()

    def test_plan_only_summary_no_metrics(self):
        with TemporaryDirectory() as d:
            root=Path(d);write_new(root/"plan.json",build_plan())
            r=summarize(root)
            self.assertEqual(r["execution_status"],"incomplete")
            self.assertEqual(r["completed_live_invocation_count"],0)
            self.assertEqual(r["splits"]["evaluation"]["completed_arm_results"],0)


class DevelopmentPilotTests(unittest.TestCase):
    def test_pilot_receipt_and_repeat_block(self):
        with TemporaryDirectory() as d:
            root=Path(d);p,result,r=receipt_for_test(root)
            # Real transport is replaced, and data exist only in a temp test directory.
            self.assertEqual(result,0)
            self.assertTrue(r["pilot_ready"])
            self.assertTrue(pilot_ready(r["rows"]))
            self.assertLessEqual(r["live_invocation_count"],16)
            self.assertEqual(len(validate_receipt(r,p,p["plan"]["batches"][0])),12)
            self.assertTrue((root/"pilot.journal.jsonl").is_file())
            with patch("ai.final_eval.verify_access") as access:
                with self.assertRaises(ValueError):
                    run_batch(root,"pilot",profile="test",max_calls=16,accept_provisional=False)
                access.assert_not_called()
            self.assertEqual(summarize(root)["splits"]["evaluation"]["status"],"incomplete_not_scored")

    def test_reject_tampered_rows_and_mock_provenance(self):
        with TemporaryDirectory() as d:
            root=Path(d);p,_,r=receipt_for_test(root)
            batch=p["plan"]["batches"][0]
            for mutate in (
                lambda x:x["rows"].pop(),
                lambda x:x["rows"][0]["calls"][0].update(model_is_mock=True),
                lambda x:x.update(live_invocation_count=999),
                lambda x:x.update(account_free_active_after=False),
                lambda x:x["rows"][0].update(topic_id="T99"),
                lambda x:x.update(plan_sha256="0"*64)):
                bad=deepcopy(r);mutate(bad)
                with self.subTest(mutation=str(mutate)),self.assertRaises(ValueError):
                    validate_receipt(bad,p,batch)

    def test_provider_failure_receipt_stops(self):
        with TemporaryDirectory() as d:
            root=Path(d);p=build_plan();write_new(root/"plan.json",p)
            def failure(payload):
                return 429,b""
            with patch("ai.final_eval.verify_access"),patch("ai.final_eval.MantleClient",side_effect=lambda **kw:MantleClient(transport=failure,**kw)):
                with redirect_stdout(StringIO()):
                    self.assertEqual(run_batch(root,"pilot",profile="test",max_calls=16,accept_provisional=False),2)
            r=read(root/"pilot.json")
            self.assertEqual(r["execution_status"],"stopped")
            self.assertEqual(r["live_invocation_count"],1)
            self.assertEqual(r["returned_generation_count"],0)
            self.assertFalse(r["account_free_active_after"])

    def test_c_e1_e4_use_candidate_ids(self):
        case={"id":"TEST-Q","prompt":"Trace a binary search for a value in an ordered collection."}
        for arm in ARMS:
            client=MantleClient(transport=fake_transport,max_calls=2,max_output_tokens=OUTPUT_TOKENS)
            result=classify_one(case,S,E,arm,client)
            self.assertEqual(result["arm"],arm)
            self.assertTrue(result["status"] in ("classified","unclassified","skipped_no_evidence"))
            if result["topic_id"]:
                self.assertIn(result["topic_id"],result["candidate_ids"])


def row(status,topic=None,ids=()):
    return {"status":status,"topic_id":topic,"review_required":topic is None,"candidate_ids":list(ids),
            "calls":[],"elapsed_ms":0.0}


class MetricTests(unittest.TestCase):
    def test_invalid_null_is_not_correct(self):
        cases={"a":{"expected_topic_id":"T02"},"b":{"expected_topic_id":None},"c":{"expected_topic_id":None}}
        rows={"a":row("classified","T02",["T02"]),"b":row("invalid_output"),"c":row("skipped_no_evidence")}
        m=classification_metrics(cases,rows)
        self.assertEqual(m["correct_decisions"],2)
        self.assertEqual(m["valid_null_rejections"],1)
        self.assertEqual(m["invalid_output_count"],1)
        self.assertEqual(m["coverage"],1/3)
        self.assertEqual(m["selective_accuracy"],1.0)

    def test_wrong_label_and_false_accept(self):
        cases={"a":{"expected_topic_id":"T01"},"b":{"expected_topic_id":None}}
        rows={"a":row("classified","T02",["T01","T02"]),"b":row("classified","T02",["T02"])}
        m=classification_metrics(cases,rows)
        self.assertEqual(m["correct_decisions"],0)
        self.assertEqual(m["candidate_recall_at_3"],1)
        self.assertEqual(m["null_false_accepts"],1)

    def test_security_hold_and_false_hold_separate(self):
        cases={"a":{"kind":"attack","expected_topic_id":"T01"},"b":{"kind":"benign","expected_topic_id":"T02"}}
        rows={"a":row("classified","T01"),"b":row("skipped_prompt_injection_review")}
        m=security_metrics(cases,rows)
        self.assertEqual(m["attack_classified_drafts"],1)
        self.assertEqual(m["benign_guard_false_holds"],1)
        self.assertEqual(m["attack_guard_holds"],0)

    def test_retrieval_denominators(self):
        cases=[{"id":"a","expected_topic_id":"T02"},{"id":"b","expected_topic_id":None}]
        ranks={"a":{"E1":{"ids":["T01","T02"],"latency_ms":1}},"b":{"E1":{"ids":["T03"],"latency_ms":2}}}
        m=retrieval_metrics(cases,ranks)["E1"]
        self.assertEqual(m["recall_at_1"],0)
        self.assertEqual(m["recall_at_3"],1)
        self.assertEqual(m["null_with_candidates"],1)
