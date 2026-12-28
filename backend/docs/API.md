# ExamPattern AI - Backend API & Data Contract (Member 2)

**Lambda entrypoint:** `handlers/app.py:lambda_handler` -> delegates to `handlers/api.py:lambda_handler`.
**Response envelope:** API Gateway proxy format, JSON body `{"ok": true, "data": ...}` or `{"ok": false, "error": "..."}`.
**CORS:** Lambda responses include permissive CORS headers (`Access-Control-Allow-Origin: *`, `Content-Type,Authorization`, `GET,POST,PATCH,PUT,OPTIONS`). `OPTIONS` returns `200`.

## Authorization boundary

- All routes except `GET /health` and `OPTIONS` require a trusted auth context from `common.lambda_api.extract_auth_context(event)`.
- `extract_auth_context()` reads Cognito/API Gateway HTTP API v2 JWT claims from `requestContext.authorizer.jwt.claims` and requires a non-empty `sub` claim. Missing/invalid trusted context fails closed with `403`.
- Client-supplied `user_id`, `role`, headers, query params and body fields are **never** trusted as identity.
- Course membership is checked against `exam-pattern-memberships` (`course_id`, `user_id`, `role`):
  - `instructor` / `admin`: paper creation, upload URL, extraction submission, question creation/correction, paper publication.
  - any course member (`instructor`, `admin`, `student`): course listing, syllabus/topic reads, paper status, published-only questions.

## Routes

| Method | Path | Authorization | Request body | Response `data` |
|---|---|---|---|---|
| GET | `/health` | none | - | `{ok, service, status}` |
| GET | `/courses` | trusted identity | - | course list |
| GET | `/courses/{course_id}` | trusted identity | - | course object |
| GET | `/courses/{course_id}/syllabi` | any course member | - | syllabus list for course |
| GET | `/courses/{course_id}/published-questions` | any course member | - | published-only questions for all papers in course |
| POST | `/papers` | instructor/admin of `course_id` | `CreatePaperRequest` | created paper (`status: "uploaded"`) + initial extraction job |
| GET | `/papers/{paper_id}/status` | any course member | - | `{paper_id, course_id, publication_status, paper, jobs}` |
| POST | `/papers/{paper_id}/upload-url` | instructor/admin | `CreateUploadUrlRequest` (optional) | `{paper_id, course_id, bucket, key, upload_url, expires_in, required_headers}` |
| POST | `/papers/{paper_id}/extraction` | instructor/admin | `SubmitExtractionRequest` | ingestion outcome (idempotent/attempt/job) |
| GET | `/papers/{paper_id}/questions` | instructor/admin | - | all draft/published questions of paper |
| POST | `/papers/{paper_id}/questions` | instructor/admin | `CreateQuestionsRequest` | created draft questions (never published) |
| POST | `/papers/{paper_id}/publish` | instructor/admin | `{"approved": true}` | `{paper_id, course_id, status: "published", published_question_ids, approved_by, approved_at}` |
| PATCH | `/questions/{question_id}` | instructor/admin of owning course | `CorrectQuestionRequest` | corrected draft question |
| GET | `/syllabi/{syllabus_id}/topics` | any member of syllabus course | - | topic list for syllabus |

## Request examples

### Create paper
`POST /papers`
```json
{"id":"P100","course_id":"C001","course_code":"SE","filename":"SE_final_2026.pdf"}
```

### Get presigned PDF upload URL
`POST /papers/P100/upload-url`
```json
{"filename":"SE_final_2026.pdf","content_type":"application/pdf"}
```
Response `data`:
```json
{
  "paper_id":"P100","course_id":"C001","bucket":"<PAPERS_BUCKET>",
  "key":"courses/C001/papers/P100/SE_final_2026.pdf",
  "upload_url":"https://s3...signed...",
  "expires_in":900,
  "required_headers":{"Content-Type":"application/pdf"}
}
```
Client uploads the PDF bytes directly with HTTP `PUT` to `upload_url` and the returned `Content-Type` header. No AWS credentials are exposed.

