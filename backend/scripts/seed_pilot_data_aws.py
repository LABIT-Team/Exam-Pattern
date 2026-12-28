"""Safely seed ExamPattern AI pilot data into real AWS DynamoDB tables.

SAFE BY DEFAULT:
- Dry-run is the default (no AWS calls, no writes).
- Real writes require --execute AND valid AWS table configuration via env vars.
- Never prints or exposes credentials.

Usage (from backend/):
  Dry run (no AWS, no writes):
    py -3.13 scripts/seed_pilot_data_aws.py

  Real execution (requires explicit flag + configured env vars):
    set AWS_REGION=eu-north-1
    set COURSES_TABLE=exam-pattern-courses
    set MEMBERSHIPS_TABLE=exam-pattern-memberships
    set SYLLABI_TABLE=exam-pattern-syllabi
    set SYLLABUS_TOPICS_TABLE=exam-pattern-syllabus-topics
    set PAPERS_TABLE=exam-pattern-papers
    set QUESTIONS_TABLE=exam-pattern-questions
    set PROCESSING_JOBS_TABLE=exam-pattern-processing-jobs
    py -3.13 scripts/seed_pilot_data_aws.py --execute

This script reuses existing repositories/services and pilot seed data.
It does not overwrite existing records (repositories use conditional writes).
If an ID already exists, it stops safely with an error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Allow running as: py -3.13 scripts/seed_pilot_data_aws.py (from backend/)
BACKEND_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = BACKEND_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from common.errors import InvalidStateError  # noqa: E402
from repositories.db import TABLE_ENV_VARS, get_table  # noqa: E402
from seed.pilot_data import (  # noqa: E402
    COURSE,
    MEMBERSHIPS,
    PAPER,
    PROCESSING_JOBS,
    QUESTION_TOPIC_ASSIGNMENTS,
    QUESTIONS,
    QUESTIONS_TO_PUBLISH,
    SYLLABUS,
    SYLLABUS_TOPICS,
    build_pilot_tables,
    get_pilot_summary,
    seed_pilot_data,
)

RESOURCE_ORDER = [
    "courses",
    "memberships",
    "syllabi",
    "syllabus_topics",
    "papers",
    "processing_jobs",
    "questions",
]


def planned_primary_keys():
    """Return planned primary keys per resource (matches existing repo key schemas)."""
    return {
        "courses": [{"id": COURSE["id"]}],
        "memberships": [
            {"course_id": m["course_id"], "user_id": m["user_id"]} for m in MEMBERSHIPS
        ],
        "syllabi": [{"id": SYLLABUS["id"]}],
        "syllabus_topics": [{"id": t["id"]} for t in SYLLABUS_TOPICS],
        "papers": [{"id": PAPER["id"]}],
        "processing_jobs": [{"id": j["id"]} for j in PROCESSING_JOBS],
        "questions": [{"id": q["id"]} for q in QUESTIONS],
    }


def _key_exists(table, key):
    response = table.get_item(Key=key)
    return bool(response.get("Item"))


def find_existing_conflicts(tables):
    """Check all planned primary keys and return conflicts without writing.

    Reads only. Reports every conflict found across all seven tables.
    """
    conflicts = []
    for resource in RESOURCE_ORDER:
        table = tables[resource]
        for key in planned_primary_keys()[resource]:
            if _key_exists(table, key):
                conflicts.append({"resource": resource, "key": key})
    return conflicts


def planned_actions():
    """Describe what the seed will write (no AWS calls)."""
    return {
        "dry_run": True,
        "message": "No AWS calls were made. No data was written.",
        "resources": {
            "courses": [{"id": COURSE["id"], "name": COURSE["name"]}],
            "memberships": [
                {
                    "course_id": m["course_id"],
                    "user_id": m["user_id"],
                    "role": m["role"],
                }
                for m in MEMBERSHIPS
            ],
            "syllabi": [{"id": SYLLABUS["id"], "course_id": SYLLABUS["course_id"], "name": SYLLABUS["name"], "final_status": "approved"}],
            "syllabus_topics": [
                {"id": t["id"], "syllabus_id": t["syllabus_id"], "name": t["name"]}
                for t in SYLLABUS_TOPICS
            ],
            "papers": [{"id": PAPER["id"], "course_id": PAPER["course_id"], "filename": PAPER.get("filename")}],
            "processing_jobs": [
                {"id": j["id"], "paper_id": j["paper_id"], "job_type": j.get("job_type"), "status": j.get("status")}
                for j in PROCESSING_JOBS
            ],
            "questions": [
                {
                    "id": q["id"],
                    "paper_id": q["paper_id"],
                    "status_after_seed": ("published" if q["id"] in QUESTIONS_TO_PUBLISH else "draft"),
                    "topic_id_after_seed": next((tid for qid, tid in QUESTION_TOPIC_ASSIGNMENTS if qid == q["id"]), None),
                }
                for q in QUESTIONS
            ],
        },
        "safety": {
            "writes_performed": False,
            "requires_execute_flag": True,
            "preflight_checks_all_planned_primary_keys": True,
            "uses_conditional_writes": True,
            "stops_on_existing_id": True,
        },
    }


def build_aws_tables():
    """Resolve real DynamoDB table objects using existing env-var configuration.

    This does not print credentials. It relies on standard AWS credential/config
    resolution used by boto3 and the project's env vars.
    """
    missing = []
    for resource in RESOURCE_ORDER:
        env_var = TABLE_ENV_VARS[resource]
        # Import-safe env check without printing values.
        from os import environ

        if not environ.get(env_var):
            missing.append(env_var)
    if missing:
        raise RuntimeError(
            "Missing required environment variables for AWS execution: " + ", ".join(missing)
        )

    return {resource: get_table(resource) for resource in RESOURCE_ORDER}


def run_dry_run():
    # No AWS calls. Show planned actions and local-seed summary from in-memory tables.
    plan = planned_actions()
    # Also verify the pilot data shape locally (in-memory only).
    tables = build_pilot_tables()
    seed_pilot_data(tables)
    plan["local_in_memory_summary"] = get_pilot_summary(tables)
    return plan


def run_check_only():
    """Read-only check against configured AWS tables. Performs no writes."""
    tables = build_aws_tables()
    planned = planned_primary_keys()
    conflicts = find_existing_conflicts(tables)

    conflicting_resources = {c["resource"] for c in conflicts}
    clear_resources = [r for r in RESOURCE_ORDER if r not in conflicting_resources]
    conflict_by_resource = {r: [] for r in RESOURCE_ORDER}
    for conflict in conflicts:
        conflict_by_resource[conflict["resource"]].append(conflict["key"])

    return {
        "check_only": True,
        "dry_run": False,
        "message": "Read-only preflight check completed. No data was written.",
        "writes_performed": False,
        "planned_key_counts": {r: len(planned[r]) for r in RESOURCE_ORDER},
        "conflicts": conflicts,
        "conflicts_by_resource": conflict_by_resource,
        "clear_resources": clear_resources,
        "resources_with_conflicts": [r for r in RESOURCE_ORDER if r in conflicting_resources],
    }


def run_execute():
    # Real AWS path (explicitly requested). Use existing services/repos.
    tables = build_aws_tables()

    # Preflight: read-only check across all seven tables before any writes.
    conflicts = find_existing_conflicts(tables)
    if conflicts:
        return {
            "dry_run": False,
            "message": "Preflight conflict check failed. No data was written.",
            "writes_performed": False,
            "conflicts": conflicts,
            "stopped_safely": True,
        }

    seed_pilot_data(tables)
    # Read back summary from the same tables (AWS reads).
    summary = get_pilot_summary(tables)
    return {
        "dry_run": False,
        "message": "Pilot data seeded to AWS DynamoDB tables using existing services.",
        "writes_performed": True,
        "summary": summary,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Seed ExamPattern AI pilot data (dry-run by default).")
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Perform real AWS writes. Without this flag, the script is a dry-run and makes no AWS calls.",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Read-only preflight check against configured AWS tables. Reports conflicts/clear resources and performs no writes.",
    )
    args = parser.parse_args(argv)

    if args.execute and args.check_only:
        print(json.dumps({"ok": False, "error": "Choose either --execute or --check-only, not both."}, indent=2))
        return 1

    try:
        if args.execute:
            result = run_execute()
        elif args.check_only:
            result = run_check_only()
        else:
            result = run_dry_run()
    except InvalidStateError as exc:
        # Conditional write / existing ID or invalid state. Stop safely.
        print(json.dumps({"ok": False, "error": str(exc), "stopped_safely": True}, indent=2))
        return 2
    except Exception as exc:
        # Do not expose secrets. Print only the error message.
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 1

    if args.execute and result.get("conflicts"):
        print(json.dumps({"ok": False, "result": result}, indent=2))
        return 2

    if args.check_only and result.get("conflicts"):
        print(json.dumps({"ok": False, "result": result}, indent=2))
        return 2

    print(json.dumps({"ok": True, "result": result}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
