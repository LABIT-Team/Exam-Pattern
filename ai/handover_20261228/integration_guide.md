# VERITAS E1 — final integration instructions

## 1. Current deployment and intended architecture

The private live-pilot Lambda is `exampattern-member4-ai-e1-live-dev`
in `eu-north-1`, handler `ai.e1_live_handler.lambda_handler`. The model
is `openai.gpt-oss-20b` via Bedrock Mantle in `us-east-1`. Its synthetic
live smoke passed; both enable switches are now 0. The test did not enable
real-course classification or approve cross-region transmission of real exams.

```
Vercel React / Cognito user authentication
                 |
          API Gateway + backend Lambda (Role 2)
                 |
    authorized PDF in S3 -> Role 3 extraction/OCR
                 |
   private VERITAS E1 invoke (segment -> selective classify)
                 |
        backend stores drafts + original source references
                 |
         instructor corrects / explicitly approves
                 |
     backend publishes approved real records -> analytics
```

Frontend uses public authentication configuration and backend API URL only.
It never invokes Bedrock directly or receives AI execution credentials.
No Function URL or public AI endpoint is required. Prefer shared team
infrastructure; if separate accounts are unavoidable, Role 1 must approve
and configure narrowly scoped cross-account invocation and validate the
caller. Never give browser clients direct AI Lambda invoke permission.

## 2. Confirm team dependencies before deployment

| Owner | Required handover |
|---|---|
| Role 1 | Target account/region; approved backend caller identity; scoped Lambda invoke/model permissions; Cognito IDs, app client, redirects and intended API authorization; approved cost limits and cross-region handling |
| Role 2 | Current backend PR/branch; API base URL and route contract; Lambda/database/S3 identifiers; approved syllabus/version and course mapping; persist/approve/publish workflow |
| Role 3 | Extraction v1.0 contract and authorized example PDF extraction, including original page text, document identity, quality outcome and method |
| Role 4 | Configure and validate the single approved registry after inputs are supplied; coordinate controlled authorized test and document results |
| Role 5 | Real authenticated instructor UI, show original text/pages and classification evidence, hold states, corrections and approval; public Vercel configuration |
| Role 6 | Published real records only; historical topic trends (not probabilistic predictions); analytics route and student dashboard |

