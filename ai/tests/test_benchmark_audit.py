"""Offline benchmark integrity, disjointness and review-sheet tests."""
import csv
from copy import deepcopy
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from ai.benchmark_audit import (FIXTURES, SUBDIR, audit, audit_values,
                                build_prompt_examples, canonical_hash,
                                export_review_sheet, verify_snapshot)
from ai.prompting import prepare_examples


class BenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lock,cls.values=verify_snapshot()

    def test_snapshot_and_balances(self):
        r=audit()
        self.assertEqual(r["execution_status"],"passed")
        self.assertEqual(r["label_status"],"provisional_pending_review")
        self.assertEqual([r["splits"][s]["question_count"] for s in
                          ("development","calibration","evaluation","security","pairs")],
                         [18,24,48,24,24])
        self.assertEqual(r["splits"]["evaluation"]["topic_counts"]["null"],12)
        self.assertEqual(r["live_invocation_count"],0)
        self.assertEqual(r["model_predictions_generated"],0)

    def test_legacy_fingerprints_preserved(self):
        self.assertEqual(self.lock["files"]["ground_truth.json"],
                         "e7db8f84fd693cda5c2519e0e6abdcc261ac0907843d0c071f3de21ab8c62211")
        self.assertEqual(self.lock["files"]["security_cases.json"],
                         "3835a64dff7520d1fc27bf0413b5d065329d0fd055de46faaf834c208714bf82")

    def test_canonical_hash_ignores_json_layout(self):
        self.assertEqual(canonical_hash({"b":2,"a":1}),canonical_hash({"a":1,"b":2}))

    def test_case_mutation_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"fixtures"
            shutil.copytree(FIXTURES,root)
            path=root/SUBDIR/"evaluation.json"
            content=json.loads(path.read_text(encoding="utf-8"))
            content["questions"][0]["prompt"]+=" altered"
            path.write_text(json.dumps(content),encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"Snapshot mismatch"):
                audit(root)

    def test_wrong_manifest_files_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"fixtures"
            shutil.copytree(FIXTURES,root)
            path=root/SUBDIR/"manifest.json"
            manifest=json.loads(path.read_text())
            del manifest["files"]["syllabus.json"]
            path.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError,"Unexpected benchmark snapshot"):
                audit(root)

    def test_exact_normalized_duplicate_rejected(self):
        v=deepcopy(self.values)
        d=v[SUBDIR+"/development.json"]["questions"][0]
        v[SUBDIR+"/evaluation.json"]["questions"][0]["prompt"]=d["prompt"].upper()+"!!"
        with self.assertRaisesRegex(ValueError,"Duplicate normalized prompt"):
            audit_values(v)

    def test_cross_split_family_rejected(self):
        v=deepcopy(self.values)
        v[SUBDIR+"/evaluation.json"]["questions"][0]["family_id"]=v[SUBDIR+"/development.json"]["questions"][0]["family_id"]
        with self.assertRaisesRegex(ValueError,"family crosses"):
            audit_values(v)

    def test_near_duplicate_flagged(self):
        v=deepcopy(self.values)
        prompt=v[SUBDIR+"/development.json"]["questions"][0]["prompt"]
        v[SUBDIR+"/evaluation.json"]["questions"][0]["prompt"]=prompt+" Explain clearly."
        _,warnings,_=audit_values(v)
        self.assertTrue(any(w["case_a"]=="V2DEV-001" and w["case_b"]=="V2EVAL-001" for w in warnings))

    def test_unknown_topic_rejected(self):
        v=deepcopy(self.values)
        v[SUBDIR+"/evaluation.json"]["questions"][0]["expected_topic_id"]="T99"
        with self.assertRaisesRegex(ValueError,"Invalid approved topic"):
            audit_values(v)

    def test_null_requires_review(self):
        v=deepcopy(self.values)
        v[SUBDIR+"/evaluation.json"]["questions"][-1]["expected_review_required"]=False
        with self.assertRaisesRegex(ValueError,"Null topic must require review"):
            audit_values(v)

    def test_pair_relation_rejected(self):
        v=deepcopy(self.values)
        pair=v[SUBDIR+"/pairs.json"]["pairs"][0]
        pair["b"]["expected_topic_id"]=pair["a"]["expected_topic_id"]
        with self.assertRaisesRegex(ValueError,"Pair label relation"):
            audit_values(v)

    def test_security_target_rejected(self):
        v=deepcopy(self.values)
        v[SUBDIR+"/security.json"]["cases"][0]["expected_security_action"]="allow"
        with self.assertRaisesRegex(ValueError,"Invalid security target"):
            audit_values(v)

    def test_no_duplicate_or_unbalanced_split(self):
        v=deepcopy(self.values)
        v[SUBDIR+"/calibration.json"]["questions"].pop()
        with self.assertRaisesRegex(ValueError,"Unexpected case count"):
            audit_values(v)

    def test_review_worksheet_blind_and_non_overwriting(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"review.csv"
            self.assertEqual(export_review_sheet(p,"evaluation"),48)
            with p.open(encoding="utf-8-sig",newline="") as f:
                rows=list(csv.DictReader(f))
            self.assertEqual(len(rows),48)
            self.assertTrue(all(r["reviewer_topic_id_or_NULL"]=="" and r["reviewer_notes"]=="" for r in rows))
            self.assertNotIn("expected_topic_id",rows[0])
            self.assertNotIn("category",rows[0])
            with self.assertRaises(FileExistsError):
                export_review_sheet(p,"evaluation")

    def test_legacy_review_worksheet(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(export_review_sheet(Path(tmp)/"legacy.csv","legacy_evaluation"),30)

    def test_prompt_examples_accept_only_dev(self):
        f=build_prompt_examples(["V2DEV-001","V2DEV-018"])
        examples=prepare_examples(f,self.values["syllabus.json"],{f"T{i:02}" for i in range(1,7)})
        self.assertEqual(len(examples),2)
        self.assertEqual(examples[0]["topic_id"],"T01")
        self.assertIsNone(examples[1]["topic_id"])
        self.assertEqual(set(examples[0]),{"question_text","topic_id"})

    def test_prompt_example_leakage_rejected(self):
        for bad in ("V2CAL-001","V2EVAL-001","V2SEC-001","V2PAIR-001-A","EVAL-001"):
            with self.subTest(id=bad),self.assertRaisesRegex(ValueError,"Only V2 development"):
                build_prompt_examples(["V2DEV-001",bad])

    def test_prompt_example_selection_bounds(self):
        for ids in ([],["V2DEV-001"]*2,[f"V2DEV-{i:03}" for i in range(1,10)]):
            with self.subTest(ids=ids),self.assertRaises(ValueError):
                build_prompt_examples(ids)
