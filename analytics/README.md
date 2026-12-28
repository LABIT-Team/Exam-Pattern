# Analytics (Role 6)
Builds on the first version by Aman21adu (originally in `member6/`).

From this folder: `python -m unittest` (tests), `python label_report.py` (AI report for Role 4).

API: `GET /courses/{id}/analytics?year=YYYY` returns `{ok, data}`.

Expected counts for `fixture.json` (synthetic): 3 papers, 6 published questions, 1 unclassified,
coverage 3/4. Queues: 3/6 questions, 2/3 papers. AI labels changed: 2/6.

Limits: reads the fixture until Role 2's data layer exists; no course-membership check yet;
not deployed; `ai_topic_id` still needs adding to the shared contract.

Recent-year counts use the latest 3 exam years **present in the data**, not the last 3 calendar years.
With no year filter, the sample's recent years are 2023, 2024 and 2025.

Errors: 400 malformed request, 401 not signed in, 404 unknown course, 409 conflicting data.

The syllabus is passed as `{"status": "approved", "topics": [...]}`; any other status returns 409.
