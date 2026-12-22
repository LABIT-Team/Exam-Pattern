# ExamPattern AI | Member 6 analytics starter

Run locally with Python 3.10+ (no pip packages, AWS login, or real exam files required):

```sh
python -m unittest -v
```

To print the dashboard data as JSON from this folder:

```sh
python -c "import json; from pathlib import Path; from analytics import summarize; print(json.dumps(summarize(json.loads(Path('fixture.json').read_text())), indent=2))"
```

The synthetic example has **2 published papers, 4 unique approved questions, and 2 of 4 syllabus topics represented**. Searching has three questions from two papers: one question in 2024 and two in 2025. Each included question carries a source paper ID and PDF page number.

## What to agree before wiring this into the app

- **Member 2 (backend):** supply one authorized course with current records, stable paper/question/topic IDs, and all pages of records. The student-facing endpoint must check course access and resolve links on the server.
- **Member 5 (instructor UI):** agree on the difference between a published paper and an approved question. Confirm that `page=1` means the first page of the PDF, not the number printed on it.
- **Analytics:** a published paper still counts even if it has no approved questions. Only approved questions from published papers appear in counts and sources. Identical replays count once. Keep the syllabus topic list in display order.

This is a standalone reference for one course, not a production API, access-control check, or prediction of future exam questions. Keep real exam data out of the test fixture.

