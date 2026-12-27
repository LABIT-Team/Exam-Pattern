import importlib.util
import sys
from pathlib import Path

import pytest

from seed.pilot_data import InMemoryTable, build_pilot_tables, get_pilot_summary, seed_pilot_data


def _load_script_module():
    backend_dir = Path(__file__).resolve().parents[1]
    script_path = backend_dir / "scripts" / "seed_pilot_data_aws.py"
    spec = importlib.util.spec_from_file_location("seed_pilot_data_aws", script_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_dry_run_makes_no_aws_calls_and_returns_plan(monkeypatch):
    mod = _load_script_module()

    def _should_not_be_called():
        raise AssertionError("AWS table resolution must not be called during dry-run")

    monkeypatch.setattr(mod, "build_aws_tables", _should_not_be_called)

    result = mod.run_dry_run()

    assert result["dry_run"] is True
    assert result["safety"]["writes_performed"] is False
    assert result["safety"]["requires_execute_flag"] is True
    assert result["local_in_memory_summary"]["course_id"] == "C001"
    assert result["local_in_memory_summary"]["published_question_ids"] == ["Q002", "Q003"]


def test_execute_uses_injected_fake_tables_via_builder(monkeypatch):
    mod = _load_script_module()
    fake_tables = build_pilot_tables()

    monkeypatch.setattr(mod, "build_aws_tables", lambda: fake_tables)

    result = mod.run_execute()

    assert result["dry_run"] is False
    assert result["writes_performed"] is True
    assert result["summary"] == get_pilot_summary(fake_tables)
    # Confirms data was written to injected fake tables only.
    assert ("C001",) in fake_tables["courses"].items
    assert ("C001", "U_STUDENT_001") in fake_tables["memberships"].items


def test_execute_stops_safely_when_id_already_exists(monkeypatch):
    mod = _load_script_module()
    fake_tables = build_pilot_tables()
    # Pre-seed to force duplicate ID condition.
    seed_pilot_data(fake_tables)

    monkeypatch.setattr(mod, "build_aws_tables", lambda: fake_tables)

    exit_code = mod.main(["--execute"])

    assert exit_code == 2


def test_preflight_reports_all_conflicts_and_writes_zero_records(monkeypatch, capsys):
    mod = _load_script_module()
    fake_tables = build_pilot_tables()

    # Insert a single conflicting planned key in one table; all others empty.
    fake_tables["questions"].put_item(
        Item={"id": "Q002", "paper_id": "P001", "prompt": "existing", "status": "draft", "topic_id": None}
    )

    monkeypatch.setattr(mod, "build_aws_tables", lambda: fake_tables)

    exit_code = mod.main(["--execute"])
    captured = capsys.readouterr()
    output = captured.out

    assert exit_code == 2
    assert '"ok": false' in output.lower() or '"ok": false' in output
    assert '"writes_performed": false' in output
    assert '"conflicts"' in output
    assert '"Q002"' in output

    # Zero records written by the script: only the pre-existing conflicting record exists.
    assert len(fake_tables["courses"].items) == 0
    assert len(fake_tables["memberships"].items) == 0
    assert len(fake_tables["syllabi"].items) == 0
    assert len(fake_tables["syllabus_topics"].items) == 0
    assert len(fake_tables["papers"].items) == 0
    assert len(fake_tables["processing_jobs"].items) == 0
    assert len(fake_tables["questions"].items) == 1
    assert list(fake_tables["questions"].items.values())[0]["id"] == "Q002"


def test_preflight_reports_conflicts_across_multiple_tables(monkeypatch):
    mod = _load_script_module()
    fake_tables = build_pilot_tables()

    # Conflicts in different tables.
    fake_tables["courses"].put_item(Item={"id": "C001", "name": "Existing"})
    fake_tables["memberships"].put_item(
        Item={"course_id": "C001", "user_id": "U_INSTRUCTOR_001", "role": "instructor"}
    )
    fake_tables["processing_jobs"].put_item(Item={"id": "J003", "paper_id": "P001", "status": "pending"})

    monkeypatch.setattr(mod, "build_aws_tables", lambda: fake_tables)

    result = mod.run_execute()

    assert result["writes_performed"] is False
    assert result["stopped_safely"] is True
    conflicts = result["conflicts"]
    assert {"resource": "courses", "key": {"id": "C001"}} in conflicts
    assert {
        "resource": "memberships",
        "key": {"course_id": "C001", "user_id": "U_INSTRUCTOR_001"},
    } in conflicts
    assert {"resource": "processing_jobs", "key": {"id": "J003"}} in conflicts
    # No other tables should have been written to.
    assert len(fake_tables["syllabi"].items) == 0
    assert len(fake_tables["syllabus_topics"].items) == 0
    assert len(fake_tables["papers"].items) == 0
    assert len(fake_tables["questions"].items) == 0
    # Only the pre-existing conflicting records remain.
    assert len(fake_tables["courses"].items) == 1
    assert len(fake_tables["memberships"].items) == 1
    assert len(fake_tables["processing_jobs"].items) == 1


class NoWriteTable:
    """Wraps a fake table and fails if any write is attempted."""

    def __init__(self, table):
        self._table = table
        self.items = table.items
        self.key_names = table.key_names

    def get_item(self, *args, **kwargs):
        return self._table.get_item(*args, **kwargs)

    def scan(self, *args, **kwargs):
        return self._table.scan(*args, **kwargs)

    def put_item(self, *args, **kwargs):
        raise AssertionError("put_item must not be called during --check-only")

    def update_item(self, *args, **kwargs):
        raise AssertionError("update_item must not be called during --check-only")


def _no_write_tables(tables):
    return {name: NoWriteTable(table) for name, table in tables.items()}


def test_check_only_reports_clear_resources_and_writes_zero_records(monkeypatch, capsys):
    mod = _load_script_module()
    fake_tables = build_pilot_tables()
    monkeypatch.setattr(mod, "build_aws_tables", lambda: _no_write_tables(fake_tables))

    exit_code = mod.main(["--check-only"])
    output = capsys.readouterr().out

    assert exit_code == 0
    assert '"check_only": true' in output
    assert '"writes_performed": false' in output
    assert '"conflicts": []' in output
    assert '"clear_resources"' in output
    for resource in ["courses", "memberships", "syllabi", "syllabus_topics", "papers", "questions", "processing_jobs"]:
        assert f'"{resource}"' in output
    # Tables remain empty.
    assert all(len(table.items) == 0 for table in fake_tables.values())


def test_check_only_reports_conflicts_and_writes_zero_records(monkeypatch, capsys):
    mod = _load_script_module()
    fake_tables = build_pilot_tables()
    fake_tables["papers"].put_item(Item={"id": "P001", "course_id": "C001", "status": "uploaded"})
    fake_tables["questions"].put_item(Item={"id": "Q001", "paper_id": "P001", "prompt": "existing", "status": "draft", "topic_id": None})

    monkeypatch.setattr(mod, "build_aws_tables", lambda: _no_write_tables(fake_tables))

    exit_code = mod.main(["--check-only"])
    output = capsys.readouterr().out

    assert exit_code == 2
    assert '"check_only": true' in output
    assert '"writes_performed": false' in output
    assert '"P001"' in output
    assert '"Q001"' in output
    assert '"resources_with_conflicts"' in output
    assert '"clear_resources"' in output

    # No writes occurred; only the two pre-existing records remain.
    assert len(fake_tables["papers"].items) == 1
    assert len(fake_tables["questions"].items) == 1
    assert len(fake_tables["courses"].items) == 0
    assert len(fake_tables["memberships"].items) == 0
    assert len(fake_tables["syllabi"].items) == 0
    assert len(fake_tables["syllabus_topics"].items) == 0
    assert len(fake_tables["processing_jobs"].items) == 0
