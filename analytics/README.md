# Analytics (Role 6)
Builds on the first version by Aman21adu (originally in `member6/`).

From this folder: `python -m unittest` (tests), `python label_report.py` (AI report for Role 4).

API: `GET /courses/{id}/analytics?year=YYYY` returns `{ok, data}`.

Expected counts for `fixture.json` (synthetic): 3 papers, 6 published questions, 1 unclassified,
coverage 3/4. Queues: 3/6 questions, 2/3 papers. AI labels changed: 2/6.

## Backend data
The Lambda reads the DynamoDB tables named in `MEMBERSHIPS_TABLE`, `PAPERS_TABLE`, `QUESTIONS_TABLE`,
`SYLLABI_TABLE` and `SYLLABUS_TOPICS_TABLE`. Zip `analytics.py`, `backend_data.py` and `lambda_function.py`.
For a demo without tables set `ANALYTICS_USE_SAMPLE=1` and also zip `fixture.json`.

A syllabus record is one version (or its `version` field), and a course needs exactly one approved.

Limits: tested with the backend's in-memory seed data, not deployed tables. Papers have no `year` yet,
questions have no `page`, and the AI's original label is overwritten, so `ai_topic_id` is unavailable.

Recent-year counts use the latest 3 exam years **present in the data**, not the last 3 calendar years.
With no year filter, the sample's recent years are 2023, 2024 and 2025.

Errors: 400 malformed request, 401 not signed in, 404 unknown course, 409 conflicting data.

The syllabus is passed as `{"status": "approved", "topics": [...]}`; any other status returns 409.

Published questions without `syllabus_version` are not counted; they are reported as `missing_version_count`.
Sign-in claims are read from REST (`authorizer.claims`) and HTTP API v2 (`authorizer.jwt.claims`) events.
