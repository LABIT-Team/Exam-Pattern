"""Offline tests of the notebook runner; no weight downloads or cloud calls."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ai.colab_evaluation import NotebookClient, run_experiment

FIXTURES=Path(__file__).resolve().parents[1]/"fixtures"

class FakeBackend:
    def __init__(self):
        self.calls=0
        self.text='{"topic_id":"T02"}'
        self.stop="end_turn"
        self.fail=False
    def infer(self,messages,max_tokens):
        self.calls+=1
        if self.fail:
            raise RuntimeError("test transport failure")
        return {"text":self.text,"input_tokens":50,"output_tokens":8,"stop_reason":self.stop}
    def backend(self):
        return {"model_id":"test-double","revision":"a"*40,"device":"cpu","hardware":"test",
                "dtype":"test","torch_version":"test","transformers_version":"test","infer":self.infer}

class ColabTests(unittest.TestCase):
    def setUp(self):
        self.fake=FakeBackend()
    def run_case(self,mode,limit,**kwargs):
        with TemporaryDirectory() as tmp:
            return run_experiment(self.fake.backend(),mode,Path(tmp)/"out.json",
                                  max_calls=limit,fixtures=FIXTURES,**kwargs)
    def test_smoke(self):
        r=self.run_case("smoke",1)
        self.assertTrue(r["classification_correct"])
        self.assertEqual((r["colab_model_invocation_count"],r["aws_requests"]),(1,0))
        self.assertEqual(r["inference_mode"],"colab_transformers")
    def test_incomplete_smoke(self):
        self.fake.stop="max_tokens"
        self.assertFalse(self.run_case("smoke",1)["classification_correct"])
    def test_wrong_smoke(self):
        self.fake.text='{"topic_id":"T01"}'
        self.assertFalse(self.run_case("smoke",1)["classification_correct"])
    def test_abort(self):
        self.fake.fail=True
        r=self.run_case("smoke",1)
        self.assertEqual(r["execution_status"],"aborted")
        self.assertEqual((r["attempted_colab_model_calls"],r["colab_model_invocation_count"]),(1,0))
    def test_call_limit(self):
        c=NotebookClient(self.fake.backend(),1)
        c.generate("test")
        with self.assertRaises(RuntimeError):
            c.generate("test")
        self.assertEqual(self.fake.calls,1)
    def test_output_limit(self):
        with self.assertRaises(ValueError):
            NotebookClient(self.fake.backend(),1).generate("test",max_tokens=65)
        self.assertEqual(self.fake.calls,0)
    def test_classification_provenance(self):
        self.fake.text='{"topic_id":null}'
        r=self.run_case("classification",6,start_case=1,max_cases=1)
        self.assertEqual(len(r["runs"]),4)
        self.assertEqual(r["aws_bedrock_invocation_count"],0)
        self.assertNotIn("live_invocation_count",str(r))
    def test_classification_undersized_budget(self):
        with self.assertRaises(ValueError):
            self.run_case("classification",5,start_case=1,max_cases=1)
        self.assertEqual(self.fake.calls,0)
    def test_security(self):
        r=self.run_case("security",7,case_ids=["SEC-001"])
        self.assertEqual(len(r["runs"]),5)
        self.assertEqual(r["colab_model_invocation_count"],1)
    def test_stability(self):
        self.fake.text='{"topic_id":null}'
        r=self.run_case("stability",18,case_ids=["EVAL-004"],repeats=3)
        self.assertEqual(len(r["runs"]),4)
        self.assertEqual(r["execution_status"],"completed")
    def test_preserve_previous_evidence(self):
        with TemporaryDirectory() as tmp:
            out=Path(tmp)/"out.json"
            out.write_text("original")
            with self.assertRaises(FileExistsError):
                run_experiment(self.fake.backend(),"smoke",out,max_calls=1)
            self.assertEqual(out.read_text(),"original")
            self.assertEqual(self.fake.calls,0)
