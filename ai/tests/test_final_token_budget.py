"""Regression for the live v1 pilot's observed length-stop failure.
All generated responses below use an injected local transport, not AWS.
"""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ai.benchmark_audit import FIXTURES,canonical_hash,read
from ai.classifier import classify_exam,validate_output_budget
from ai.final_eval import ARMS,MODEL_ID,OUTPUT_TOKENS,build_plan,classify_one,load_plan,write_new,_document
from ai.level1_eval import ENRICHMENT
from ai.mantle_client import MantleClient,MantleInferenceError
from ai.prompting import METHOD_C
from ai.veritas_level1 import classify_level1
from ai.veritas_level3 import classify_level3

S=read(FIXTURES/"syllabus.json")
E=read(ENRICHMENT)
CASE={"id":"DEV-TOKEN-TEST","prompt":"Trace a binary search for a value in an ordered collection."}


class Transport:
    def __init__(self,*,length=False,count=180):
        self.requests=[]
        self.length=length
        self.count=count
    def __call__(self,payload):
        self.requests.append(deepcopy(payload))
        data=json.loads(payload["messages"][-1]["content"])
        choice=min(data["evidence_candidates"],key=lambda row:row["topic_id"])
        if "exact contiguous" in payload["messages"][0]["content"]:
            response={"topic_id":choice["topic_id"],"field":"name","quote":choice["name"]}
        else:
            response={"topic_id":choice["topic_id"]}
        return 200,json.dumps({"model":MODEL_ID,"usage":{"prompt_tokens":200,"completion_tokens":self.count,
                  "completion_tokens_details":{"reasoning_tokens":min(160,self.count)}},
            "choices":[{"finish_reason":"length" if self.length else "stop",
                        "message":{"role":"assistant","content":json.dumps(response)}}]}).encode()


class TokenBudgetRegression(unittest.TestCase):
    def test_legacy_limits_unchanged(self):
        d=_document(CASE,S)
        for f,extra in ((classify_exam,{"method":METHOD_C}),
                        (classify_level1,{"enrichment":E,"max_questions":1,"max_calls":1}),
                        (classify_level3,{"enrichment":E,"max_questions":1,"max_calls":2})):
            with self.subTest(f=f.__name__):
                with self.assertRaises(ValueError):
                    f(d,S,lambda *_:self.fail("generation called"),max_output_tokens=129,**extra)
        t=Transport()
        with self.assertRaises(ValueError):
            MantleClient(transport=t).generate("test",max_tokens=129)
        self.assertEqual(t.requests,[])

    def test_extended_ceiling_explicit_and_bounded(self):
        validate_output_budget(512,allow_extended_output=True)
        for invalid in (0,513,True):
            with self.assertRaises(ValueError):
                validate_output_budget(invalid,allow_extended_output=True)
            with self.assertRaises(ValueError):
                MantleClient(max_output_tokens=invalid)
        with self.assertRaises(ValueError):
            validate_output_budget(512,allow_extended_output="yes")

    def test_equal_request_cap_and_larger_usage_across_all_arms(self):
        for arm in ARMS:
            with self.subTest(arm=arm):
                t=Transport()
                client=MantleClient(transport=t,max_calls=2,max_output_tokens=512)
                out=classify_one(CASE,S,E,arm,client)
                self.assertEqual(out["status"],"classified")
                self.assertEqual(len(t.requests),2 if arm=="E4_verified" else 1)
                for request,call in zip(t.requests,out["calls"]):
                    self.assertEqual(request["max_completion_tokens"],OUTPUT_TOKENS)
                    self.assertEqual(call["requested_max_output_tokens"],512)
                    self.assertEqual(call["output_tokens"],180)
                    self.assertEqual(call["reasoning_tokens"],160)
                    self.assertTrue(call["final_text_present"])

    def test_length_stop_at_512_remains_invalid_no_retry(self):
        for arm in ARMS:
            t=Transport(length=True,count=512)
            client=MantleClient(transport=t,max_calls=2,max_output_tokens=512)
            out=classify_one(CASE,S,E,arm,client)
            self.assertEqual(out["status"],"invalid_output")
            self.assertIsNone(out["topic_id"])
            self.assertTrue(out["review_required"])
            self.assertEqual(out["generation_call_count"],1)
            self.assertEqual(out["calls"][0]["stop_reason"],"max_tokens")
            self.assertFalse(out["calls"][0]["final_text_present"])
            self.assertEqual(len(t.requests),1)

    def test_provider_cannot_exceed_512(self):
        t=Transport(count=513)
        client=MantleClient(transport=t,max_output_tokens=512)
        with self.assertRaises(MantleInferenceError):
            client.generate(json.dumps({"evidence_candidates":[{"topic_id":"T02","name":"Searching"}]}),max_tokens=512)
        self.assertEqual(client.attempts,1)
        self.assertEqual(client.returned,0)

    def test_versioned_plan_and_no_old_plan_mix(self):
        p=build_plan()
        self.assertEqual(p["plan"]["protocol_version"],"final-comparison-v2")
        self.assertEqual(p["plan"]["model"]["max_output_tokens"],512)
        self.assertEqual(p["plan"]["worst_case_pilot_calls"],16)
        self.assertEqual(p["plan"]["worst_case_holdout_calls"],384)
        self.assertEqual(p["plan"]["worst_case_pilot_output_token_budget"],8192)
        self.assertEqual(p["plan"]["worst_case_holdout_output_token_budget"],196608)
        p["plan"]["protocol_version"]="final-comparison-v1"
        p["plan"]["model"]["max_output_tokens"]=128
        p["plan_sha256"]=canonical_hash(p["plan"])
        with TemporaryDirectory() as d:
            root=Path(d)
            write_new(root/"plan.json",p)
            with self.assertRaises(ValueError):
                load_plan(root)
