"""Run the ExamPattern AI pilot seed locally (no AWS).

Usage (from backend/):
  py -3.13 scripts/seed_pilot_data.py

This seeds fresh in-memory tables using existing repositories/services and prints
a summary. It does NOT connect to AWS and does NOT insert data into live tables.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Allow running as: py -3.13 scripts/seed_pilot_data.py (from backend/)
BACKEND_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = BACKEND_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from seed.pilot_data import build_pilot_tables, get_pilot_summary, seed_pilot_data  # noqa: E402


def main():
    tables = build_pilot_tables()
    seed_pilot_data(tables)
    summary = get_pilot_summary(tables)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
