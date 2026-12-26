"""Tests for offline release-evidence validation (no network)."""

from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
import zipfile

from ai.build_lambda import build
from ai.lambda_handler import process_event
from ai.verify_release import check_archive, compare_smoke, smoke_check


class ReleaseVerificationTests(unittest.TestCase):
    def setUp(self):
        self.smoke = process_event({"schema_version": "0.1", "operation": "smoke_test"})

    def test_smoke_summary(self):
        self.assertEqual(smoke_check(self.smoke)["counts"]["classified"], 3)

    def test_smoke_comparison(self):
        self.assertEqual(compare_smoke(self.smoke, deepcopy(self.smoke))["status"], "match")

    def test_reject_false_success(self):
        self.smoke["ok"] = False
        with self.assertRaises(ValueError):
            smoke_check(self.smoke)

    def test_reject_live_provenance(self):
        self.smoke["result"]["live_invocation_count"] = 1
        with self.assertRaises(ValueError):
            smoke_check(self.smoke)

    def test_reject_non_draft(self):
        self.smoke["result"]["questions"][0]["status"] = "published"
        with self.assertRaises(ValueError):
            smoke_check(self.smoke)

    def test_reject_changed_question(self):
        changed = deepcopy(self.smoke)
        changed["result"]["questions"][0]["prompt"] += " Different."
        with self.assertRaises(ValueError):
            compare_smoke(self.smoke, changed)

    def test_archive_matches_current_source_and_hash(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "test.zip"
            info = build(path)
            actual = check_archive(path, expected_sha256=info["sha256"])
            self.assertEqual(actual["file_count"], 14)
            self.assertTrue(actual["recorded_hash_checked"])

    def test_archive_rejects_wrong_recorded_hash(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "test.zip"
            build(path)
            with self.assertRaises(ValueError):
                check_archive(path, expected_sha256="0" * 64)

    def test_archive_rejects_extra_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "test.zip"
            build(path)
            with zipfile.ZipFile(path, "a") as archive:
                archive.writestr("extra.txt", "not allowed")
            with self.assertRaises(ValueError):
                check_archive(path)

    def test_archive_rejects_changed_member(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "test.zip"
            new = Path(d) / "changed.zip"
            build(path)
            with zipfile.ZipFile(path) as old, zipfile.ZipFile(new, "w") as archive:
                for name in old.namelist():
                    archive.writestr(name, old.read(name) + (b"\n" if name == "ai/__init__.py" else b""))
            with self.assertRaises(ValueError):
                check_archive(new)