The local AWS listing supplied on 28 Dec showed no DynamoDB tables, Cognito
user pools or API Gateway APIs in the checked account and eu-north-1 region.
This does not prove that team services are absent in other accounts or regions.
Obtain the real deployment identifiers from their owners rather than creating
duplicate services or assuming the current account is shared. Ask Role 2
to identify the canonical backend PR (the newer #22 was previously observed)
and coordinate superseded branches; do not blindly merge overlapping PRs.

## 3. One approved pilot course — Stage 54

Follow [Stage 52 instructions](../e1_live_pilot.md), which define the
implementation. The deployment-owned registry requires:

- `schema_version: e1-pilot-registry-v1`, actual `approval_reference`,
  and exact `course_code` from the Role 3 extraction.
- `syllabus`: approved real course_id/version, is_mock=false,
  status=approved, original topic IDs/names/descriptions.
- `enrichment`: matching enrichment-v1 object, canonical syllabus SHA-256,
  source, reviewed supplementary terms/objectives/distinctions per topic,
  is_mock=false, review_status=approved_supplementary. Supplementary terms
  are retrieval aids, not primary approved source evidence.

The backend must authenticate and authorize the paper and course before
invocation. A registry hash or supplied authorized_by field is not proof of
approval. Confirm instructor permission, approved model/region, exam data
handling and per-paper inference budget with the team first.

Store registry privately, never in Git or frontend. Build a separate archive
using `python -m ai.build_e1_live_lambda --output PRIVATE_ZIP --registry PRIVATE_REGISTRY_JSON`.
Pin exact builder-reported registry_sha256 as E1_REGISTRY_SHA256. Do not edit
the real enable switch until the team approves the real test. Preserve other
environment variables when configuring the function. Smoke stays disabled.
Run health before real enable; expect registry_valid=true. Enable real only
for an approved bounded validation; revert to 0 after the pilot until a
release decision. Do not reuse synthetic fixtures as real-course data.

## 4. Private event contract — Stage 55

All operations use direct internal Lambda invocation, not HTTP endpoints.
Use the exact envelope and field names. JSON below is illustrative, with
placeholders to be replaced by real authorized data.

**Health (safe, no inference):**
```json
{"schema_version":"e1-pilot-v1","operation":"health"}
```

**Segment (after approved real enable; no inference):**
```json
{
  "schema_version":"e1-pilot-v1",
  "operation":"segment",
  "course_id":"APPROVED_COURSE_ID",
  "syllabus_version":"APPROVED_VERSION",
  "extraction_result": "REPLACE_WITH_COMPLETE_EXTRACTION_V1_OBJECT"
}
```

Use the actual extraction object (not the placeholder string). Its paper
must contain the authorized paper/course identity and `authorized_by` from
the trusted backend. Extraction schema_version must be "1.0". Require
status=extracted, all pages ok and contiguous, summary counts matching
pages, at most 20 pages, 64,000 text characters, 256,000 serialized event
bytes and at most 100 segmented question leaves. No silent trimming.

The success envelope is `ok:true, schema_version, operation, result`.
Retain `result.extraction_sha256` and `result.questions[].id`. The backend
must keep the exact extraction revision and not mutate it between calls.

**Classify one exact leaf:**
```json
{
  "schema_version":"e1-pilot-v1",
  "operation":"classify",
  "course_id":"APPROVED_COURSE_ID",
  "syllabus_version":"APPROVED_VERSION",
  "extraction_result":"REPLACE_WITH_SAME_EXTRACTION_V1_OBJECT",
  "question_id":"EXACT_DRAFT_ID_FROM_SEGMENT",
  "extraction_sha256":"EXACT_HASH_FROM_SEGMENT"
}
```

One selected question per invocation, at most one model request with 512
output-token ceiling. E1 retrieves 3 candidates, checks evidence and guard
conditions, and validates the model output. A hold may use zero model calls.
No automatic model retry, provider switch or mock fallback. The backend
must control aggregate budgets, idempotency, concurrency and retries across
invocations; the per-call cap is not a whole-system cost guarantee.

A transport status of 200 is not enough: check Lambda FunctionError, decode
the payload, check ok, then inspect classification status, provenance and
review flags. An error envelope has ok=false and error.code/error.message.
REAL_DISABLED, REGISTRY_UNAVAILABLE, COURSE_MISMATCH, DRAFT_MISMATCH and
EXTRACTION_HELD require correcting configuration or inputs, not bypassing
the guard. Provider failure stops the operation. Treat invalid or null
topic/holds as review outcomes, never as fabricated valid classifications.

## 5. Draft and approval mapping

Confirm fields and types before wiring to the shared backend storage.
The following mapping describes requirements, not an already deployed DB schema.

| AI output | Backend responsibility |
|---|---|
| id, paper_id, question_number | retain stable draft ID, paper revision and full question/subquestion label (may be a string, e.g. 1(a)) |
| prompt, source_pages | preserve original question and pages |
| topic_id | AI suggestion; may be null, separate from instructor-final topic |
| status, classification.status, notes, review_required | always start draft; display review and hold reason |
| classification evidence/model provenance, method, prompt_version, syllabus_version, enrichment_version | retain versioned audit trail |
| is_mock, model provenance and inference counts | prevent synthetic records entering real analytics |
| publication_allowed=false, instructor_approval_required_for_all=true | enforce review workflow; AI never publishes |

Existing backend field types and routes must be checked, especially string
subquestion IDs, source-page arrays and structured classification metadata.
No DynamoDB writes are performed by E1 itself. The backend must verify
ownership, authorize instructor approval, persist corrected/final labels
and implement a separate publication transition. Do not treat a classified
draft as approved.

## 6. Stage 56 acceptance checklist (team)

- [ ] Verify target AWS resources, identity, branch and private permissions.
- [ ] Confirm one approved syllabus and authorized PDF; health sees valid registry.
- [ ] Upload and extract through backend, preserving page references and course mapping.
- [ ] Confirm incomplete/bad extraction, wrong course/revision and unauthorized callers are held/rejected.
- [ ] Segment and classify a bounded approved sample; record actual calls, tokens and latency.
- [ ] Validate correct topic and review/hold outcomes with instructor, including null topic cases.
- [ ] Store all output as drafts; show original text, pages, suggested topic and evidence in UI.
- [ ] Correct and approve independently; publish only via authorized backend transition.
- [ ] Verify analytics excludes synthetic, draft, rejected and unapproved records.
- [ ] Verify real Cognito-backed authentication and Vercel production API configuration.
- [ ] Record observed charges or clearly labeled estimate, limitations, demo URL and screenshots.
- [ ] Leave live smoke disabled; keep real mode off until the approved release decision.

No production readiness, end-to-end success or generalized accuracy is
claimed by Stage 53. No extra experimental retrieval/reranking or agent
features are needed for this release.