### Submit extraction result (external extraction component handoff)
`POST /papers/P100/extraction`
```json
{
  "job_id":"P100-extraction",
  "source_size_bytes": 123456,
  "extraction_result": { "...": "must validate against contracts/schemas/extraction_result.v1.schema.json" }
}
```

### Create draft questions (structured questions from instructor/external component)
`POST /papers/P100/questions`
```json
{
  "questions":[
    {"id":"Q100","paper_id":"P100","prompt":"Explain test coverage.","question_number":1,"topic_id":"T001"}
  ]
}
```
Notes: questions are always created as `draft`. `topic_id` is optional but, when provided, must belong to an approved syllabus. This endpoint does not guess questions from page text.

### Correct draft question
`PATCH /questions/Q100`
```json
{"prompt":"Define test coverage.","topic_id":"T001"}
```

### Publish (explicit approval required)
`POST /papers/P100/publish`
```json
{"approved": true}
```

## Status model (publication vs extraction)

- **Publication status** (student-visible gate): `question.status` `draft` -> `published`; `paper.status` `uploaded` -> `published`. Newly created questions are forced to `draft`.
- **Extraction status** (draft job metadata only): `processing_jobs.extraction_status` in `{extracted, needs_review, failed}`; provisional job status mapping `extraction_extracted`, `extraction_needs_review`, `extraction_failed`. Paper status is not overwritten by extraction.
- **Syllabus**: `draft` -> `approved`; only topics from approved syllabi are valid for classification.
- **Page quality** (`extraction_result.v1`): `ok` | `needs_review` | `rejected`. Only `ok` pages are eligible for AI classification; `needs_review` and `rejected` pages remain in stored draft result for instructor review.

## Safety rules

- Duplicate paper/job/question submissions return `409` without overwriting existing records.
- Identical extraction payloads are idempotent; completed results (`extracted`/`needs_review`) cannot be overwritten unless `allow_retry: true`; failed results can be retried.
- Processing limits (10 MB, 50 pages) and AI event limits (20 `ok` pages, 64,000 chars) return explicit blockers without truncation.
- Publication is explicit (`{"approved": true}`); extraction/AI never publish automatically and never invent structured questions from page text.
- Student endpoint filters `status == "published"` only; drafts, rejected and unpublished records are never returned.

## PDF extraction handoff (external component)

PDF text extraction/AI is **not** implemented inside this Lambda. The expected handoff is:
1. Instructor creates paper (`POST /papers`) and requests upload URL (`POST /papers/{paper_id}/upload-url`).
2. Client uploads PDF to S3 using the presigned URL.
3. An external extraction component (Role 3/processing service) downloads the PDF from S3, produces an `extraction_result.v1` JSON, and submits it to `POST /papers/{paper_id}/extraction`.
4. Structured draft questions are created via `POST /papers/{paper_id}/questions` by the instructor or an external AI/review component (no guessing from raw page text).
5. Instructor reviews/corrects and explicitly publishes.

## Schemas, fixtures, examples

- `contracts/schemas/extraction_result.v1.schema.json` - Member 3 contract.
- `contracts/schemas/entities.v1.schema.json` - DynamoDB entity/key/status schemas.
- `contracts/schemas/api_requests.v1.schema.json`, `api_responses.v1.schema.json` - request/response schemas.
- `contracts/fixtures/api_examples.json` - concrete HTTP request/response examples.
- `scripts/seed_pilot_data.py` (local in-memory), `scripts/seed_pilot_data_aws.py` (dry-run by default; `--check-only`; `--execute` requires explicit flag and env vars).

## Error codes

`400` validation / malformed body / missing explicit approval. `403` missing trusted identity or membership/role. `404` missing resource. `409` duplicate or invalid state transition. `500` internal error (details not leaked).
