# E1 development interface — team integration

## Available interface today

Direct Lambda invocation: exampattern-member4-ai-e1-dev, eu-north-1,
ai.e1_release_handler.lambda_handler. NOT a public HTTP API. No Function URL,
trigger, live classification or real-course processing authorized by this
handover. Use the team's authorized infrastructure identity; original
baseline Lambda is separate.

Fixed synthetic smoke event (schema 0.1):

    {"schema_version":"0.1","operation":"smoke_test"}

No extra fields accepted. Success envelope contains ok, schema_version,
operation, result; errors use ok:false, error.code and error.message.
Result contains fixed SYNTH-SYN101 questions, counts, evidence, warnings,
normalization audit, provenance and publication flags. Scripted labels must
not enter actual historical analytics.

The segment operation accepts exactly schema_version, operation, document.
Synthetic-only example:

    {"schema_version":"0.1","operation":"segment","document":{"paper_id":"SYN-DEMO","course_id":"SYNTH-SYN101","is_mock":true,"pages":[{"page_number":1,"text":"1. Explain software test coverage."}]}}

It returns draft segments and performs no classification or inference.
Respect documented input limits. classify always returns LIVE_DISABLED,
including attempts to enable live mode through event or environment.

## Proposed shared mapping (requires team approval)

| Producer field | Consumer handling |
|---|---|
| extraction v1.0 | Role 3: ordered source pages and quality outcome |
| id, paper_id, question_number | Role 2: stable identity within document revision |
| prompt, source_pages | Role 5: original question and page reference |
| topic_id | Role 2: AI suggested topic, separate from instructor final topic |
| status = draft | Backend: initial draft, never publication |
| review_required, segmentation_notes, classification.status/notes | Instructor review reason |
| classification.model_id, result.prompt_version, result.method | Model/prompt provenance |
| result.syllabus_version, enrichment_version, classification.selected_evidence | Syllabus and evidence provenance |
| is_mock, classification.model_is_mock, result.inference_mode | Distinct source/model provenance |
| publication_allowed, instructor_approval_required_for_all | Enforce publication prohibition and approval requirement |

Null topic is valid in some cases. Invalid output is distinct from
abstention. review_required=false is NOT instructor approval; global flags
apply to every question. Preserve original extraction and keep AI labels
separate from instructor correction/approval. Drafts, mock records and
unapproved labels must not enter student-facing statistics.

| Owner | Confirm before live integration |
|---|---|
| Role 1 infrastructure/security | Private invocation, approved provider, execution permissions, live cost caps, logging |
| Role 2 backend/data | Auth/course checks, stable revision IDs, versioned syllabus, separate labels, approval transitions |
| Role 3 PDF/OCR | Extraction schema, quality gates, representative authorized samples |
| Role 4 AI | Evaluated real-course configuration and failure handling; no synthetic label leakage |
| Role 5 instructor UI | Text/pages, evidence, nulls and warnings, correction/approval |
| Role 6 analytics/student UI | Only published approved real records; no predictive probability claim |

Cross-role decisions and actual end-to-end test remain pending. This contract
does not claim backend, database, frontend or live inference integration.
